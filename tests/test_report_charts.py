"""Comparison report graphs (REPORT.md 2.3-2.15, test list 8.1 test_charts (a)-(k) and the folding rules)."""
from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from typing import Any

import pytest

from canon_beat_mapper.jscompat import lone_to_fffd
from canon_beat_mapper.report import svg as S
from canon_beat_mapper.report.charts import CHARTS
from canon_beat_mapper.report.data import build_report_data
from canon_beat_mapper.textmeasure import DEFAULT_MEASURE
from tests.test_report_projects import (EMOJI_TITLES, example_project, make_big_project, make_project,
                                        project_big_positions, project_emoji_titles, project_long_titles,
                                        project_long_tokens, project_mixed, project_no_fics, project_none_compared,
                                        project_one_compared, project_one_fic, project_same_titles, project_special,
                                        project_thirty, project_three_juliets, project_two_compared,
                                        project_zero_events, rel_project)

NS = '{http://www.w3.org/2000/svg}'
FONTS = {(12, 400), (12, 600), (13, 400), (13, 600), (15, 600), (15, 800)}
NUMERIC_ATTRS = {'x', 'y', 'width', 'height', 'rx', 'r', 'cx', 'cy', 'x1', 'y1', 'x2', 'y2', 'stroke-width',
                 'font-size', 'font-weight', 'fill-opacity'}
NUM = re.compile(r'-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?')
TOL = 0.5

CASES = {
    'example': example_project, 'one-fic': project_one_fic, 'one-compared': project_one_compared,
    'two-compared': project_two_compared, 'mixed': project_mixed, 'long-titles': project_long_titles,
    'zero-events': project_zero_events, 'special': project_special, 'none-compared': project_none_compared,
    'no-fics': project_no_fics, 'same-titles': project_same_titles, 'three-juliets': project_three_juliets,
    'emoji-titles': project_emoji_titles, 'long-tokens': project_long_tokens, 'big-positions': project_big_positions,
}
_cache: dict[str, tuple] = {}


def parts_of(name: str) -> tuple[dict, dict[int, list]]:
    if name not in _cache:
        p = {**CASES, 'thirty': project_thirty, 'big': make_big_project,
             'beats72': lambda: make_project(72, 5, seed=11)}[name]()
        d = build_report_data(p)
        _cache[name] = (d, {nn: fn(d, DEFAULT_MEASURE) for nn, _, fn, _ in CHARTS})
    return _cache[name]


def all_parts(name):
    return [c for cs in parts_of(name)[1].values() for c in cs]


def classes(el) -> list[str]:
    return (el.get('class') or '').split()


def check_paint(el, where):
    """(d): a painted fill or stroke comes from a k-* class and equals that class's light value."""
    for attr in ('fill', 'stroke'):
        v = el.get(attr)
        if v is None or v == 'none' or v.startswith('url(#'):
            continue
        if attr == 'fill' and v == '#000' and el.get('fill-opacity') == '0':
            continue
        owners = [c for c in classes(el) if c in S.LIGHT and attr in S.LIGHT[c]]
        assert owners, f'{where}: <{el.tag[len(NS):]}> {attr}={v} without a k-* class'
        assert S.LIGHT[owners[0]][attr] == v, f'{where}: {owners[0]} {attr} {v} != {S.LIGHT[owners[0]][attr]}'


def check_numbers(el, where):
    """(c): every number in a numeric attribute, a path, a transform or the viewBox parses and is finite."""
    for k, v in el.attrib.items():
        if k in NUMERIC_ATTRS:
            assert math.isfinite(float(v)), f'{where}: {k}={v}'
        elif k in ('d', 'transform', 'viewBox', 'patternTransform'):
            for m in NUM.findall(v):
                assert math.isfinite(float(m)), f'{where}: {k}={v}'
            assert 'nan' not in v.lower() and 'inf' not in v.lower(), f'{where}: {k}={v}'


