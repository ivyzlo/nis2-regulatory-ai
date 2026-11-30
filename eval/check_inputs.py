"""Readiness report for the final dataset and evidence corpus (offline, no model calls).

Reports what is still missing before a final run: scenario counts per country and split,
cross-country families, unverified references or cards, and the largest fixed-mode prompt
per country compared with the runner's prompt-size guard. Exit code 0 = ready for --phase final.
"""
import argparse
import random
from collections import Counter, defaultdict
from pathlib import Path
from common import eligible, load, make_prompt, validate_cards, validate_dataset
from retrieval import format_evidence

COUNTRIES = ['Belgium', 'Ireland', 'Czech Republic', 'Hungary', 'Denmark']


def card_problems(card):
    missing = []
    if card.get('verification_status') != 'verified':
        missing.append(f"verification_status={card.get('verification_status')!r}")
    for field in ('verified_by', 'verified_on', 'effective_from'):
        if not card.get(field):
            missing.append(field)
    return missing


def row_problems(row):
    missing = []
    if row.get('reference_status') != 'verified':
        missing.append(f"reference_status={row.get('reference_status')!r}")
    for field in ('family_id', 'assessment_date', 'reference_reviewer', 'reference_reviewed_date'):
        if not row.get(field):
            missing.append(field)
    if not row.get('reference_chunk_ids'):
        missing.append('reference_chunk_ids')
    return missing


def report(rows, cards, countries, dev_target, test_target, max_chars, repeat_n, seed):
    problems = 0
    print('== Structure')
    try:
        validate_dataset(rows)
        validate_cards(cards)
        print('Dataset and evidence pass structural validation.')
    except ValueError as exc:
        print('STRUCTURE ERROR:', exc)
        return 1

    todo = [str(r['id']) for r in rows if 'TODO' in str(r)] + [c['chunk_id'] for c in cards if 'TODO' in str(c)]
    if todo:
        problems += 1
        print('Still contain TODO placeholders:', ' '.join(todo))

    print('\n== Scenario counts (development / test; target %d / %d per country)' % (dev_target, test_target))
    counts = Counter((r['country'], r.get('split', 'development')) for r in rows)
    for country in countries:
        dev, test = counts[(country, 'development')], counts[(country, 'test')]
        flag = '' if dev >= dev_target and test >= test_target else '  <-- short'
        problems += bool(flag)
        print(f'{country:16} {dev:3} / {test:3}{flag}')
    extra = {c for c, _ in counts} - set(countries)
    if extra:
        print('Rows for countries outside the study list:', ', '.join(sorted(extra)))

    print('\n== Cross-country families (same family_id in 2+ countries)')
    families = defaultdict(set)
    for r in rows:
        if r.get('family_id'):
            families[r['family_id']].add((r['country'], r.get('split', 'development')))
    cross = {f: v for f, v in families.items() if len({c for c, _ in v}) > 1}
    for family, members in sorted(cross.items()):
        split = {s for _, s in members}
        print(f"{family:20} {'/'.join(sorted(split)):12} {', '.join(sorted(c for c, _ in members))}")
    cross_test = sum('test' in {s for _, s in v} for v in cross.values())
    if cross_test < 3:
        problems += 1
        print(f'Only {cross_test} cross-country test families; the plan targets at least 3.')

    print('\n== Evidence per country (fixed-mode prompt size vs guard %d chars)' % max_chars)
    known = {c['chunk_id'] for c in cards}
    by_country = Counter(c['jurisdiction'] for c in cards)
    for country in countries:
        country_rows = [r for r in rows if r['country'] == country]
        largest = 0
        for r in country_rows:
            pool = sorted(eligible(cards, r), key=lambda c: c['chunk_id'])
            largest = max(largest, len(make_prompt(r['question'], format_evidence(pool), r.get('assessment_date'))))
        flag = '  <-- exceeds guard' if largest > max_chars else ''
        if not by_country[country]:
            flag = '  <-- no national cards'
        problems += bool(flag)
        print(f'{country:16} cards={by_country[country]:3}  largest fixed prompt={largest:6}{flag}')
    print(f"{'EU':16} cards={by_country['EU']:3}")

    print('\n== Test references not yet final')
    unready = 0
    for r in rows:
        if r.get('split') != 'test':
            continue
        missing = row_problems(r)
        absent = [i for i in r.get('reference_chunk_ids', []) if i not in known]
        if absent:
            missing.append('unknown chunk IDs ' + ','.join(absent))
        if missing:
            unready += 1
            print(f"{r['id']} ({r['country']}):{'; '.join(missing)}")
    print('none' if not unready else f'{unready} test rows need attention')
    problems += unready

    print('\n== Evidence cards not yet final (used by test rows)')
    used = set()
    for r in rows:
        if r.get('split') == 'test':
            used |= {c['chunk_id'] for c in eligible(cards, r)}
    bad = 0
    for card in cards:
        if card['chunk_id'] in used:
            missing = card_problems(card)
            if missing:
                bad += 1
                print(f"{card['chunk_id']}: {'; '.join(missing)}")
    print('none' if not bad else f'{bad} cards need attention')
    problems += bad

    tests = sorted((r for r in rows if r.get('split') == 'test'), key=lambda r: str(r['id']))
    if tests and repeat_n:
        rng = random.Random(seed)
        by_c = defaultdict(list)
        for r in tests:
            by_c[r['country']].append(str(r['id']))
        picks = []
        order = [c for c in countries if by_c[c]]
        while len(picks) < min(repeat_n, len(tests)):
            for country in order:
                pool = [i for i in by_c[country] if i not in picks]
                if pool and len(picks) < repeat_n:
                    picks.append(rng.choice(pool))
        print(f'\n== Proposed repeat IDs (seed {seed}, chosen before any final answers): {" ".join(picks)}')

    print('\nREADY for --phase final.' if not problems else f'\nNOT READY: {problems} issue group(s) above.')
    return 0 if not problems else 1


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dataset', type=Path, required=True)
    p.add_argument('--evidence', type=Path, nargs='+', required=True, help='One or more card files; combined')
    p.add_argument('--countries', nargs='+', default=COUNTRIES)
    p.add_argument('--dev-target', type=int, default=4)
    p.add_argument('--test-target', type=int, default=6)
    p.add_argument('--max-prompt-chars', type=int, default=18000)
    p.add_argument('--repeat-n', type=int, default=6)
    p.add_argument('--seed', type=int, default=20261113)
    p.add_argument('--write-corpus', type=Path, help='Save the combined evidence list to this file')
    args = p.parse_args(argv)
    cards = [c for path in args.evidence for c in load(path)]
    if args.write_corpus:
        from common import save
        if args.write_corpus.exists():
            p.exit(2, f'Refusing to overwrite {args.write_corpus}\n')
        save(args.write_corpus, cards)
        print(f'Combined corpus saved: {args.write_corpus} ({len(cards)} cards)')
    return report(load(args.dataset), cards, args.countries, args.dev_target, args.test_target,
                  args.max_prompt_chars, args.repeat_n, args.seed)


if __name__ == '__main__':
    raise SystemExit(main())
