"""quick: the offline analysis (extract and align) against the JavaScript outputs in quickscore/golden_seed1.json."""
import math
import re

from canon_beat_mapper import quick
from canon_beat_mapper.jscompat import js_json

# D24: where JavaScript cuts a surrogate pair and keeps its high half before the '…', jscompat.trunc drops that half.
_CUT_PAIR = re.compile(r'\\ud[89ab][0-9a-f]{2}(?=\u2026)')


def _mismatches(got: list, want: list, label: str) -> list[str]:
    bad = []
    for i, (g, w) in enumerate(zip(got, want, strict=True)):
        a, b = js_json(g), js_json(w)
        if a != b and a != _CUT_PAIR.sub('', b):
            k = next((k for k, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
            bad.append(f'{label} {i} at {k}: py={a[k - 60:k + 60]!r} js={b[k - 60:k + 60]!r}')
    return bad


def _floats(v):
    if isinstance(v, float):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from _floats(x)
    elif isinstance(v, list):
        for x in v:
            yield from _floats(x)


def test_extract_matches_javascript(golden):
    g = golden('quickscore/golden_seed1.json')
    got = [quick.quick_extract(t) for t in g['texts']]
    assert _mismatches(got, g['extracts'], 'extract') == []


def test_extract_differs_only_where_d24_allows(golden):
    g = golden('quickscore/golden_seed1.json')
    exact = sum(js_json(quick.quick_extract(t)) == js_json(e) for t, e in zip(g['texts'], g['extracts'], strict=True))
    assert exact >= len(g['texts']) - 1


def test_align_matches_javascript(golden):
    g = golden('quickscore/golden_seed1.json')
    got = [quick.quick_align(c['oa'], c['fa']) for c in g['alignCases']]
    assert _mismatches(got, g['aligns'], 'align') == []
    # JavaScript's NaN motiveSim (a motive word that is a member of Object.prototype) is null here, never NaN (D24)
    assert not any(math.isnan(x) for r in got for x in _floats(r))
    assert any('motiveSim' in c and c['motiveSim'] is None for r in g['aligns'] for c in r['chars'])


def test_extract_of_nothing():
    empty = {'summary': '', 'logline': '', 'themes': [], 'chars': [], 'events': []}
    assert quick.quick_extract('') == empty
    assert quick.quick_extract(None) == empty          # `text || ''`


def test_stem():
    assert quick.stem('Running') == 'runn'               # one suffix off a word longer than five letters
    assert quick.stem('loves') == 'love' and quick.stem('loved') == 'loved'   # five letters: only a final s
    assert quick.stem('Juliet\u2019s') == quick.stem("Juliet's") == 'juliet'
    assert quick.SYN[quick.stem('slew')] == 'kill'