def text_boxes(root, W, where, check_bounds=True):
    """(f): font pairs and horizontal bounds; returns the unrotated text boxes for (f2)."""
    boxes = []

    def walk(el, dx, dy):
        tr = el.get('transform') or ''
        m = re.fullmatch(r'translate\(([-\d.]+),([-\d.]+)\)', tr)
        if m:
            dx, dy = dx + float(m.group(1)), dy + float(m.group(2))
        if el.tag == NS + 'text':
            size, wt = int(float(el.get('font-size'))), int(float(el.get('font-weight')))
            assert (size, wt) in FONTS, f'{where}: font {size}/{wt}'
            if 'rotate' in tr:
                return
            s = el.text or ''
            w = S.width(DEFAULT_MEASURE, s, size, wt)
            x, y = float(el.get('x')) + dx, float(el.get('y')) + dy
            anchor = el.get('text-anchor') or 'start'
            x0 = x - w if anchor == 'end' else x - w / 2 if anchor == 'middle' else x
            if check_bounds:
                assert x0 >= -TOL and x0 + w <= W + TOL, f'{where}: text {s!r} spans {x0:.1f}..{x0 + w:.1f} of {W}'
            boxes.append((x0, x0 + w, y - 0.75 * size, y + 0.25 * size, s))
            return
        for ch in el:
            walk(ch, dx, dy)

    walk(root, 0, 0)
    return boxes


def check_overlaps(boxes, where):
    """(f2): no two unrotated texts overlap by more than 0.5px in both directions."""
    boxes = sorted(boxes)
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            if b[0] >= a[1] - TOL:
                break
            if min(a[1], b[1]) - max(a[0], b[0]) > TOL and min(a[3], b[3]) - max(a[2], b[2]) > TOL:
                pytest.fail(f'{where}: texts overlap: {a[4]!r} / {b[4]!r}')


def check_part(c, where):
    for standalone in (True, False):
        text = lone_to_fffd(S.wrap(c, standalone))    # as the HTML and the ZIP write it
        root = ET.fromstring(text)                                                   # (a)
        W = float(root.get('width'))
        assert W <= 880 and W == c.w                                                # (b)
        assert c.h <= 960                                                           # (k)
        for el in root.iter():
            check_numbers(el, where)                                                # (c)
            check_paint(el, where)                                                  # (d)
            if el.tag == NS + 'g' and 'k-m' in classes(el):
                assert len(el) and el[0].tag == NS + 'title' and el[0].text, f'{where}: k-m without title'  # (e)
        if not standalone:
            check_overlaps(text_boxes(root, W, where), where)                      # (f), (f2)
        else:
            text_boxes(root, W, where)


@pytest.mark.parametrize('name', list(CASES))
def test_every_part(name):
    _, parts = parts_of(name)
    ids = []
    for nn, cs in parts.items():
        for c in cs:
            check_part(c, f'{name} {c.cid}')
            ids += re.findall(r' id="([^"]+)"', S.wrap(c, False))
    assert len(ids) == len(set(ids))                                                # (g)


def test_big_and_thirty_parts():
    for name in ('big', 'thirty'):
        ids = []
        for c in all_parts(name):
            check_part(c, f'{name} {c.cid}')
            ids += re.findall(r' id="([^"]+)"', S.wrap(c, False))
        assert len(ids) == len(set(ids))


def test_deterministic():                                                           # (h)
    d = build_report_data(example_project())
    for nn, _, fn, _ in CHARTS:
        a = [S.wrap(c, True) for c in fn(d, DEFAULT_MEASURE)]
        b = [S.wrap(c, True) for c in fn(build_report_data(example_project()), DEFAULT_MEASURE)]
        assert a == b


def test_empty_states():                                                            # (i)
    for name in ('no-fics', 'none-compared'):
        parts = parts_of(name)[1]
        assert all(parts[nn] == [] for nn in range(2, 10)), name
    assert parts_of('no-fics')[1][1] == []
    assert len(parts_of('none-compared')[1][1]) == 1               # graph 1 lists the fanfics and their states
    z = parts_of('zero-events')[1]
    assert all(z[nn] == [] for nn in (2, 3, 4, 5, 8, 9))
    one = parts_of('one-compared')[1]
    assert one[8] == [] and one[9] == []
    assert parts_of('two-compared')[1][8] == []                     # two: the stat block instead
    same = build_report_data(rel_project(['major', 'minor'], [['same', 'altered'], ['same', 'altered'],
                                                             ['same', 'altered']]))
    assert CHARTS[8][2](same, DEFAULT_MEASURE) == []
    blank = build_report_data(rel_project(['major'], [['same'], ['same'], ['same']]))
    assert CHARTS[5][2](blank, DEFAULT_MEASURE) == []              # no characters (E3)
    assert CHARTS[6][2](blank, DEFAULT_MEASURE) == []              # no themes (E4)


