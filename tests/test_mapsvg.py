"""mapsvg and textmeasure: the beat map against the JavaScript mapSVG (map/golden-map.json), text widths against
Chrome, and the export helpers."""
import hashlib
import math
import re
from importlib import resources

import pytest

from canon_beat_mapper import mapsvg
from canon_beat_mapper.example import make_sample
from canon_beat_mapper.jscompat import js_json, js_num, parse_json, to_js
from canon_beat_mapper.scoring import compute_all
from canon_beat_mapper.textmeasure import DEFAULT_MEASURE, TableMeasure, fit_text

KEYS = ('svg', 'heads', 'W', 'H', 'hidden', 'thr', 'geo')
# The one scenario whose labels mix Cyrillic, CJK and an emoji: Chrome draws them with system fallback fonts, which
# the metrics table only approximates (map.md 3.1, a 0.2 px difference in one label's x).
TABLE_MISSES = {'z1.5-escapes-and-long-titles'}


def fake_measure(s: str, size: float = 13, wt: float = 600) -> float:
    """The map harness's fakeMeasure: a width from each UTF-16 unit's code, summed left to right."""
    w = 0
    for ch in to_js(s):
        w = w + ((ord(ch) % 7) + 4) * size / 10 * wt / 600
    return w


class ReplayMeasure:
    """The widths Chrome measured while drawing a scenario."""

    def __init__(self, log: list) -> None:
        self.widths = {(js_num(size), js_num(wt), s): w for size, wt, s, w in log}

    def __call__(self, s: str, size: float = 13, wt: float = 600) -> float:
        return self.widths[(js_num(size), js_num(wt), s)]


def _run(sc: dict, tw) -> tuple[dict, str]:
    p = sc['project']
    scores = compute_all(p)
    return mapsvg.map_svg(p, scores, tw, not sc['display'], sc['availW'], sc['zoom'], sc['fic'], sc['sel']), \
        mapsvg.finding(p, scores)


def _differences(scenarios: list, measure, expected: str) -> list[str]:
    bad = []
    for sc in scenarios:
        r, finding = _run(sc, measure(sc))
        want = sc[expected]
        bad += [f'{sc["name"]} {k}' for k in KEYS if js_json(r[k]) != js_json(want[k])]
        if finding != sc['finding']:
            bad.append(f'{sc["name"]} finding')
    return bad


def test_map_with_fake_widths_matches_javascript(golden):
    g = golden('map/golden-map.json')
    assert _differences(g['scenarios'], lambda sc: fake_measure, 'expectedFake') == []


def test_map_with_chrome_widths_matches_chrome(golden):
    g = golden('map/golden-map.json')
    assert _differences(g['scenarios'], lambda sc: ReplayMeasure(sc['tw']), 'expected') == []


def test_map_with_table_widths_matches_chrome(golden):
    g = golden('map/golden-map.json')
    bad = {d.split(' ')[0] for d in _differences(g['scenarios'], lambda sc: DEFAULT_MEASURE, 'expected')}
    assert bad <= TABLE_MISSES


def test_chrome_golden_is_what_the_replay_reproduces(golden):
    chrome = {sc['name']: sc for sc in golden('map/golden-chrome.json')['scenarios']}
    for sc in golden('map/golden-map.json')['scenarios']:
        assert chrome[sc['name']]['svg'] == sc['expected']['svg']


# ---------------------------------------------------------------- text widths

def test_metrics_file_is_the_golden_copy(golden):
    data = (resources.files('canon_beat_mapper') / 'data' / 'overpass-metrics.json').read_bytes()
    assert hashlib.sha256(data).hexdigest() == 'd903a540d6e53388c236b6cffdd14fee6bb10f959a1bf7d2e54d024b6f97fa2b'
    assert parse_json(data.decode('utf-8')) == golden('map/overpass-metrics.json')


def test_table_widths_against_chrome(golden):
    log = {(size, wt, s): w for sc in golden('map/golden-map.json')['scenarios'] for size, wt, s, w in sc['tw']}
    latin = re.compile('[\x00-\u024f\u2013\u2014\u2019\u201c\u201d\u2026]*')
    exact = 0
    for (size, wt, s), w in log.items():
        got = DEFAULT_MEASURE(s, size, wt)
        if latin.fullmatch(s):
            assert abs(got - w) < 1e-4, s
            exact += got == w
        else:
            assert abs(got - w) < 1, s
    assert exact >= 286


