"""Answer one NIS2 applicability question with the prompt, evidence and settings of the final experiment."""
import argparse
import json
import re
from time import perf_counter
from common import BASE, load, make_prompt
from run_eval import api, evidence_for

COUNTRIES = ['Belgium', 'Czech Republic', 'Denmark', 'Hungary', 'Ireland']
DEFAULT_MODEL = 'qwen2.5:7b'
MODELS = {'qwen2.5:7b': 'qwen2.5 7B', 'llama3.1:8b': 'llama3.1 8B', 'mistral:latest': 'mistral 7B'}
CORPUS = BASE / 'data/final-corpus.json'
OPTIONS = {'temperature': 0.0, 'seed': 42, 'num_ctx': 8192, 'num_predict': 768}


def answer(question, country, mode='fixed', model=DEFAULT_MODEL, date=None, corpus=CORPUS):
    """Return the evidence given to the model, its answer, the IDs it cites and cited IDs it was not given."""
    item = {'question': question, 'country': country, 'assessment_date': date or None}
    chosen, evidence = evidence_for(item, {'mode': mode, 'top_k': 3}, load(corpus), '')
    prompt = make_prompt(question, evidence, date or None)
    if len(prompt) > 18000:
        raise ValueError('The prompt is too long for the context window used in the experiment.')
    started = perf_counter()
    result = api('chat', {'model': model, 'messages': [{'role': 'user', 'content': prompt}],
                          'stream': False, 'options': OPTIONS}, 600)
    text = result['message']['content'].strip()
    supplied = [c['chunk_id'] for c in chosen]
    bracketed = set(re.findall(r'\[([A-Z]{2}-[A-Z0-9-]+)', text))
    named = {c for c in supplied if re.search(r'(?<![A-Z0-9-])' + re.escape(c) + r'(?![A-Z0-9-])', text)}
    cited = sorted(bracketed | named)
    return {'evidence': chosen, 'answer': text, 'cited': cited, 'unknown': sorted(bracketed - set(supplied)),
            'seconds': perf_counter() - started}


SUMMARY_PROMPT = """Below is an answer about whether an organisation falls under NIS2 rules in one EU country.
Summarise only what the answer itself says. Do not add, correct or guess anything.
Reply with JSON only, with these keys:
"covered": "Yes", "No" or "Unclear",
"classification": a short phrase such as "Essential", "Important", "Higher-obligations regime", "Lower-obligations regime", or "Not stated",
"registration": one short sentence on where and when to register, or "Not stated".

Answer:
"""


def summarize(text, model=DEFAULT_MODEL):
    """Ask the model to condense its own answer into three fields. Returns None if the reply is not usable."""
    result = api('chat', {'model': model, 'messages': [{'role': 'user', 'content': SUMMARY_PROMPT + text}],
                          'stream': False, 'format': 'json', 'options': {**OPTIONS, 'num_predict': 200}}, 300)
    try:
        data = json.loads(result['message']['content'])
    except (KeyError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    out = {key: ' '.join(str(data.get(key) or 'Not stated').split())[:200] for key in ('covered', 'classification', 'registration')}
    if out['covered'] not in ('Yes', 'No', 'Unclear'):
        out['covered'] = 'Unclear'
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('question', help='Describe the organisation or service and what you want to know')
    p.add_argument('--country', required=True, choices=COUNTRIES)
    p.add_argument('--mode', choices=['fixed', 'retrieval'], default='fixed',
                   help='fixed: all cards of the country; retrieval: top 3 cards by BM25')
    p.add_argument('--model', default=DEFAULT_MODEL)
    p.add_argument('--date', help='Assessment date (YYYY-MM-DD); evidence not valid on that date is left out')
    p.add_argument('--corpus', default=str(CORPUS))
    args = p.parse_args()
    try:
        out = answer(args.question, args.country, args.mode, args.model, args.date, args.corpus)
    except ValueError as exc:
        p.exit(1, f'{exc}\n')
    print('Evidence given to the model:', ', '.join(c['chunk_id'] for c in out['evidence']) or 'none')
    print('\n' + out['answer'] + '\n')
    print('Cited evidence:', ', '.join(out['cited']) or 'none')
    if out['unknown']:
        print('Warning: cited IDs that were not in the evidence:', ', '.join(out['unknown']))
    print('Check every conclusion against the cited sources. The model may hallucinate or misinterpret the evidence.')


if __name__ == '__main__':
    main()