@pytest.mark.parametrize('r,label,b', [(0.7951, '80%', 5), (0.7949, '79%', 4), (0.3996, '40%', 3), (0.795, '80%', 5),
                                       (0.7999999999999999, '80%', 5), (0.8, '80%', 5), (0, '0%', 1), (1, '100%', 5),
                                       (0.1949, '19%', 1), (0.195, '20%', 2)])
def test_bin_of(r, label, b):                                                       # (j)
    from canon_beat_mapper.mapsvg import pct
    assert pct(r) == label and S.bin_of(r) == b


def test_thirty_fanfics_folding():                                                  # (k)
    parts = parts_of('thirty')[1]
    assert len(parts[1]) == 2 and len(parts[2]) == 2               # 24 rows per part
    assert len(parts[5]) == 1                                      # 30 rows fit one part of 36
    assert len(parts[4]) == 4 and max(c.h for c in parts[4]) == 944
    assert all(c.h <= 960 for cs in parts.values() for c in cs)


def test_big_project_folding():
    d, parts = parts_of('big')
    assert len(parts[3]) == 6
    assert len(parts[5]) == 4
    for c in parts[5]:
        widths = [float(w) for w in re.findall(r'<rect class="k-q\d" x="[^"]+" y="[^"]+" width="([^"]+)" '
                                               r'height="20"', c.body)]
        assert widths and min(widths) + 2 >= 12
    assert len(parts[4]) == 3
    assert len(parts[6]) == 4
    assert len(parts[8]) == 1
    cells = {float(w) for w in re.findall(r'<rect class="k-q\d" x="[^"]+" y="[^"]+" width="([^"]+)"', parts[8][0].body)}
    assert cells - {12.0} == {27.0}                                 # cs 29 (12: the legend swatches)


def test_example_specifics():
    d, parts = parts_of('example')
    assert len(re.findall(r'<title>Beat \d+, [^<]*: disagreement \d+%</title>', parts[9][0].body)) == 13
    assert parts[3][0].w == 480 and parts[8][0].w == 480
    assert [c.cid for cs in parts.values() for c in cs] == [f'c0{k}' for k in range(1, 10)]
    assert parts[4][0].h == 352


def test_titles_and_parts():
    parts = parts_of('big')[1]
    assert [c.title for c in parts[3]][:2] == ['Canon beat by beat (beats 1–36 of 200)',
                                               'Canon beat by beat (beats 37–72 of 200)']
    assert [c.cid for c in parts[3]] == [f'c03-{k}' for k in range(1, 7)]
    assert all(c.parts == 6 for c in parts[3])


def test_hit_areas_never_reach_a_neighbour():
    """Grid cells use their own cell as the hit area, so no hit area covers another cell's mark."""
    parts = parts_of('big')[1]
    body = parts[5][0].body
    hits = [tuple(map(float, m)) for m in re.findall(
        r'<rect x="([^"]+)" y="([^"]+)" width="([^"]+)" height="([^"]+)" fill="#000" fill-opacity="0"/>', body)]
    assert hits
    rows = {}
    for x, y, w, h in hits:
        rows.setdefault(y, []).append((x, x + w))
    for spans in rows.values():
        spans.sort()
        assert all(b[0] >= a[1] - 1e-6 for a, b in zip(spans, spans[1:]))


def test_light_presentation_matches_css_variables():
    for cls, props in S.LIGHT.items():
        for prop, v in props.items():
            assert re.fullmatch(r'#[0-9a-f]{6}', v), (cls, prop, v)
    assert set(S.LIGHT) == set(S.DARK)



# ---------------------------------------------------------------- fixes of the review (one test per defect)

def test_fates_tooltip_agrees_in_number():
    p = example_project()
    p['stories']['o1']['an']['events'] = p['stories']['o1']['an']['events'][3:4]
    tips = re.findall(r'<title>([^<]*canon beat[^<]*)</title>', CHARTS[1][2](build_report_data(p),
                                                                             DEFAULT_MEASURE)[0].body)
    assert 'Wake Before Dawn: 1 of 1 canon beat kept the same (100%)' in tips
    assert not any('of 1 canon beats' in t for t in tips)
    assert 'Wake Before Dawn: 11 of 24 canon beats kept the same (46%)' in parts_of('example')[1][2][0].body


