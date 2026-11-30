"""Versioned local Ollama experiments; run --help for the command interface."""
import argparse
import json
import platform
import sys
from pathlib import Path
from time import perf_counter, sleep
import requests
from common import BASE, PROMPT_VERSION, code_hashes, digest, eligible, load, make_prompt, now, repeat_count, save, validate_cards, validate_dataset
from retrieval import VERSION, format_evidence, retrieve


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--model', default='mistral:latest')
    p.add_argument('--models', nargs='+', help='Run all listed installed models sequentially')
    p.add_argument('--mode', choices=['fixed', 'retrieval', 'both'], default='fixed')
    p.add_argument('--dataset', type=Path, default=BASE / 'data/dataset.json')
    p.add_argument('--context', type=Path, default=BASE / 'data/context.txt')
    p.add_argument('--evidence', type=Path, help='Use the SAME corpus in fixed and retrieval modes')
    p.add_argument('--country')
    p.add_argument('--limit', type=int)
    p.add_argument('--split', choices=['all', 'development', 'test'], default='all')
    p.add_argument('--phase', choices=['development', 'final'], default='development')
    p.add_argument('--top-k', type=int, default=3)
    p.add_argument('--repeats', type=int, default=1)
    p.add_argument('--repeat-ids', nargs='+', help='Prespecified question IDs to repeat; all other questions run once')
    p.add_argument('--temperature', type=float, default=0.0)
    p.add_argument('--seed', type=int, default=42)
    p.add_argument('--num-ctx', type=int, default=8192)
    p.add_argument('--num-predict', type=int, default=768)
    p.add_argument('--max-prompt-chars', type=int, default=18000, help='Reject oversized prompts, never silently truncate locally; not a token guarantee')
    p.add_argument('--timeout', type=int, default=600)
    p.add_argument('--retries', type=int, default=1, help='Extra attempts after a transient failure')
    p.add_argument('--output-root', type=Path, default=BASE / 'results')
    p.add_argument('--resume', type=Path, help='Resume one new-format run using its saved configuration and inputs')
    p.add_argument('--validate-only', action='store_true', help='Validate/plan offline, without creating a run or calling Ollama')
    return p


def api(path, payload=None, timeout=15):
    url = 'http://localhost:11434/api/' + path
    response = requests.get(url, timeout=timeout) if payload is None else requests.post(url, json=payload, timeout=timeout)
    response.raise_for_status()
    return response.json()


def inventory():
    return api('tags')['models'], api('version')


def identify(name, models):
    normalized = name if ':' in name else name + ':latest'
    for model in models:
        if model.get('name', model.get('model')) in (name, normalized):
            if not model.get('digest'):
                raise ValueError('Ollama did not supply a model digest')
            return model
    raise ValueError(f'Model {name} is not installed. Check ollama list.')


def evidence_for(item, config, cards, context):
    if not cards:
        return [], '[FIXED-CONTEXT] Legacy manually prepared context; current legal verification not established.\n' + context
    if config['mode'] == 'retrieval':
        chosen = retrieve(item['question'], item['country'], cards, config['top_k'], item.get('assessment_date'))
    else:
        chosen = sorted(eligible(cards, item), key=lambda c: c['chunk_id'])
    return chosen, format_evidence(chosen)


