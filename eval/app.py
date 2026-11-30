"""Local web page for asking NIS2 applicability questions. Run it, then open http://127.0.0.1:8000"""
import html
import re
import webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs
import requests
from ask import COUNTRIES, DEFAULT_MODEL, MODELS, answer, summarize
from run_eval import api

ADDRESS = ('127.0.0.1', 8000)
ALL = 'all'
MODES = {'fixed': 'All cards for the country', 'retrieval': 'Top 3 cards (BM25)'}
NO_OLLAMA = 'Ollama is not reachable. Start Ollama, then try again.'
EXAMPLES = [
    ('Managed service provider, Hungary', 'Hungary',
     'We are a managed service provider offering business-to-business ICT services. We have 60 employees, '
     'EUR 8 million turnover and a EUR 6 million balance sheet, and we are established only in Hungary. '
     'Are we covered, how are we classified, and where and when must we register?'),
    ('Registration in Ireland', 'Ireland',
     'An Irish company with 300 employees in an Annex I sector read that NIS2 has applied since 18 October 2024. '
     'It has not registered anywhere. Is it in breach of an Irish NIS2 registration obligation?'),
    ('Cloud provider with a Brussels office', 'Belgium',
     'A cloud computing provider with 300 employees has an office with 40 staff in Brussels, but its cybersecurity '
     'risk-management decisions are taken at its headquarters in Amsterdam, where most of its EU employees work. '
     'Does it fall under the Belgian NIS2 law?'),
    ('Small DNS operator, Czech Republic', 'Czech Republic',
     'A Czech web-hosting company with 8 employees runs authoritative DNS for 3,000 second-level domains of its '
     'customers. It offers no public recursive DNS. Is its DNS service regulated under the Czech Cybersecurity Act?'),
]

WEB = Path(__file__).resolve().parent / 'web'
PAGE = (WEB / 'index.html').read_text(encoding='utf-8')
STATIC = {'/style.css': ('style.css', 'text/css'), '/script.js': ('script.js', 'text/javascript')}

EMPTY = '<p class="empty">The result appears here: a short verdict first, then the full answer and the evidence behind it.</p>'


def choices(name, values, selected, disabled=()):
    return ''.join(f'<input type="radio" id="{name}-{i}" name="{name}" value="{html.escape(v)}"'
                   f'{" checked" if v == selected else ""}{" disabled" if v in disabled else ""}>'
                   f'<label for="{name}-{i}">{html.escape(label)}{" (not installed)" if v in disabled else ""}</label>'
                   for i, (v, label) in enumerate(values))


def installed_models():
    """The models of MODELS that Ollama has installed, or None if Ollama is not running."""
    try:
        names = {m.get('name', m.get('model')) for m in api('tags', timeout=3)['models']}
    except (requests.RequestException, KeyError, ValueError):
        return None
    return [m for m in MODELS if m in names]


def status_html(installed):
    if installed is None:
        return ('<div class="status"><p><strong>Ollama is not running.</strong> Start the Ollama app, then reload this page. '
                'Not installed yet? Download it from ollama.com.</p></div>')
    missing = [m for m in MODELS if m not in installed]
    if not missing:
        return ''
    pulls = ' '.join(f'<code>ollama pull {html.escape(m)}</code>' for m in missing)
    lead = 'No model is installed yet.' if not installed else 'Not installed yet: ' + html.escape(', '.join(MODELS[m] for m in missing)) + '.'
    return (f'<div class="status"><p><strong>{lead}</strong> To install, run in a terminal: {pulls} '
            '(about 5 GB each), then reload this page.</p></div>')