def test_score_figures_sit_by_their_own_track():
    """Graph 1: each figure is nearer the end of its own track than the start of the next panel's track."""
    body = parts_of('example')[1][1][0].body
    tracks = [(float(x), float(y)) for x, y in re.findall(r'<rect class="k-trk" x="([^"]+)" y="([^"]+)" width="60"',
                                                          body)]
    figs = re.findall(r'<text class="k-ink[^"]*" x="([^"]+)" y="([^"]+)" font-size="(\d+)" font-weight="600"'
                      r'( text-anchor="end")?[^>]*>(\d+%)</text>', body)
    assert len(figs) == len(tracks) == 18
    starts = sorted({x for x, _ in tracks})
    for (tx, _), (x, _, size, end, label) in zip(tracks, figs):
        w = S.width(DEFAULT_MEASURE, label, int(size), 600)
        x0 = float(x) - (w if end else 0)
        nxt = next((u for u in starts if u > tx), 864)
        assert x0 - (tx + 60) < nxt - (x0 + w), (label, tx)


def _shape_centre(el) -> tuple[float, float]:
    tag = el.tag[len(NS):]
    if tag == 'circle':
        return float(el.get('cx')), float(el.get('cy'))
    if tag == 'rect':
        return float(el.get('x')) + float(el.get('width')) / 2, float(el.get('y')) + float(el.get('height')) / 2
    d = el.get('d')
    m = re.fullmatch(r'M([-\d.]+),([-\d.]+)h5v5h-5zm0,5l5-5', d)
    if m:                                                           # the small dropped mark
        return float(m.group(1)) + 2.5, float(m.group(2)) + 2.5
    pts = [tuple(map(float, xy)) for xy in re.findall(r'([-\d.]+),([-\d.]+)', d)]
    if len(pts) == 3:                                               # the downward triangle
        k = (pts[1][0] - pts[0][0]) / 10
        return pts[2][0], pts[0][1] + 4 * k
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]               # the diamond
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


def _hit_contains(el, x: float, y: float) -> bool:
    """True when the hit area element holds (x, y) strictly inside (0.01px margin)."""
    tag = el.tag[len(NS):]
    if tag == 'circle':
        return math.hypot(x - float(el.get('cx')), y - float(el.get('cy'))) < float(el.get('r')) - 0.01
    if tag == 'rect':
        x0, y0 = float(el.get('x')), float(el.get('y'))
        return x0 + 0.01 < x < x0 + float(el.get('width')) - 0.01 and y0 + 0.01 < y < y0 + float(el.get('height')) - 0.01
    nums = [float(v) for v in NUM.findall(el.get('d'))]
    poly = [(nums[0], nums[1])]
    for i in range(2, len(nums) - 1, 2):
        poly.append((poly[-1][0] + nums[i], poly[-1][1] + nums[i + 1]))
    sign = 0
    for i, a in enumerate(poly):
        b = poly[(i + 1) % len(poly)]
        cr = (b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0])
        ln = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
        if abs(cr / ln) < 0.01:
            return False
        s_ = 1 if cr > 0 else -1
        if sign and s_ != sign:
            return False
        sign = s_
    return True


def timing_marks(c) -> list[tuple[str, Any, tuple[float, float]]]:
    """(tooltip, hit area element or None, mark centre) of every k-m group of a graph 4 part, in drawing order."""
    root = ET.fromstring(S.wrap(c, False))
    out = []
    for g in root.iter(NS + 'g'):
        if 'k-m' not in classes(g):
            continue
        kids = list(g)[1:]
        hit = kids[0] if kids and kids[0].get('fill-opacity') == '0' else None
        shape = kids[1] if hit is not None else kids[0]
        out.append((g[0].text, hit, _shape_centre(shape)))
    return out


@pytest.mark.parametrize('name', ['example', 'long-titles', 'beats72', 'big'])
def test_timing_hit_areas_never_cover_another_mark(name):
    """Graph 4: no hit area holds the centre of another mark, so pointing at a mark never shows a neighbour's
    tooltip (the areas are nearest-mark cells, 2.8)."""
    for c in parts_of(name)[1][4]:
        marks = timing_marks(c)
        assert len(marks) > 20
        for j, (tip_j, hit, _) in enumerate(marks):
            if hit is None:
                continue
            for i, (tip_i, _, (x, y)) in enumerate(marks):
                if i != j and (x, y) != marks[j][2]:
                    assert not _hit_contains(hit, x, y), f'{name} {c.cid}: the area of {tip_j!r} holds {tip_i!r}'


