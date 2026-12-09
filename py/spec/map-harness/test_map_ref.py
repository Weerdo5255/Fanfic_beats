"""Checks map_ref.py against the real JavaScript.
  python3 test_map_ref.py            (or: pytest test_map_ref.py)
1. replay: Python with the widths Chrome measured must reproduce Chrome's mapSVG output byte for byte
   (export and live-map modes, heads strip, W/H/hidden/thr/geo) for every scenario in golden-map.json.
2. fake: Python with fake_measure must reproduce node's output with fakeMeasure byte for byte.
3. table: Python with TableMeasure (overpass-metrics.json) vs Chrome: reports how many scenarios are identical.
Regenerate the fixtures with chrome-golden.py, chrome-metrics.py and node replay.mjs.
"""
import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, here)
from map_ref import map_svg, compute_all, ReplayMeasure, TableMeasure, fake_measure, finding  # noqa: E402

G = json.load(open(os.path.join(here, 'golden-map.json'), encoding='utf-8'))
KEYS = ('svg', 'heads', 'W', 'H', 'hidden', 'thr', 'geo')


def run(sc, tw):
    P = sc['project']
    SC = compute_all(P)
    return map_svg(P, SC, tw, not sc['display'], sc['availW'], sc['zoom'], sc['fic'], sc['sel']), finding(P, SC)


def first_diff(a, b):
    i = next((k for k in range(min(len(a), len(b))) if a[k] != b[k]), min(len(a), len(b)))
    return f'at {i}: py={a[max(0, i - 80):i + 80]!r}\n   js={b[max(0, i - 80):i + 80]!r}'


def check(mode):
    bad = 0
    tm = TableMeasure() if mode == 'table' else None
    for sc in G['scenarios']:
        tw = ReplayMeasure(sc['tw']) if mode == 'replay' else fake_measure if mode == 'fake' else tm
        exp = sc['expectedFake'] if mode == 'fake' else sc['expected']
        r, fnd = run(sc, tw)
        ok = all(r[k] == exp[k] for k in KEYS) and fnd == sc['finding']
        if not ok:
            bad += 1
            if mode != 'table':
                k = next(k for k in KEYS if r[k] != exp[k]) if any(r[k] != exp[k] for k in KEYS) else 'finding'
                print(f'  {mode} MISMATCH {sc["name"]} [{k}]', first_diff(str(r.get(k, fnd)), str(exp.get(k, sc['finding']))))
    print(f'{mode}: {len(G["scenarios"]) - bad}/{len(G["scenarios"])} identical')
    return bad


def test_replay():
    assert check('replay') == 0


def test_fake():
    assert check('fake') == 0


if __name__ == '__main__':
    b = check('replay') + check('fake')
    check('table')
    sys.exit(1 if b else 0)