def render(question='', country=COUNTRIES[0], model=None, mode='fixed', date='', result=EMPTY):
    installed = installed_models()
    missing = [] if installed is None else [m for m in MODELS if m not in installed]
    if model is None:
        model = DEFAULT_MODEL if DEFAULT_MODEL not in missing else next((m for m in MODELS if m not in missing), DEFAULT_MODEL)
    examples = ''.join(f'<button type="button" data-country="{html.escape(c)}" data-question="{html.escape(q)}">'
                       f'{html.escape(label)}</button>' for label, c, q in EXAMPLES)
    values = {'question': html.escape(question), 'date': html.escape(date), 'result': result, 'examples': examples,
              'status': status_html(installed),
              'countries': choices('country', [(c, c) for c in COUNTRIES], country),
              'models': choices('model', list(MODELS.items()) + [(ALL, 'Compare all three')], model,
                                missing + ([ALL] if installed is not None and len(installed) < 2 else [])),
              'modes': choices('mode', list(MODES.items()), mode)}
    return re.sub(r'\{(status|examples|countries|models|modes|date|question|result)\}', lambda m: values[m.group(1)], PAGE)


def memo_html(text, supplied):
    """Escape the answer, keep its headings, bold text and paragraphs, and turn citations into links to the cards."""
    def cite(match):
        cid = match.group(1)
        if cid in supplied:
            return f'<a class="cite" href="#card-{cid}">{cid}</a>'
        return f'<span class="cite bad" title="This card was not given to the model">{cid}</span>'
    names = '|'.join(map(re.escape, sorted(supplied, key=len, reverse=True)))
    blocks = []
    for block in re.split(r'\n\s*\n', html.escape(text)):
        block = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', block.strip())
        block = re.sub(r'\[([A-Z]{2}-[A-Z0-9-]+)\]', cite, block)
        if names:
            block = re.sub(r'(?<![\w>-])(' + names + r')(?![\w<-])',
                           lambda m: f'<a class="cite" href="#card-{m.group(1)}">{m.group(1)}</a>', block)
        heading = re.match(r'^(?:#+\s*)?(?:<strong>)?(Conclusion|Reasoning|Missing [Ii]nformation|Sources)(?:</strong>)?:?\s*(.*)$', block, re.S)
        if heading:
            blocks.append(f'<h3>{heading.group(1)}</h3>')
            block = heading.group(2)
        if block:
            blocks.append('<p>' + block.replace('\n', '<br>') + '</p>')
    return ''.join(blocks)


def verdict_row(model, out):
    if not isinstance(out, dict):
        return f'<tr><td class="model">{html.escape(MODELS[model])}</td><td colspan="5">{html.escape(out)}</td></tr>'
    short = out.get('summary') or {'covered': None, 'classification': 'See the full answer', 'registration': 'See the full answer'}
    covered = short['covered']
    badge = f'<span class="badge {covered.lower()}">{covered}</span>' if covered else '—'
    flag = f'<span class="flag">{html.escape(", ".join(out["unknown"]))}</span>' if out['unknown'] else 'None'
    return (f'<tr><td class="model">{html.escape(MODELS[model])}</td><td>{badge}</td>'
            f'<td>{html.escape(short["classification"])}</td><td>{html.escape(short["registration"])}</td>'
            f'<td>{flag}</td><td class="num">{out["seconds"]:.0f} s</td></tr>')