def execute(folder, config, dataset, cards, context, existing=None):
    rows = existing or []
    successful = {(str(r['id']), r['repeat']) for r in rows if r['status'] == 'ok'}
    print(f'Run: {folder}', flush=True)
    for item in dataset:
        for repeat in range(1, repeat_count(config, item['id']) + 1):
            key = (str(item['id']), repeat)
            if key in successful:
                continue
            started = perf_counter()
            chosen, evidence = evidence_for(item, config, cards, context)
            retrieval_seconds = perf_counter() - started
            prompt = make_prompt(item['question'], evidence, item.get('assessment_date'))
            row = dict(id=item['id'], repeat=repeat, country=item['country'], question=item['question'],
                       expected_answer=item['expected_answer'], reference_chunk_ids=item.get('reference_chunk_ids', []),
                       family_id=item.get('family_id'), split=item.get('split', 'development'),
                       model=config['model'], mode=config['mode'], status='error', model_answer=None,
                       human_score=None, prompt=prompt, supplied_evidence=chosen,
                       retrieval_seconds=round(retrieval_seconds, 6), created_at=now())
            attempts = []
            if len(prompt) > config['max_prompt_chars']:
                row['error'] = 'Prompt exceeds configured character guard. Reduce corpus or choose an adequate context budget before freezing; no automatic truncation.'
            else:
                for attempt in range(config['retries'] + 1):
                    start = perf_counter()
                    try:
                        result = api('chat', {'model': config['model'], 'messages': [{'role': 'user', 'content': prompt}],
                                             'stream': False, 'options': config['options'], 'keep_alive': '5m'}, config['timeout'])
                        if not result.get('done') or not result.get('message', {}).get('content', '').strip():
                            raise ValueError('Incomplete or empty model response')
                        row.update(status='ok', model_answer=result['message']['content'], error=None,
                                   request_seconds=round(perf_counter() - start, 6), raw_response=result,
                                   load_seconds=result.get('load_duration', 0) / 1e9 if 'load_duration' in result else None,
                                   generation_seconds=result.get('eval_duration', 0) / 1e9 if 'eval_duration' in result else None,
                                   prompt_tokens=result.get('prompt_eval_count'), output_tokens=result.get('eval_count'),
                                   truncated=result.get('done_reason') == 'length')
                        attempts.append({'time': now(), 'status': 'ok', 'seconds': row['request_seconds']})
                        break
                    except (requests.RequestException, ValueError, KeyError) as exc:
                        row['error'] = str(exc)
                        attempts.append({'time': now(), 'status': 'error', 'seconds': perf_counter() - start, 'error': str(exc)})
                        if attempt < config['retries']:
                            sleep(1)
            row['attempts'] = attempts
            with (folder / 'attempts.jsonl').open('a', encoding='utf-8') as log:
                log.write(json.dumps({'id': item['id'], 'repeat': repeat, 'time': now(), 'attempts': attempts, 'error': row.get('error')}) + '\n')
            rows = [r for r in rows if (str(r['id']), r['repeat']) != key] + [row]
            save(folder / 'results.json', rows)
            print(f"Q{item['id']} repeat {repeat}: {row['status']}" + (f" - {row['error']}" if row.get('error') else ''), flush=True)
    errors = sum(r['status'] != 'ok' for r in rows)
    expected = sum(repeat_count(config, item['id']) for item in dataset)
    save(folder / 'status.json', {'updated_at': now(), 'expected_responses': expected,
                                'saved_responses': len(rows), 'errors': errors,
                                'state': 'complete' if not errors and len(rows) == expected else 'incomplete'})
    return errors


def resume(folder):
    config, dataset, cards = load(folder / 'config.json'), load(folder / 'dataset.json'), load(folder / 'evidence.json')
    context = (folder / 'context.txt').read_text(encoding='utf-8')
    if config.get('schema_version') != 2:
        raise ValueError('Only schema-v2 runs can resume; historical runs are preserved')
    if config['code_hashes'] != code_hashes():
        raise ValueError('Code changed since this run. Start a new run instead of mixing implementations.')
    if config['input_hashes'] != {'dataset': digest(dataset), 'evidence': digest(cards), 'context': digest(context)}:
        raise ValueError('Saved input snapshot changed; refusing resume')
    if config['config_hash'] != digest({k: v for k, v in config.items() if k != 'config_hash'}):
        raise ValueError('Run configuration changed; refusing resume')
    models, version = inventory()
    if identify(config['model'], models)['digest'] != config['model_info']['digest'] or version != config['ollama_version']:
        raise ValueError('Model digest or Ollama version changed; start a new run')
    existing = load(folder / 'results.json') if (folder / 'results.json').exists() else []
    return execute(folder, config, dataset, cards, context, existing)


