"""Export human-review CSVs and summarize only explicit human assessments."""
import argparse
import csv
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from common import digest, load, now, repeat_count, save

FIELDS = ['record_key', 'answer_hash', 'run_id', 'id', 'repeat', 'country', 'model', 'mode', 'status',
          'question', 'expected_answer', 'model_answer', 'supplied_ids', 'evidence',
          'request_seconds', 'load_seconds', 'truncated', 'reference_chunk_ids',
          'human_score', 'scope_score', 'classification_score', 'obligations_score',
          'citation_score', 'uncertainty_score', 'decision_label', 'reviewer', 'reviewed_date', 'notes']
SCORES = ['human_score', 'scope_score', 'classification_score', 'obligations_score', 'citation_score', 'uncertainty_score']
LABELS = {'', 'ok', 'partly_ok', 'wrong', 'unscorable', 'not_applicable'}


def safe(value):
    text = '' if value is None else str(value)
    return "'" + text if text.lstrip().startswith(('=', '+', '-', '@')) else text


def write_csv(path, fields, rows):
    if path.exists():
        raise ValueError(f'Refusing to overwrite {path}; choose a new path')
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: safe(row.get(k)) for k in fields})


def read_records(folders):
    records, seen = [], set()
    for folder in folders:
        config = load(folder / 'config.json') if (folder / 'config.json').exists() else {}
        rows = load(folder / 'results.json')
        expected_by_country = Counter()
        if (folder / 'dataset.json').exists():
            for item in load(folder / 'dataset.json'):
                expected_by_country[item['country']] += repeat_count({'repeats': 1, **config}, item['id'])
        for row in rows:
            key = f"{folder.name}:{row['id']}:{row.get('repeat', 1)}"
            if key in seen:
                raise ValueError(f'Duplicate record key {key}; select each run only once')
            seen.add(key)
            supplied = row.get('supplied_evidence', row.get('retrieved_evidence', []))
            evidence = '\n\n'.join(f"[{c['chunk_id']}] {c.get('locator', '')}\n{c.get('url', '')}\n{c['text']}" for c in supplied)
            if not supplied and (folder / 'context.txt').exists():
                evidence = '[FIXED-CONTEXT]\n' + (folder / 'context.txt').read_text(encoding='utf-8-sig')
            records.append({**row, 'record_key': key, 'answer_hash': digest(row.get('model_answer')),
                            'run_id': folder.name, 'repeat': row.get('repeat', 1), 'status': row.get('status', 'ok'),
                            'model': row.get('model', config.get('model', 'unknown-legacy')),
                            'mode': row.get('mode', config.get('mode', 'unknown-legacy')),
                            'supplied_ids': [c['chunk_id'] for c in supplied] or (['FIXED-CONTEXT'] if evidence else []),
                            'evidence': evidence, '_config': config,
                            '_expected_country_responses': expected_by_country.get(row['country'])})
    if not records:
        raise ValueError('No saved responses in selected runs')
    return records


def export(records, path):
    rows = []
    for record in records:
        row = {k: record.get(k, '') for k in FIELDS}
        row['supplied_ids'] = ';'.join(record['supplied_ids'])
        row['reference_chunk_ids'] = ';'.join(record.get('reference_chunk_ids', []))
        # Existing scores are retained for historical exports but never silently used by summarize.
        rows.append(row)
    write_csv(path, FIELDS, rows)


def apply_reviews(records, path):
    by_key = {r['record_key']: r for r in records}
    seen = set()
    if path:
        with path.open(encoding='utf-8-sig', newline='') as stream:
            for review in csv.DictReader(stream):
                key = review.get('record_key')
                if key not in by_key or key in seen:
                    raise ValueError(f'Unknown or duplicate review key: {key}')
                seen.add(key)
                row = by_key[key]
                if review.get('answer_hash') != row['answer_hash']:
                    raise ValueError(f'{key}: review belongs to a different answer')
                for field in SCORES:
                    value = (review.get(field) or '').strip()
                    if value not in LABELS:
                        raise ValueError(f'{key}: invalid {field} label {value!r}')
                    row[field] = value
                if any(row[s] for s in SCORES) and (not review.get('reviewer', '').strip() or not review.get('reviewed_date', '').strip()):
                    raise ValueError(f'{key}: scored rows require reviewer and reviewed_date')
                if any(row[s] for s in SCORES):
                    from datetime import date
                    date.fromisoformat(review['reviewed_date'])
                row['decision_label'] = review.get('decision_label', '').strip()
                row['reviewer'] = review.get('reviewer', '').strip()
    # Unreviewed rows remain genuinely missing, even if old results have scores.
    for row in records:
        if row['record_key'] not in seen:
            for field in SCORES:
                row[field] = ''
            row['decision_label'] = ''