def result_html(question, country, mode, runs):
    """runs: a list of (model, answer dict or error message)."""
    answered = [(m, out) for m, out in runs if isinstance(out, dict)]
    if len(runs) == 1 and not answered:
        return f'<div class="alert error">{html.escape(runs[0][1])}</div>'
    parts = [f'<div class="panel"><p class="asked">{html.escape(country)}, {html.escape(MODES[mode].lower())}</p>'
             f'<p class="question-text">{html.escape(question)}</p>'
             '<table class="verdict"><thead><tr><th>Model</th><th>Covered?</th><th>Classification</th><th>Registration</th>'
             '<th>Unsupported citations</th><th>Time</th></tr></thead><tbody>'
             + ''.join(verdict_row(m, out) for m, out in runs) + '</tbody></table>'
             '<p class="note">The short answer is each model\'s own summary of its full answer. '
             'Read the full answer and check the cited evidence before relying on it.</p></div>']
    for model, out in answered:
        supplied = {c['chunk_id'] for c in out['evidence']}
        warning = ('<div class="alert warn"><strong>Unsupported citations.</strong> The answer cites '
                   + html.escape(', '.join(out['unknown'])) + ', which the model was not given. '
                   'Treat those statements as unsupported.</div>') if out['unknown'] else ''
        parts.append(f'<details class="fold"><summary>Full answer from {html.escape(MODELS[model])}'
                     f'<span class="meta">{out["seconds"]:.0f} seconds</span></summary>'
                     f'<div class="memo">{memo_html(out["answer"], supplied)}</div>{warning}</details>')
    if not answered:
        return ''.join(parts)
    evidence = answered[0][1]['evidence']
    cited_by = {c['chunk_id']: [MODELS[m] for m, out in answered if c['chunk_id'] in out['cited']] for c in evidence}
    used = sum(1 for who in cited_by.values() if who)
    cards = []
    for card in sorted(evidence, key=lambda c: not cited_by[c['chunk_id']]):
        who = cited_by[card['chunk_id']]
        label = ('Cited by ' + ', '.join(who)) if len(runs) > 1 else 'Cited in the answer'
        mark = f'<span class="used">{html.escape(label)}</span>' if who else ''
        cards.append(f'<div class="card{" cited" if who else ""}" id="card-{html.escape(card["chunk_id"])}">'
                     f'<div class="top"><span class="id">{html.escape(card["chunk_id"])}</span>{mark}</div>'
                     f'<p>{html.escape(card["text"])}</p>'
                     f'<p class="src">{html.escape(card["locator"])}. <a href="{html.escape(card["url"])}" target="_blank" '
                     f'rel="noopener">Open the source</a></p></div>')
    parts.append(f'<details class="fold" id="evidence"><summary>Evidence given to the model{"s" if len(runs) > 1 else ""}'
                 f'<span class="meta">{len(evidence)} cards, {used} cited</span></summary>'
                 f'<div class="cards">{"".join(cards)}</div></details>')
    return ''.join(parts)


def ask_model(question, country, mode, model, date):
    try:
        out = answer(question, country, mode, model, date or None)
    except requests.HTTPError:
        return f'{MODELS[model]} is not installed in Ollama. Install it with: ollama pull {model}'
    except requests.RequestException:
        return NO_OLLAMA
    except ValueError as exc:
        return str(exc)
    try:
        out['summary'] = summarize(out['answer'], model)
    except requests.RequestException:
        out['summary'] = None
    return out


class Handler(BaseHTTPRequestHandler):
    def send_page(self, body, status=200, content_type='text/html'):
        data = body.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', f'{content_type}; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in STATIC:
            name, kind = STATIC[self.path]
            return self.send_page((WEB / name).read_text(encoding='utf-8'), content_type=kind)
        if self.path != '/':
            return self.send_page('Not found', 404)
        self.send_page(render())

    def do_POST(self):
        length = int(self.headers.get('Content-Length', 0))
        form = {k: v[0] for k, v in parse_qs(self.rfile.read(length).decode('utf-8')).items()}
        question, country = form.get('question', '').strip(), form.get('country', COUNTRIES[0])
        model, mode, date = form.get('model', DEFAULT_MODEL), form.get('mode', 'fixed'), form.get('date', '').strip()
        if country not in COUNTRIES or mode not in MODES or (model not in MODELS and model != ALL):
            return self.send_page(render(question, result='<div class="alert error">Choose a country, a model and the evidence.</div>'))
        if not question:
            return self.send_page(render(question, country, model, mode, date,
                                         '<div class="alert error">Describe the organisation and your question first.</div>'))
        runs = []
        installed = installed_models() if model == ALL else None
        for name in ((installed or list(MODELS)) if model == ALL else [model]):
            out = ask_model(question, country, mode, name, date)
            runs.append((name, out))
            if out == NO_OLLAMA:
                break
        self.send_page(render(question, country, model, mode, date, result_html(question, country, mode, runs)))

    def log_message(self, *args):
        pass


def main():
    server = ThreadingHTTPServer(ADDRESS, Handler)
    url = f'http://{ADDRESS[0]}:{ADDRESS[1]}'
    print(f'Open {url} in your browser. Press Ctrl+C to stop.')
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