def main(argv=None):
    p = parser()
    args = p.parse_args(argv)
    try:
        if args.resume:
            if args.validate_only:
                raise ValueError('--resume and --validate-only cannot be combined')
            return 1 if resume(args.resume.resolve()) else 0
        for field in ('top_k', 'repeats', 'num_ctx', 'num_predict', 'max_prompt_chars', 'timeout'):
            if getattr(args, field) < 1:
                raise ValueError(f'{field} must be positive')
        if args.limit is not None and args.limit < 1 or args.retries < 0 or not 0 <= args.temperature <= 2:
            raise ValueError('Invalid limit, retries or temperature')
        all_rows = load(args.dataset)
        validate_dataset(all_rows, args.phase == 'final')
        dataset = [r for r in all_rows if (not args.country or r['country'].casefold() == args.country.casefold())
                   and (args.split == 'all' or r.get('split', 'development') == args.split)]
        if args.limit:
            dataset = dataset[:args.limit]
        if not dataset:
            raise ValueError('No questions match the selected filters')
        if args.repeat_ids is not None:
            if args.repeats < 2 or len(set(args.repeat_ids)) != len(args.repeat_ids) or not set(args.repeat_ids) <= {str(r['id']) for r in dataset}:
                raise ValueError('--repeat-ids must be unique selected question IDs, with --repeats at least 2')
        if args.phase == 'final' and (args.split != 'test' or not args.evidence or args.limit):
            raise ValueError('Final runs require --split test, --evidence and no --limit')
        cards = load(args.evidence) if args.evidence else []
        if args.mode in ('retrieval', 'both') and not cards:
            raise ValueError('--evidence is required for retrieval/both')
        context = '' if cards else args.context.read_text(encoding='utf-8-sig')
        if cards:
            validate_cards(cards)
            for row in dataset:
                pool = eligible(cards, row)
                if not any(c['jurisdiction'].casefold() == row['country'].casefold() for c in pool):
                    raise ValueError(f"Q{row['id']}: no eligible national evidence for {row['country']}")
                if args.phase == 'final':
                    if any(c.get('verification_status') != 'verified' or not c.get('effective_from') or not c.get('verified_by') or not c.get('verified_on') for c in pool):
                        raise ValueError('Final evidence requires verified status, reviewer/date and effective_from (use documented historical applicability where needed)')
                    from datetime import date
                    for card in pool:
                        date.fromisoformat(card['verified_on'])
                    if not set(row['reference_chunk_ids']) <= {c['chunk_id'] for c in pool}:
                        raise ValueError(f"Q{row['id']}: reference evidence absent from eligible corpus")
        names = args.models or [args.model]
        modes = ['fixed', 'retrieval'] if args.mode == 'both' else [args.mode]
        if len(set(names)) != len(names):
            raise ValueError('Duplicate model names')
        per_run = sum(repeat_count({'repeats': args.repeats, 'repeat_ids': args.repeat_ids}, r['id']) for r in dataset)
        print(f'Plan: {len(dataset)} questions; {per_run} responses per configuration x {len(names)} model(s) x {len(modes)} mode(s) = {per_run*len(names)*len(modes)} responses')
        if args.validate_only:
            print('Inputs validated offline. Model availability and legal correctness were not checked.')
            return 0
        models, version = inventory()
        model_info = {name: identify(name, models) for name in names}
        if len({info['digest'] for info in model_info.values()}) != len(names):
            raise ValueError('Selected model names resolve to duplicate model digests')
        args.output_root.mkdir(parents=True, exist_ok=True)
        errors = 0
        for name in names:
            for mode in modes:
                config = dict(schema_version=2, created_at=now(), phase=args.phase, model=name, mode=mode,
                              repeats=args.repeats, repeat_ids=args.repeat_ids, top_k=args.top_k, options={'temperature': args.temperature, 'seed': args.seed, 'num_ctx': args.num_ctx, 'num_predict': args.num_predict},
                              timeout=args.timeout, retries=args.retries, max_prompt_chars=args.max_prompt_chars,
                              prompt_version=PROMPT_VERSION, retriever=VERSION, model_info=model_info[name], ollama_version=version,
                              python=sys.version, platform=platform.platform(), requests_version=requests.__version__,
                              code_hashes=code_hashes(), input_hashes={'dataset': digest(dataset), 'evidence': digest(cards), 'context': digest(context)},
                              dataset_full_hash=digest(all_rows), selection={'country': args.country, 'split': args.split, 'limit': args.limit},
                              evidence_condition='shared-corpus' if cards else 'legacy-context',
                              repeat_policy='same seed/settings across repeats; measures operational repeatability')
                config['config_hash'] = digest(config)
                folder = args.output_root / now().replace(':', '').replace('-', '').replace('+0000', 'Z')
                folder.mkdir()
                (folder / 'source').mkdir()
                for filename in config['code_hashes']:
                    (folder / 'source' / filename).write_bytes((BASE / 'eval' / filename).read_bytes())
                save(folder / 'config.json', config)
                save(folder / 'dataset.json', dataset)
                save(folder / 'evidence.json', cards)
                (folder / 'context.txt').write_text(context, encoding='utf-8')
                save(folder / 'results.json', [])
                save(folder / 'status.json', {'state': 'running', 'expected_responses': per_run})
                errors += execute(folder, config, dataset, cards, context)
        print('Experiment suite finished.' + (' Some answers failed; use --resume on affected runs.' if errors else ' All answers saved.'))
        return 1 if errors else 0
    except (OSError, ValueError, KeyError, requests.RequestException) as exc:
        p.exit(2, f'Experiment stopped: {exc}\nIf connection was refused, start Ollama and check ollama list.\n')


if __name__ == '__main__':
    raise SystemExit(main())
