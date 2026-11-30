"""Deterministic BM25 lexical retrieval. No expected answers enter ranking."""
import math
import re
from collections import Counter
from common import eligible

VERSION = 'bm25-v2-k1-1.5-b-0.75'
STOP_WORDS = set('a an the and or of to in for with under we our is are be as it this that how must what i you your us at by on does do'.split())
# General terminology normalization, frozen with the code; no question-ID rules.
ALIASES = {'employees': 'staff', 'employee': 'staff', 'workers': 'staff', 'headcount': 'staff',
           'fte': 'staff', 'register': 'registration', 'registered': 'registration',
           'providers': 'provider', 'services': 'service', 'entities': 'entity',
           'classified': 'classification'}


def terms(text):
    return [ALIASES.get(t, t) for t in re.findall(r'[^\W_]+', text.casefold(), re.UNICODE) if t not in STOP_WORDS]


def retrieve(question, country, cards, top_k, assessment_date=None):
    pool = eligible(cards, {'country': country, 'assessment_date': assessment_date})
    if not pool:
        return []
    docs = [Counter(terms(c['text'] + ' ' + c['locator'])) for c in pool]
    lengths = [sum(d.values()) for d in docs]
    average = sum(lengths) / len(lengths) or 1
    query = set(terms(question))
    frequency = {t: sum(t in d for d in docs) for t in query}
    ranked = []
    for card, doc, length in zip(pool, docs, lengths):
        score = 0.0
        for token in query:
            tf = doc[token]
            if tf:
                idf = math.log(1 + (len(docs) - frequency[token] + 0.5) / (frequency[token] + 0.5))
                score += idf * tf * 2.5 / (tf + 1.5 * (0.25 + 0.75 * length / average))
        if score > 0:
            ranked.append({**card, 'retrieval_score': round(score, 8)})
    return sorted(ranked, key=lambda c: (-c['retrieval_score'], c['chunk_id']))[:top_k]


def format_evidence(cards):
    if not cards:
        return 'No matching evidence. State that the evidence is insufficient.'
    return '\n\n'.join(
        f"[{c['chunk_id']}] Source: {c['source_id']}; {c['locator']}\n"
        f"URL: {c['url']}\nRepresentation: {c.get('representation', 'unspecified')}\n"
        f"Verification: {c.get('verification_status', 'unverified')}\n"
        f"Applicable interval: {c.get('effective_from') or 'unknown'} to {c.get('effective_to') or 'unknown'}\n"
        f"Limitations: {c.get('version_limit', 'unspecified')}\n{c['text']}" for c in cards)