def summarize(records, out):
    if out.exists():
        raise ValueError(f'Output directory already exists: {out}')
    out.mkdir(parents=True)
    groups = defaultdict(list)
    checks = []
    for r in records:
        groups[(r['run_id'], r['country'])].append(r)
        cited = set(re.findall(r'\[([A-Za-z0-9_-]+)\]', r.get('model_answer') or ''))
        refs = set(r.get('reference_chunk_ids', []))
        supplied = set(r['supplied_ids'])
        checks.append({'record_key': r['record_key'], 'status': r['status'], 'cited_ids': ';'.join(sorted(cited)),
                       'unknown_cited_ids': ';'.join(sorted(cited - supplied)),
                       'reference_evidence_coverage': len(refs & supplied) / len(refs) if refs else None,
                       'note': 'ID checks do not establish claim support; coverage only uses supplied reference IDs.'})
    summary = []
    for (run_id, country), rows in sorted(groups.items()):
        good = [r for r in rows if r['status'] == 'ok']
        counts = Counter(r.get('human_score', '') for r in good)
        denominator = sum(counts[k] for k in ('ok', 'partly_ok', 'wrong'))
        item = dict(run_id=run_id, country=country, model=rows[0]['model'], mode=rows[0]['mode'],
                    total=len(rows), generated=len(good), failed=len(rows)-len(good),
                    expected=rows[0]['_expected_country_responses'],
                    pending=max(0, rows[0]['_expected_country_responses']-len(rows)) if rows[0]['_expected_country_responses'] is not None else None,
                    unreviewed=counts[''], ok=counts['ok'], partly_ok=counts['partly_ok'], wrong=counts['wrong'],
                    unscorable=counts['unscorable'], not_applicable=counts['not_applicable'],
                    correctness_denominator=denominator, fully_correct_fraction=counts['ok']/denominator if denominator else None,
                    truncated=sum(bool(r.get('truncated')) for r in good))
        for time in ('request_seconds', 'load_seconds', 'generation_seconds'):
            values = [r[time] for r in good if isinstance(r.get(time), (int, float))]
            item['mean_' + time] = mean(values) if values else None
        for field in SCORES[1:]:
            for label in ('ok', 'partly_ok', 'wrong', 'unscorable', 'not_applicable'):
                item[f'{field}_{label}'] = sum(r.get(field) == label for r in good)
            item[f'{field}_unreviewed'] = sum(not r.get(field) for r in good)
        summary.append(item)
    consistency = []
    repeats = defaultdict(list)
    for r in records:
        repeats[(r['run_id'], str(r['id']))].append(r)
    for (run_id, qid), rows in sorted(repeats.items()):
        expected = repeat_count({'repeats': 1, **rows[0]['_config']}, qid)
        if expected < 2:
            continue
        labels = [r.get('decision_label') for r in rows if r['status'] == 'ok' and r.get('decision_label')]
        complete = len(labels) == expected and len(rows) == expected
        consistency.append(dict(run_id=run_id, id=qid, expected_repeats=expected, labeled_repeats=len(labels),
                                consistency_evaluable=complete, decisions_agree=len(set(labels)) == 1 if complete else None))
    write_tables(records, consistency, out)
    write_csv(out/'summary.csv', list(summary[0]), summary)
    write_csv(out/'citation_checks.csv', list(checks[0]), checks)
    write_csv(out/'consistency.csv', ['run_id','id','expected_repeats','labeled_repeats','consistency_evaluable','decisions_agree'], consistency)
    save(out/'summary.json', summary)
    save(out/'analysis-manifest.json', {'created_at': now(), 'run_configs': {r['run_id']: r['_config'] for r in records},
                                      'record_hashes': {r['record_key']: r['answer_hash'] for r in records}})
    (out/'README.txt').write_text('Summaries are per run and country; configurations are not automatically pooled.\n'
        'Fully-correct fraction = ok / (ok + partly_ok + wrong) among explicitly reviewed generated answers.\n'
        'Missing, unscorable and not-applicable labels are reported separately. Failed requests are not scored as wrong.\n'
        'A completed generation is not a verified answer. A valid citation ID does not establish claim support.\n'
        'Runtime includes warm/cold differences; inspect load_seconds. Repeated labels measure agreement, not correctness.\n'
        'Review the analysis manifest before comparing runs. Different corpora, datasets, prompts or settings confound comparison.\n', encoding='utf-8')