def _sat(a, b) -> bool:
    for poly in (a, b):
        for i, p_ in enumerate(poly):
            q = poly[(i + 1) % len(poly)]
            ax, ay = q[1] - p_[1], p_[0] - q[0]
            pa = [u * ax + v * ay for u, v in a]
            pb = [u * ax + v * ay for u, v in b]
            ln = math.hypot(ax, ay) or 1
            if (min(max(pa), max(pb)) - max(min(pa), min(pb))) / ln <= 0.5:
                return False
    return True


def _mark_box(el):
    """The painted box of a graph 4 dot, triangle or diamond, its 2px ring included."""
    tag = el.tag[len(NS):]
    if tag == 'circle':
        cx, cy, r = float(el.get('cx')), float(el.get('cy')), float(el.get('r')) + 1
        return [(cx - r, cy - r), (cx + r, cy - r), (cx + r, cy + r), (cx - r, cy + r)]
    pts = [tuple(map(float, xy)) for xy in re.findall(r'([-\d.]+),([-\d.]+)', el.get('d'))]
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    return [(min(xs) - 1, min(ys) - 1), (max(xs) + 1, min(ys) - 1), (max(xs) + 1, max(ys) + 1),
            (min(xs) - 1, max(ys) + 1)]


@pytest.mark.parametrize('name', ['beats72', 'long-titles', 'example'])
def test_same_timing_label_is_never_covered(name):
    c = parts_of(name)[1][4][0]
    root = ET.fromstring(S.wrap(c, False))
    label = next(t for t in root.iter(NS + 'text') if t.text == 'same timing')
    lx, ly = float(label.get('x')), float(label.get('y'))
    assert f'rotate(-45 {label.get("x")} {label.get("y")})' == label.get('transform')
    w = S.width(DEFAULT_MEASURE, 'same timing', 12, 400)
    k = math.sqrt(0.5)
    quad = [(lx + k * x + k * y, ly - k * x + k * y) for x, y in ((0, -9), (w, -9), (w, 3), (0, 3))]
    marks = []
    for g in root.iter(NS + 'g'):
        if 'k-m' in classes(g):
            shape = [el for el in g if el.get('fill-opacity') != '0'][1]
            if (shape.tag == NS + 'circle' or 'k-ring' in classes(shape)) and _shape_centre(shape)[0] < 296:
                marks.append(_mark_box(shape))
    assert marks
    hits = [m for m in marks if _sat(quad, m)]
    assert not hits, f'{name}: {len(hits)} marks cover the label'


def test_dropped_strip_marks_look_the_same_at_every_x():
    """Graph 4's 6x6 dropped marks: an outline and one hatch line corner to corner, never the user-space pattern
    (which shows a different piece, often none, in each)."""
    for name in ('example', 'one-fic', 'big'):
        for c in parts_of(name)[1][4]:
            strip = [m for m in timing_marks(c) if m[0].endswith(': dropped')]
            assert strip, name
            root = ET.fromstring(S.wrap(c, False))
            shapes = [el for g in root.iter(NS + 'g') if 'k-m' in classes(g) and g[0].text.endswith(': dropped')
                      for el in list(g)[1:] if el.get('fill-opacity') != '0']
            assert len(shapes) == len(strip)
            for el in shapes:
                assert 'url(' not in (el.get('fill') or ''), name
                assert re.fullmatch(r'M[-\d.]+,[-\d.]+h5v5h-5zm0,5l5-5', el.get('d') or ''), el.attrib


def test_timing_legend_explains_the_numbers():
    texts = [t.text for t in ET.fromstring(S.wrap(parts_of('example')[1][4][0], False)).iter(NS + 'text')]
    assert 'Numbers are canon beats' in texts and texts.count('Numbers are canon beats') == 1
    assert sum(1 for c in parts_of('example')[1][4][0].body.split('k-dl')[1:]) == 4
    quiet = build_report_data(rel_project(['minor'] * 3, [['same', 'same', 'same'], ['same', 'altered', 'same']]))
    c = CHARTS[3][2](quiet, DEFAULT_MEASURE)[0]
    assert 'k-dl' not in c.body and 'Numbers are canon beats' not in c.body


