import csv
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run_eval
import analyze
from common import BASE, INSTRUCTIONS, load, save, validate_dataset
from retrieval import retrieve

MODELS = [{'name': 'mock:latest', 'digest': 'digest-a'}, {'name': 'other:latest', 'digest': 'digest-b'}]
VERSION = {'version': 'test-server'}


class PipelineTests(unittest.TestCase):
    def setUp(self):
        # Temporary tests 
        parent = BASE.parent / 'tmp'
        parent.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=parent)
        self.root = Path(self.tmp.name)
        self.dataset = self.root/'dataset.json'
        self.evidence = self.root/'evidence.json'
        self.output = self.root/'runs'
        self.rows = [dict(id=i, country='Belgium', question=f'cloud registration {i}', expected_answer='SECRET_REFERENCE', split='development', family_id=f'f{i}') for i in [1,2]]
        self.cards = [dict(chunk_id=cid, source_id='source', jurisdiction=country, locator='Article 1', url='https://example.test', text=text) for cid,country,text in [('BE','Belgium','Cloud registration requires staff assessment.'),('EU','EU','Cloud jurisdiction follows main establishment.'),('IE','Ireland','Cloud registration for Ireland.')]]
        save(self.dataset,self.rows)
        save(self.evidence,self.cards)
        self.calls=[]

    def tearDown(self):
        self.tmp.cleanup()

    def api(self,path,payload=None,timeout=15):
        if path=='tags': return {'models': MODELS}
        if path=='version': return VERSION
        self.calls.append(payload)
        return {'done': True, 'done_reason':'stop', 'message':{'content':'Conclusion: insufficient information [BE]'},'load_duration':1_000_000_000,'eval_duration':2_000_000_000,'prompt_eval_count':100,'eval_count':20}

    def args(self,*extra):
        return ['--models','mock:latest','other:latest','--mode','both','--dataset',str(self.dataset),'--evidence',str(self.evidence),'--output-root',str(self.output),'--retries','0',*extra]

    def test_full_matrix_and_review(self):
        with patch('run_eval.api',side_effect=self.api):
            self.assertEqual(run_eval.main(self.args('--repeats','2')),0)
        self.assertEqual(len(self.calls),16)
        runs=sorted(self.output.iterdir())
        self.assertEqual(len(runs),4)
        for payload in self.calls:
            prompt=payload['messages'][0]['content']
            self.assertTrue(prompt.startswith(INSTRUCTIONS))
            self.assertNotIn('SECRET_REFERENCE',prompt)
            self.assertNotIn('[IE]',prompt)
            self.assertEqual(payload['options']['seed'],42)
        for run in runs:
            self.assertEqual(load(run/'status.json')['state'],'complete')
            self.assertEqual(load(run/'results.json')[0]['load_seconds'],1.0)
        records=analyze.read_records(runs)
        review=self.root/'review.csv'
        analyze.export(records,review)
        with review.open(encoding='utf-8-sig',newline='') as f: rows=list(csv.DictReader(f))
        for r in rows:
            r.update(human_score='ok',citation_score='partly_ok',reviewer='tester',reviewed_date='2026-11-12',decision_label='uncertain')
        with review.open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=analyze.FIELDS);w.writeheader();w.writerows(rows)
        analyze.apply_reviews(records,review)
        out=self.root/'analysis'
        analyze.summarize(records,out)
        self.assertTrue(all(r['fully_correct_fraction']==1 for r in load(out/'summary.json')))
        with (out/'consistency.csv').open(encoding='utf-8-sig',newline='') as f:
            self.assertTrue(all(r['decisions_agree']=='True' for r in csv.DictReader(f)))
        # Fresh summaries must not turn absent reviews into scores.
        records=analyze.read_records(runs)
        analyze.apply_reviews(records,None)
        analyze.summarize(records,self.root/'unreviewed')
        self.assertTrue(all(r['fully_correct_fraction'] is None for r in load(self.root/'unreviewed/summary.json')))

    def test_resume_retries_only_failures_and_rejects_changed_inputs(self):
        count=0
        def flaky(path,payload=None,timeout=15):
            nonlocal count
            if path=='chat':
                count+=1
                if count==2: raise requests.ConnectionError('mock outage')
            return self.api(path,payload,timeout)
        args=['--model','mock:latest','--mode','retrieval','--dataset',str(self.dataset),'--evidence',str(self.evidence),'--output-root',str(self.output),'--retries','0']
        with patch('run_eval.api',side_effect=flaky): self.assertEqual(run_eval.main(args),1)
        folder=next(self.output.iterdir())
        first=load(folder/'results.json')[0]
        self.calls=[]
        with patch('run_eval.api',side_effect=self.api): self.assertEqual(run_eval.main(['--resume',str(folder)]),0)
        self.assertEqual(len(self.calls),1)
        self.assertEqual(load(folder/'results.json')[0],first)
        save(folder/'dataset.json',self.rows[:1])
        with patch('run_eval.api',side_effect=self.api):
            with self.assertRaises(SystemExit) as e: run_eval.main(['--resume',str(folder)])
        self.assertEqual(e.exception.code,2)

    def test_validation_and_no_network(self):
        with patch('run_eval.api') as api:
            self.assertEqual(run_eval.main(self.args('--validate-only')),0)
            api.assert_not_called()
        self.assertFalse(self.output.exists())
        with patch('run_eval.api') as api:
            with self.assertRaises(SystemExit): run_eval.main(self.args('--phase','final','--split','test'))
            api.assert_not_called()
        bad=[dict(self.rows[0],split='development'),dict(self.rows[1],split='test',family_id='f1')]
        with self.assertRaises(ValueError):validate_dataset(bad)
        final=[dict(r,split='test',assessment_date='2025-01-01',reference_status='verified',reference_reviewer='tester',reference_reviewed_date='2026-11-12',reference_chunk_ids=['BE']) for r in self.rows]
        save(self.dataset,final)
        with patch('run_eval.api') as api:
            with self.assertRaises(SystemExit):run_eval.main(self.args('--phase','final','--split','test','--validate-only'))
            api.assert_not_called()

    def test_retrieval_dates_and_unknown_citations(self):
        cards=self.cards+[dict(self.cards[0],chunk_id='future',effective_from='2030-01-01')]
        selected=retrieve('cloud registration','Belgium',cards,20,'2025-01-01')
        self.assertEqual({r['chunk_id'] for r in selected},{'BE','EU'})
        self.assertEqual(retrieve('xyzzy','Belgium',cards,3),[])
        self.assertTrue(retrieve('employees','Belgium',cards,3))
        self.assertEqual(analyze.safe('=1+1'),"'=1+1")
        self.assertEqual(analyze.safe(None),'')

    def test_missing_model_creates_no_run(self):
        with patch('run_eval.api',side_effect=self.api):
            with self.assertRaises(SystemExit): run_eval.main(self.args('--models','missing'))
        self.assertFalse(self.output.exists())

    def test_prespecified_subset_repeats(self):
        with patch('run_eval.api',side_effect=self.api):
            self.assertEqual(run_eval.main(self.args('--repeats','3','--repeat-ids','1')),0)
        self.assertEqual(len(self.calls),16) 
        for folder in self.output.iterdir():
            rows=load(folder/'results.json')
            self.assertEqual(sum(r['id']==1 for r in rows),3)
            self.assertEqual(sum(r['id']==2 for r in rows),1)
            self.assertEqual(load(folder/'status.json')['expected_responses'],4)

    def test_review_integrity_unknown_citation_and_pending(self):
        with patch('run_eval.api',side_effect=self.api):
            run_eval.main(self.args('--limit','1'))
        folder=next(self.output.iterdir())
        rows=load(folder/'results.json')
        rows[0]['model_answer']='An unsupported claim [NOT-SUPPLIED]'
        save(folder/'results.json',rows)
        # Simulate an interrupted run with a larger expected snapshot.
        save(folder/'dataset.json',self.rows)
        records=analyze.read_records([folder])
        review=self.root/'integrity.csv'
        analyze.export(records,review)
        with review.open(encoding='utf-8-sig',newline='') as f: reviews=list(csv.DictReader(f))
        reviews[0]['answer_hash']='wrong-answer-hash'
        with review.open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=analyze.FIELDS);writer.writeheader();writer.writerows(reviews)
        with self.assertRaises(ValueError):analyze.apply_reviews(records,review)
        analyze.apply_reviews(records,None)
        out=self.root/'pending-analysis'
        analyze.summarize(records,out)
        self.assertEqual(load(out/'summary.json')[0]['pending'],1)
        with (out/'citation_checks.csv').open(encoding='utf-8-sig',newline='') as f:
            self.assertEqual(next(csv.DictReader(f))['unknown_cited_ids'],'NOT-SUPPLIED')

    def test_thesis_tables_and_cross_country_family(self):
        rows=self.rows+[dict(id=3,country='Ireland',question='cloud registration 3',expected_answer='x',split='development',family_id='f1')]
        save(self.dataset,rows)
        with patch('run_eval.api',side_effect=self.api):
            self.assertEqual(run_eval.main(self.args('--repeats','2','--repeat-ids','1')),0)
        records=analyze.read_records(sorted(self.output.iterdir()))
        review=self.root/'tables.csv'
        analyze.export(records,review)
        with review.open(encoding='utf-8-sig',newline='') as f: reviews=list(csv.DictReader(f))
        for r in reviews:
            r.update(human_score='wrong' if r['country']=='Ireland' else 'ok',reviewer='tester',reviewed_date='2026-11-13',decision_label='scope=yes')
        with review.open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=analyze.FIELDS);w.writeheader();w.writerows(reviews)
        analyze.apply_reviews(records,review)
        out=self.root/'tables'
        analyze.summarize(records,out)
        with (out/'table_overall.csv').open(encoding='utf-8-sig',newline='') as f: overall=list(csv.DictReader(f))
        self.assertEqual(len(overall),4)
        self.assertTrue(all(r['human_score']=='2/3 (67%)' and r['consistent_repeats']=='1/1' for r in overall))
        with (out/'table_cross_country.csv').open(encoding='utf-8-sig',newline='') as f: cross=list(csv.DictReader(f))
        self.assertTrue(all(r['family_id']=='f1' and r['Ireland'].startswith('wrong') and r['Belgium'].startswith('ok') for r in cross))
        self.assertIn('\\begin{tabular}',(out/'tables.tex').read_text(encoding='utf-8'))

    def test_input_checker(self):
        import check_inputs
        with patch('builtins.print'):
            self.assertEqual(check_inputs.main(['--dataset',str(self.dataset),'--evidence',str(self.evidence),'--countries','Belgium','--dev-target','0','--test-target','1']),1)
        cards=[dict(c,verification_status='verified',verified_by='tester',verified_on='2026-11-13',effective_from='2024-01-01') for c in self.cards]
        rows=[dict(r,country=c,split='test',family_id=f'x{i%3}',assessment_date='2026-11-13',reference_status='verified',reference_reviewer='tester',reference_reviewed_date='2026-11-13',reference_chunk_ids=['EU'],id=f'{c}{i}') for c in ('Belgium','Ireland') for i in range(3) for r in self.rows[:1]]
        save(self.dataset,rows);save(self.evidence,cards)
        with patch('builtins.print'):
            self.assertEqual(check_inputs.main(['--dataset',str(self.dataset),'--evidence',str(self.evidence),'--countries','Belgium','Ireland','--dev-target','0','--test-target','3']),0)


if __name__=='__main__':unittest.main()