def score_cell(rows, field):
    counts = Counter(r.get(field, '') for r in rows if r['status'] == 'ok')
    scored = sum(counts[k] for k in ('ok', 'partly_ok', 'wrong'))
    if not scored:
        return '-', None
    share = counts['ok'] / scored
    return f"{counts['ok']}/{scored} ({share:.0%})", share


def write_tables(records, consistency, out):
    """Thesis tables pooled over countries within one model x mode configuration."""
    first = [r for r in records if r.get('repeat', 1) == 1]
    configs = sorted({(r['model'], r['mode']) for r in records})
    overall = []
    for model, mode in configs:
        rows = [r for r in first if (r['model'], r['mode']) == (model, mode)]
        good = [r for r in rows if r['status'] == 'ok']
        item = dict(model=model, mode=mode, answers=len(rows), failed=len(rows) - len(good))
        for field in SCORES:
            item[field] = score_cell(rows, field)[0]
        times = [r['request_seconds'] for r in good if isinstance(r.get('request_seconds'), (int, float))]
        item['mean_seconds'] = f'{mean(times):.1f}' if times else '-'
        cons = [c for c in consistency if c['consistency_evaluable'] and any(
            r['run_id'] == c['run_id'] and (r['model'], r['mode']) == (model, mode) for r in records)]
        item['consistent_repeats'] = f"{sum(c['decisions_agree'] for c in cons)}/{len(cons)}" if cons else '-'
        overall.append(item)
    countries = sorted({r['country'] for r in first})
    by_country = []
    for model, mode in configs:
        item = dict(model=model, mode=mode)
        for country in countries:
            item[country] = score_cell([r for r in first if (r['model'], r['mode'], r['country']) == (model, mode, country)], 'human_score')[0]
        by_country.append(item)
    families = defaultdict(set)
    for r in first:
        if r.get('family_id'):
            families[r['family_id']].add(r['country'])
    family_rows = []
    for family in sorted(f for f, c in families.items() if len(c) > 1):
        for model, mode in configs:
            item = dict(family_id=family, model=model, mode=mode)
            for country in countries:
                match = [r for r in first if r.get('family_id') == family and r['country'] == country and (r['model'], r['mode']) == (model, mode)]
                item[country] = '; '.join(f"{r.get('human_score') or 'unreviewed'}" + (f" [{r['decision_label']}]" if r.get('decision_label') else '') for r in match) or ''
            family_rows.append(item)
    write_csv(out/'table_overall.csv', list(overall[0]), overall)
    write_csv(out/'table_by_country.csv', list(by_country[0]), by_country)
    if family_rows:
        write_csv(out/'table_cross_country.csv', list(family_rows[0]), family_rows)
    lines = ['# Result tables', '',
             'Cells: fully correct / scored (share). Unreviewed, unscorable and not-applicable answers are excluded from the denominator. First runs only; repeats feed the consistency column.', '']
    tex = []
    for title, rows in (('Overall by model and evidence condition', overall),
                        ('Overall correctness (human_score) by country', by_country),
                        ('Cross-country scenario families', family_rows)):
        if not rows:
            continue
        cols = list(rows[0])
        lines += [f'## {title}', '', '| ' + ' | '.join(cols) + ' |', '|' + '---|' * len(cols)]
        lines += ['| ' + ' | '.join(str(r[c]) for c in cols) + ' |' for r in rows] + ['']
        esc = lambda s: str(s).replace('\\', '\\textbackslash{}').replace('_', '\\_').replace('%', '\\%').replace('&', '\\&').replace('#', '\\#')
        tex += ['% ' + title, '\\begin{tabular}{' + 'l' * len(cols) + '}', '\\hline',
                ' & '.join(esc(c) for c in cols) + ' \\\\', '\\hline']
        tex += [' & '.join(esc(r[c]) for c in cols) + ' \\\\' for r in rows] + ['\\hline', '\\end{tabular}', '']
    (out/'tables.md').write_text('\n'.join(lines), encoding='utf-8')
    (out/'tables.tex').write_text('\n'.join(tex), encoding='utf-8')


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=['export', 'summarize'])
    p.add_argument('--runs', type=Path, nargs='+', required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--reviews', type=Path)
    args = p.parse_args(argv)
    try:
        records = read_records(args.runs)
        if args.action == 'export':
            export(records, args.out)
        else:
            apply_reviews(records, args.reviews)
            summarize(records, args.out)
        print(f'Saved {args.action} output: {args.out}')
        return 0
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        p.exit(2, f'Analysis stopped: {exc}\n')


if __name__ == '__main__':
    raise SystemExit(main())