def test_table_measure_fallbacks():
    tm = TableMeasure()
    assert tm('') == 0
    assert tm('AV', 13, 600) < tm('A', 13, 600) + tm('V', 13, 600)        # kerning
    assert tm('\U0001F339', 12, 600) == 12 * 1.2477                         # astral: one emoji width
    assert tm('\u6771', 15, 800) == 15                                       # East Asian wide: 1 em
    assert tm('\ud83c', 13, 400) == tm('\ufffd', 13, 400) == 8.008010864257812   # Chrome's U+FFFD width
    assert tm('\u2713', 12, 600) == 7.392059326171875                         # any other missing character
    assert tm('A\U0001F339V', 13, 600) == tm('A', 13, 600) + 13 * 1.2477 + tm('V', 13, 600)   # no kerning across
    with pytest.raises(ValueError, match='No text widths for weight 700 at 13 px.'):
        tm('a', 13, 700)


def test_fit_text():
    def tw(s, size=13, wt=600):
        return 10 * len(to_js(s))
    assert fit_text(tw, 'abcdef', 60) == 'abcdef'
    assert fit_text(tw, 'abcdef', 50) == 'abcd\u2026'
    assert fit_text(tw, 'ab cdef', 40) == 'ab\u2026'                     # whitespace before the cut is trimmed
    assert fit_text(tw, 'abc', 20) == ''                                   # one unit would remain
    assert fit_text(tw, None, 0) == ''
    assert fit_text(tw, 'a\U0001F600b', 30) == 'a\ud83d\u2026'            # a cut pair keeps its half, as in JavaScript


# ---------------------------------------------------------------- helpers and the export SVG

def test_pct_thr_and_spread():
    assert mapsvg.pct(.765) == '77%' and mapsvg.pct(None) == '0%' and mapsvg.pct(math.nan) == '0%'
    assert mapsvg.pct(.0049) == '0%' and mapsvg.pct(1) == '100%'
    assert [mapsvg.thr_of(z) for z in (0.5, 0.99, 1, 1.99, 2, 12)] == [3, 3, 2, 2, 1, 1]
    items = [{'x': 12, 'r': 5}, {'x': 10, 'r': 5}]
    mapsvg.spread(items, 0, 100)
    assert [it['x'] for it in items] == [10, 24]
    items = [{'x': 99, 'r': 5}, {'x': 98, 'r': 5}]
    mapsvg.spread(items, 0, 100)
    assert [it['x'] for it in items] == [81, 95]


def test_export_zoom():
    assert [mapsvg.export_zoom(z) for z in (0.1, 0.5, 2, 12, 100)] == [0.5, 0.5, 2, 12, 12]
    assert [mapsvg.export_zoom(z) for z in ('2', None, True, math.nan, [2])] == [1, 1, 1, 1, 1]


def _root_size(svg: str) -> tuple[str, str]:
    m = re.match(r'<svg xmlns="http://www.w3.org/2000/svg" width="([^"]+)" height="([^"]+)"', svg)
    return m.group(1), m.group(2)


def test_export_svg_defaults_and_size():
    p = make_sample()
    first = mapsvg.export_svg(p, fake_measure)
    assert first == mapsvg.export_svg(p, fake_measure, 1, 'fa')
    assert first['svg'] != mapsvg.export_svg(p, fake_measure, 1, 'fb')['svg']
    for z in (0.5, 1, 3, 12):
        m = mapsvg.export_svg(p, fake_measure, z)
        assert _root_size(m['svg']) == (js_num(m['W']), js_num(m['H']))
    assert mapsvg.export_svg(p, fake_measure, 100) == mapsvg.export_svg(p, fake_measure, 12)
    assert mapsvg.export_svg(p, fake_measure, 'x') == first
    assert mapsvg.export_svg(p)['W'] == mapsvg.EXPORT_W                    # table widths by default


def test_export_svg_writes_lone_surrogates_as_replacement_characters():
    p = make_sample()
    p['stories']['fc']['title'] = 'Roasters \ud83c'
    svg = mapsvg.export_svg(p, fake_measure)['svg']
    assert 'Roasters \ufffd' in svg and not re.search('[\ud800-\udfff]', svg)


def test_finding_without_original_or_analysis():
    assert mapsvg.finding({'originalId': None, 'ficIds': [], 'stories': {}}, {}) == 'Add the original story to start.'
    p = make_sample()
    p['stories']['o1']['an'] = None
    assert mapsvg.finding(p, {}).startswith('Analyse \u201cRomeo and Juliet\u201d to map its beats')
