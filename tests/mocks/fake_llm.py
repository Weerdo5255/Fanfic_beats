"""Deterministic stand-in for an LLM (port of the Node version's test/fake-llm.mjs). It recognises the pipeline's
prompts by marker strings and returns objects in the shapes the pipeline expects, built from the prompt itself."""
from __future__ import annotations

import re
from typing import Any

from canon_beat_mapper.jscompat import JS_WS, from_js, js_num, js_round, js_str, js_trim, js_trim_start, to_js

FUNCS = ['setup', 'rising action', 'climax', 'resolution']
RELS = ['same', 'altered', 'inverted']
# Capitalised words that are not names.
NOT_NAMES = set(('The A An And But Or So If Then When While After Before As At By For From In Into On Of To With '
                 'He She It They We You I His Her Its Their Our Your My This That These Those There Here What Who Why '
                 'How One Two Three All Some No Not Yes Now Later Soon Meanwhile Finally At Once Even Still Yet Every '
                 'Each Mr Mrs Ms Dr Sir Lady Lord Chapter Part Title Story').split(' '))
_LINE_START = '(?:\\A|(?<=[\n\r  ]))'   # JavaScript's ^ with the m flag
_NAME = re.compile(r'\b[A-Z][a-z]+\b', re.A)


def fake_reply(prompt: Any) -> dict:
    """A fake reply object for a prompt."""
    p = to_js('' if prompt is None else js_str(prompt))
    if re.search(f'STORY TEXT:[{JS_WS}]*<<<', p):
        return _extraction(p)
    if 'Consolidate them into one view' in p:
        return _consolidation(p)
    if 'ONLY the beats array' in p:
        return {'beats': _beats_for(p)}
    if 'FANFIC:' in p:
        return _alignment(p)
    return {'ok': True}


def _story_text(p: str) -> str:
    at = p.find('STORY TEXT:')
    start = p.find('<<<', at)
    close = p.rfind('>>>')
    if start < 0:
        return ''
    return js_trim(p[start + 3:close if close > start else None])


def _extraction(p: str) -> dict:
    text = _story_text(p)
    # Map positions into the part's range when the prompt is one part of a long story.
    lo, hi = 0.0, 100.0
    part = re.search('PART ([0-9]+) of ([0-9]+)', p)
    rng = re.search(r'roughly ([0-9]+(?:\.[0-9]+)?)% to ([0-9]+(?:\.[0-9]+)?)%', p)
    if part and rng:
        lo, hi = float(rng[1]), float(rng[2])

    # Characters: capitalised words that occur at least twice.
    counts: dict[str, int] = {}
    for w in _NAME.findall(text):
        if w not in NOT_NAMES:
            counts[w] = counts.get(w, 0) + 1
    names = [w for w, n in counts.items() if n >= 2][:8]
    characters = [{'id': f'c{i + 1}', 'name': name, 'aliases': [],
                   'role': 'protagonist' if i == 0 else 'antagonist' if i == 1 else 'supporting',
                   'traits': ['determined', 'curious'], 'motivations': ['to see it through'], 'arc': 'static'}
                  for i, name in enumerate(names)]
    id_of = {c['name']: c['id'] for c in characters}

    # Events: one per sentence, up to 40.
    sentences = []
    for m in re.finditer(r'[^.!?]+[.!?]*', text):
        if len(sentences) >= 40:
            break
        s = js_trim(m[0])
        if re.search('[A-Za-z]', s):
            sentences.append((s, m.start() + len(m[0]) - len(js_trim_start(m[0]))))
    size = max(1, len(text))
    events = []
    for i, (s, off) in enumerate(sentences):
        n = i + 1
        chars = list(dict.fromkeys(id_of[w] for w in _NAME.findall(s) if w in id_of))
        if not chars and characters:
            chars.append('c1')
        title = re.sub(r'[.!?,;:]+\Z', '', ' '.join(re.split(f'[{JS_WS}]+', s)[:5]))
        events.append({
            'id': f'e{n}', 'pos': js_round((lo + (hi - lo) * off / size) * 10) / 10, 'title': from_js(title),
            'summary': from_js(s[:200]), 'weight': 'major' if n % 4 == 0 else 'detail' if n % 3 == 0 else 'minor',
            'function': FUNCS[i % len(FUNCS)], 'chars': chars,
            'drivers': [{'c': chars[0], 'why': 'mock motive'}] if chars else [], 'outcome': 'mock outcome',
        })
    return {
        'summary': from_js(f'A story of {len(sentences)} sentences. {sentences[0][0]}'[:400]) if sentences
        else 'An empty story.',
        'logline': from_js(sentences[0][0][:160]) if sentences else 'Nothing happens.',
        'themes': ['mock', 'test'],
        'characters': characters,
        'events': events,
    }


def _ids(p: str, pattern: str) -> list[str]:
    return [js_num(float(m)) for m in re.findall(_LINE_START + pattern, p, re.A)]


def _consolidation(p: str) -> dict:
    ids = re.findall(_LINE_START + r'(e\d+) \|', p, re.A)
    return {'summary': 'Mock consolidated summary.', 'logline': 'Mock logline.', 'themes': ['mock'],
            'major': [x for i, x in enumerate(ids) if (i + 1) % 3 == 0], 'characters': []}


def _beats_for(p: str) -> list[dict]:
    canon_count = len(_ids(p, r'O(\d+) \|'))
    out = []
    for i, n in enumerate(_ids(p, r'F(\d+) \|')):
        canon = f'O{n}' if float(n) <= canon_count else None
        out.append({'fic': f'F{n}', 'canon': canon, 'rel': RELS[i % len(RELS)] if canon else 'new', 'sim': 0.7,
                    'note': 'mock'})
    return out


def _alignment(p: str) -> dict:
    oc, fc = _ids(p, r'OC(\d+)\b'), _ids(p, r'FC(\d+)\b')
    pairs = [{'canon': f'OC{n}', 'fic': f'FC{fc[i]}'} for i, n in enumerate(oc[:min(len(oc), len(fc))])]
    beats = _beats_for(p)
    used = {b['canon'] for b in beats if b['canon']}
    omitted = [{'canon': c, 'note': 'mock'} for c in (f'O{n}' for n in _ids(p, r'O(\d+) \|')) if c not in used]
    return {
        'charMap': pairs,
        'beats': beats,
        'omitted': omitted,
        'characters': [{'canon': x['canon'], 'fic': x['fic'], 'status': 'faithful', 'traitSim': 0.8, 'motiveSim': 0.7,
                        'keptTraits': [], 'lostTraits': [], 'newTraits': [], 'note': 'mock'} for x in pairs],
        'themes': {'shared': [], 'dropped': [], 'added': []},
        'divergence': 'mock divergence',
        'verdict': 'mock verdict',
    }