@pytest.mark.parametrize('name', ['example', 'long-titles', 'one-fic', 'zero-events', 'same-titles'])
def test_standalone_header_shows_the_whole_subtitle(name):
    """The standalone header wraps the subtitle instead of cutting it (graphs 3 and 9 key their bold and gray rows
    there), and the root is as tall as the header and the body."""
    for c in all_parts(name):
        root = ET.fromstring(S.wrap(c, True))
        lines = [t for t in root if t.tag == NS + 'text' and t.get('class') == 'k-mut']
        assert [float(t.get('y')) for t in lines] == [44 + 16 * i for i in range(len(lines))]
        assert ' '.join(t.text for t in lines) == root.find(NS + 'desc').text == S.clean(c.subtitle)
        assert all('\u2026' not in t.text for t in lines)
        assert float(root.get('height')) == c.h + 56 + 16 * (len(lines) - 1)
        g = root.find(NS + 'g')
        assert g.get('transform') == f'translate(0,{S.n(56 + 16 * (len(lines) - 1))})'


def test_fit_never_splits_a_character():
    from canon_beat_mapper.textmeasure import fit_text

    # the emoji titles of the finding: no graph part shows U+FFFD (a cut inside a surrogate pair)
    for c in all_parts('emoji-titles'):
        for standalone in (True, False):
            assert '\ufffd' not in lone_to_fffd(S.wrap(c, standalone)), c.cid

    def lone_ri(s: str) -> bool:
        run = 0
        for ch in s.rstrip('\u2026'):
            run = run + 1 if 0x1F1E6 <= ord(ch) <= 0x1F1FF else 0
        return run % 2 == 1

    for title in EMOJI_TITLES + ['🌹 Roses and Thorns 🌹', 'Café 👩‍👩‍👧‍👦 family', 'Noël e\u0301te\u0301 x', '1️⃣2️⃣3️⃣ keycaps']:
        for w in (40, 60, 80, 108, 150, 184, 272):
            for size, wt in ((12, 600), (13, 600), (12, 400)):
                got = S.fit(DEFAULT_MEASURE, title, w, size, wt)
                assert not any(0xD800 <= ord(ch) <= 0xDFFF for ch in got), (title, w, got)
                assert not lone_ri(got), (title, w, got)
                assert not got.rstrip('\u2026').endswith(('\u200d', '\ufe0f')) or got == title, (title, w, got)
                if got.endswith('\u2026') and got != title:
                    head = got[:-1]
                    assert not head or not S._joins_previous(title[len(head)]) or title[len(head)] == ' ', got
    for title in ('Wake Before Dawn', 'Two Households, Both Alike in Dignity', 'Ромео и Джульетта: долгая ночь'):
        for w in (60, 108, 150, 184):
            assert S.fit(DEFAULT_MEASURE, title, w, 13, 600) == fit_text(DEFAULT_MEASURE, title, w / 1.1, 13, 600)


LABEL_TEXT = re.compile(r'(\d+\. )?(Rom|Ver)')


@pytest.mark.parametrize('name', ['same-titles', 'three-juliets'])
def test_fanfic_labels_stay_distinct_in_every_part(name):
    """Fitting a label keeps the part that tells equal titles apart (' (by …)', ' (2)'), so no two fanfics show the
    same text in one graph part (rotated headers and row labels checked apart, as graph 8 has both)."""
    for c in all_parts(name):
        root = ET.fromstring(S.wrap(c, False))
        rows, heads = [], []
        for t in root.iter(NS + 'text'):
            if t.text and LABEL_TEXT.match(t.text):
                (heads if 'rotate' in (t.get('transform') or '') else rows).append(t.text)
        for got in (rows, heads):
            assert len(got) == len(set(got)), f'{name} {c.cid}: {got}'


def test_fit_labels_keeps_the_suffix():
    F = {'id': 'a', 'title': 'Romeo and Juliet: The Untold Story of Verona',
         'label': 'Romeo and Juliet: The Untold Story of Verona (by bob)'}
    got = S.fit_label(DEFAULT_MEASURE, F, 184, 13, 600)
    assert got.endswith('\u2026 (by bob)') and S.width(DEFAULT_MEASURE, got, 13, 600) <= 184
    G = {'id': 'b', 'title': 'Same title here and more', 'label': 'Same title here and more'}
    H = {'id': 'c', 'title': 'Same title here and less', 'label': 'Same title here and less'}
    out = S.fit_labels(DEFAULT_MEASURE, [G, H], 100, 13, 600, {'b': 4, 'c': 7})
    assert out['b'].startswith('4. ') and out['c'].startswith('7. ') and out['b'] != out['c']


def test_huge_positions_draw():
    d, parts = parts_of('big-positions')
    texts = ' '.join(t.text or '' for c in parts[4] for t in ET.fromstring(S.wrap(c, False)).iter())
    assert 'On average over 999999 points off' in texts
    assert 'Infinity' not in texts and 'e+308' not in texts
