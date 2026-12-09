"""Checks exports_ref.py against the real JavaScript builders.
  python3 test_exports_ref.py        (or: pytest test_exports_ref.py)
golden-exports.json is written by `node golden.mjs` (sandboxed index.html, fakeMeasure text widths)."""
import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, here)
from exports_ref import build_all, slug, file_name, csv_cell, project_file, png_scale, js_key_order, encode_text  # noqa: E402
sys.path.insert(0, os.path.join(here, '..', 'map-harness'))
from map_ref import fake_measure   # noqa: E402

G = json.load(open(os.path.join(here, 'golden-exports.json'), encoding='utf-8'))
KEYS = ('csv', 'md', 'svg', 'W', 'H', 'html', 'json')


def first_diff(a, b):
    if not isinstance(a, str):
        return f'py={a!r} js={b!r}'
    i = next((k for k in range(min(len(a), len(b))) if a[k] != b[k]), min(len(a), len(b)))
    return f'at {i}: py={a[max(0, i - 60):i + 60]!r}\n   js={b[max(0, i - 60):i + 60]!r}'


def test_scenarios():
    bad = []
    for sc in G['scenarios']:
        P = sc['project']
        r = build_all(P, fake_measure, sc['zoom'], sc['fic'], G['dateText'], G['iso'])
        for k in KEYS:
            if r[k] != sc[k]:
                bad.append(f"{sc['name']} {k}: {first_diff(r[k], sc[k])}")
        if slug(P['name']) != sc['base']:
            bad.append(f"{sc['name']} base {slug(P['name'])!r} != {sc['base']!r}")
        for kind, name in sc['files'].items():
            if file_name(P, kind) != name:
                bad.append(f"{sc['name']} file {kind}")
    assert not bad, '\n'.join(bad)


def test_units():
    assert slug(None) == 'story' and slug('') == 'story' and slug('---') == 'story'
    assert slug('  Café -- Ünïcode!! ') == 'caf-n-code' and slug('İstanbul') == 'i-stanbul'
    assert csv_cell(None) == '' and csv_cell(3) == '3' and csv_cell('a\rb') == 'a\rb' and csv_cell('a"b') == '"a""b"'
    # integral floats print like JS numbers; key order of integer-like story ids follows JS
    P = {'id': 'p1', 'name': 'n', 'created': 'c', 'updated': 'u', 'originalId': 'o', 'ficIds': ['10', '2'], 'hidden': [],
         'stories': {'o': {'id': 'o', 'role': 'original', 'title': 't', 'an': {'events': [{'pos': 12.0}, {'pos': 12.5}]}},
                     '10': {'id': '10', 'role': 'fanfic', 'title': 'a'}, '2': {'id': '2', 'role': 'fanfic', 'title': 'b'}}}
    s = project_file(P, 'X')
    assert '"pos": 12\n' in s and '"pos": 12.5' in s
    assert list(json.loads(s)['project']['stories']) == ['2', '10', 'o']
    assert list(js_key_order({'b': 1, '1': 2, '01': 3, '0': 4})) == ['0', '1', 'b', '01']
    assert encode_text('x\ud83cy') == b'x\xef\xbf\xbdy' and encode_text('\U0001F3AD') == '\U0001F3AD'.encode()
    assert png_scale(1280, 566) == 2 and abs(png_scale(13116, 900) - 16000 / 13116) < 1e-12


if __name__ == '__main__':
    test_scenarios()
    n = len(G['scenarios'])
    test_units()
    print(f'ok: {n} scenarios byte-identical (csv, md, svg, W, H, html, json, base name, file names); unit checks pass')
