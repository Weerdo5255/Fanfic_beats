"""Builds tests/golden/strings/fates.json from the string tables of DESIGN.md (sections 10.1 and 10.2) and maps each
row to the fix3 literals (fix3-literals.json, made by extract.mjs) it gives a fate to.

Usage: python3 fates.py <DESIGN.md> <fix3-literals.json> > fates.json

Each table row becomes {table, where, old, new, fate, literals}:
  old       the code spans of the Old column, with `\\|` read as `|`
  fate      'removed' when the New column starts with "removed", 'unchanged' when it starts with "unchanged",
            'new' when the Old column is empty, else 'changed'
  literals  [{pool, text}]: the entries of fix3-literals.json that the row's old strings name, looked up in the
            table's own pool first (10.1: page, 10.2: server) and in the other pool when the own pool has none. An old
            string names the literals equal to it once placeholders are written <…> (${…} in the design, and <word>,
            <a|b> and <…> forms); when none is equal and the old string has at least MIN_PART characters (a leading or
            trailing '…' removed), every literal that contains it, its <…> matching any text (the Old column quotes
            parts of longer texts such as HELP, or one operand of a concatenation).
            SUPPLEMENT adds literals a row names only in short, as extract.mjs splits its markup at tags; each gives
            its reason.
            A row with fewer literals than old strings quotes texts the listing does not reach (a function's return
            value, a call argument other than the listed ones, an error code, the README).
The rows of EXTRA come from other sections of the design that remove strings without a row in section 10 (WP1a's
request: errMsg's claude.ai-only texts, design 2.3); they are marked with their section.
"""
import hashlib
import json
import re
import sys

PH = '<…>'
MIN_PART = 20                                     # shortest old string matched inside a longer literal
SUPPLEMENT = {
    # Engines dialog, server-off branch: the row lists the branch's texts in short; extract.mjs lists its markup text
    # nodes one by one (renderEngBody's `!SRV.on` branch, fix3 index.html 2999-3002).
    'Engines dialog, server-off branch': [
        'These run through a small local server that keeps your API key in a', 'file, out of the browser.',
        'In the project folder run', 'npm install', 'npm start', 'http://localhost:8787', 'Open',
        'Set your Claude API key or Ollama model here, or in', '(start from',
        'For the Claude API you can skip the key: run', 'ant auth login',
        'once, then start the server. For Ollama, install it from ollama.com and pull a model first, for example',
        'ollama pull llama3.1'],
}
EXTRA = [
    {'table': '2.3', 'where': 'errMsg codes not_granted, not_available, sampling_disabled, session_expired',
     'old': ['Claude was not allowed for this page. Reload and allow it, or choose another engine.',
             'Claude is not available in this view.', 'Claude is not available on this account.',
             'Sign in to Claude again, then retry.'],
     'new': 'removed: err_msg has no claude.ai-only codes (design 2.3, D14)', 'fate': 'removed'},
]


def cells(line: str) -> list[str]:
    return [c.strip() for c in re.split(r'(?<!\\)\|', line.strip())[1:-1]]


def spans(cell: str) -> list[str]:
    return [s.replace('\\|', '|') for s in re.findall(r'`([^`]+)`', cell)]


def pattern(s: str) -> str:
    """An old string with its placeholders written <…>: ${…}, the <…>, <word>, <a b>, <a|b> forms, and a plural (s)."""
    s = re.sub(r'\$\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', PH, s)
    return re.sub(r'<(?:…|[A-Za-z][^<>]*)>|(?<=[a-z])\(s\)', PH, s)


def fate_of(old: list[str], new: str) -> str:
    n = new.lower()
    if n.startswith('removed'):
        return 'removed'
    if n.startswith('unchanged'):
        return 'unchanged'
    return 'new' if not old else 'changed'


def rows_of(design: str) -> list[dict]:
    text = design.split('\n')
    start = next(i for i, l in enumerate(text) if l.startswith('### 10.1'))
    end = next(i for i, l in enumerate(text) if l.startswith('### 10.3'))
    rows, table = [], None
    for line in text[start:end]:
        if line.startswith('### 10.'):
            table = line.split()[1]
        if not line.startswith('|') or line.startswith('|---') or line.startswith('| Where '):
            continue
        where, old, new = cells(line)
        o = spans(old)
        rows.append({'table': table, 'where': where, 'old': o, 'new': new, 'fate': fate_of(o, new)})
    return rows


def finder(o: str, texts: list[str]) -> list[str]:
    """The literals an old string names: equal ones; else, for an old string of at least MIN_PART characters (leading
    and trailing '…' removed), the literals that contain it, each <…> in it matching any text."""
    p = pattern(o)
    hit = [t for t in texts if t in (p, o)]
    core = p.strip('…').strip() if p.startswith('…') or p.endswith('…') else p
    if hit or len(core.replace(PH, '')) < MIN_PART:
        return hit
    rx = re.compile('.*?'.join(re.escape(x) for x in core.split(PH)), re.S)
    return [t for t in texts if rx.search(t)]


def match(rows: list[dict], lits: dict) -> None:
    for r in rows:
        own, other = ('server', 'page') if r['table'] == '10.2' else ('page', 'server')
        texts = {k: [e['text'] for e in lits[k]] for k in ('page', 'server')}
        found: list[dict] = []
        add = lambda pool, t: found.append({'pool': pool, 'text': t}) if {'pool': pool, 'text': t} not in found else None
        for o in r['old']:
            hit = finder(o, texts[own])
            pool = own if hit else other
            for t in hit or finder(o, texts[other]):
                add(pool, t)
        for t in SUPPLEMENT.get(r['where'], []):
            if t not in texts[own]:
                raise SystemExit(f'supplement for {r["where"]!r} names no literal: {t!r}')
            add(own, t)
        r['literals'] = found


def main() -> None:
    design = open(sys.argv[1], encoding='utf-8').read()
    lits = json.load(open(sys.argv[2], encoding='utf-8'))
    rows = rows_of(design) + EXTRA
    match(rows, lits)
    sect = design[design.index('### 10.1'):design.index('### 10.3')]
    out = {'source': 'DESIGN.md sections 10.1 and 10.2 (rows in order), plus EXTRA rows from other sections',
           'sectionSha256': hashlib.sha256(sect.encode('utf-8')).hexdigest(),
           'placeholder': PH, 'rows': rows}
    json.dump(out, sys.stdout, ensure_ascii=False, indent=1)
    sys.stdout.write('\n')


if __name__ == '__main__':
    main()
