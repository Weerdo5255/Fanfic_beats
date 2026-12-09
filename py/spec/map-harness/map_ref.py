"""Reference Python port of the beat map renderer (index.html lines 1829-1840 finding, 1881-2043 mapSVG and
helpers, 2089-2096 selTier, 2111-2125 pickDefault/validSel) plus tw/fitText (486-493).

Written while writing map.md to check that spec; test_map_ref.py verifies it byte-for-byte against the real
JavaScript (Chrome output and the node sandbox in load.mjs). Not the production module: the port may restructure
it, but must keep the output. Strings are handled as "JS strings" (UTF-16 code units) where JS indexes or slices
them (fitText, trunc), using to_js/from_js from quickscore_ref.py.
"""
import json
import math
import os
import sys
import unicodedata

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from quickscore_ref import clamp, compute_all, js_round, js_trim_end, to_js, from_js  # noqa: E402

# ------------------------------------------------------------------ JS emulation

def js_num(v):
    """Number -> string exactly like JavaScript's Number.prototype.toString() / template-literal interpolation."""
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, int):
        return str(v)
    if v != v:
        return 'NaN'
    if v in (math.inf, -math.inf):
        return 'Infinity' if v > 0 else '-Infinity'
    if v == 0:
        return '0'                       # also -0
    sign = '-' if v < 0 else ''
    s = repr(abs(v))                     # shortest round-trip digits, same digits JS picks
    mant, _, exp = s.partition('e')
    exp = int(exp) if exp else 0
    ip, _, fp = mant.partition('.')
    if ip.strip('0'):
        n = len(ip.lstrip('0')) + exp
    else:
        n = exp - (len(fp) - len(fp.lstrip('0')))
    digits = (ip + fp).lstrip('0').rstrip('0')
    k = len(digits)
    if k <= n <= 21:
        return sign + digits + '0' * (n - k)
    if 0 < n <= 21:
        return sign + digits[:n] + '.' + digits[n:]
    if -6 < n <= 0:
        return sign + '0.' + '0' * (-n) + digits
    e = n - 1
    return sign + digits[0] + ('.' + digits[1:] if k > 1 else '') + 'e' + ('+' if e >= 0 else '-') + str(abs(e))


def S(v):
    """`${v}` / String(v) for the value kinds the map interpolates."""
    if v is None:
        return 'null'
    if isinstance(v, (int, float)):
        return js_num(v)
    return v


_ESC = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}


def esc(s):
    """helpers line 463: String(s ?? '') with & < > " ' replaced."""
    s = '' if s is None else S(s)
    return ''.join(_ESC.get(c, c) for c in s)


def trunc(s, n):
    """helpers line 470, on Python text: works in UTF-16 code units like JS."""
    j = to_js('' if s is None else s)
    return from_js(js_trim_end(j[:n - 1]) + '…') if len(j) > n else from_js(j)


def pct(v):
    return js_num(js_round((v or 0) * 100)) + '%'


# ------------------------------------------------------------------ text width (replaces canvas measureText)

class TableMeasure:
    """tw(s, size, wt) from overpass-metrics.json (Chrome measureText of Overpass): per-character advance plus pair
    kerning, summed left to right. Exact for Latin text in the test fixtures (286 of 288 strings bit-identical,
    the rest within 5e-5 px). Characters not in the table use fallbacks calibrated on Chrome/Linux."""

    def __init__(self, path=None):
        path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), 'overpass-metrics.json')
        self.c = json.load(open(path, encoding='utf-8'))['combos']

    def __call__(self, s, size, wt):
        t = self.c[f'{js_num(size)}|{js_num(wt)}']
        adv, kern = t['adv'], t['kern']
        u = to_js(s)
        w, prev, i = 0.0, None, 0
        while i < len(u):
            ch = u[i]
            o = ord(ch)
            if 0xD800 <= o <= 0xDBFF and i + 1 < len(u) and 0xDC00 <= ord(u[i + 1]) <= 0xDFFF:
                w += size * 1.2477           # astral (emoji): Chrome/Linux fallback measured 18.716 at 15px
                prev, i = None, i + 2
                continue
            a = adv.get(ch)
            if a is None:
                if 0xD800 <= o <= 0xDFFF:
                    a = adv['�']        # lone surrogate measures like U+FFFD
                elif unicodedata.east_asian_width(ch) in ('W', 'F'):
                    a = float(size)          # CJK fallback: 1 em
                else:
                    a = adv['�']
                w += a
                prev = None
            else:
                w += a
                if prev is not None:
                    w += kern.get(prev + ch, 0.0)
                prev = ch
            i += 1
        return w


class ReplayMeasure:
    """tw() that replays widths Chrome recorded (golden-map.json scenario.tw) - for exact-output tests."""

    def __init__(self, log):
        self.m = {(js_num(a), js_num(b), s): w for a, b, s, w in log}

    def __call__(self, s, size, wt):
        return self.m[(js_num(size), js_num(wt), s)]


def fake_measure(s, size, wt):
    """Mirror of fakeMeasure in load.mjs (deterministic stand-in for property tests)."""
    w = 0
    for ch in to_js(s):
        w += ((ord(ch) % 7) + 4) * size / 10 * wt / 600
    return w


def fit_text(tw, s, mx, size=13, wt=600):
    """helpers 488-493: longest prefix (in UTF-16 units) + '…' that fits; '' if 1 unit or less would remain."""
    s = '' if not s else S(s)
    if tw(s, size, wt) <= mx:
        return s
    j = to_js(s)
    lo, hi = 0, len(j)
    while lo < hi:
        mid = (lo + hi + 1) >> 1
        if tw(from_js(j[:mid]) + '…', size, wt) <= mx:
            lo = mid
        else:
            hi = mid - 1
    return from_js(js_trim_end(j[:lo]) + '…') if lo > 1 else ''


# ------------------------------------------------------------------ map constants and helpers

PAL_EXP = {'bg': '#ffffff', 'ink': '#121418', 'mut': '#5a606a', 'line': '#e4e6ea', 'rail': '#b9bec6', 'same': '#1f6fd1',
           'alt': '#e89a00', 'inv': '#d42a5b', 'om': '#9aa0a8', 'fl': '#9097a1', 'onsame': '#ffffff', 'oninv': '#ffffff',
           'onalt': '#121418'}
REL = {'same': {'label': 'Same beat', 'verb': 'Keeps', 'c': 'same'},
       'altered': {'label': 'Altered', 'verb': 'Alters', 'c': 'alt'},
       'inverted': {'label': 'Inverted', 'verb': 'Inverts', 'c': 'inv'},
       'new': {'label': 'New in fic', 'verb': 'Adds', 'c': 'ink'},
       'omitted': {'label': 'Dropped', 'verb': 'Drops', 'c': 'om'}}
LVL = {3: 'Major beats only', 2: 'Major and minor beats', 1: 'Every beat, down to small details'}


def rad(e):
    return 13 if e.get('weight') == 'major' else 8 if e.get('weight') == 'detail' else 10.5


def tier_of(e):
    return 3 if e.get('weight') == 'major' else 1 if e.get('weight') == 'detail' else 2


def thr_of(z):
    return 3 if z < 1 else 2 if z < 2 else 1


def spread(items, a, b, gap=4):
    items.sort(key=lambda it: it['x'])
    n = len(items)
    for i in range(n):
        it = items[i]
        it['x'] = max(it['x'], a + it['r'])
        if i:
            it['x'] = max(it['x'], items[i - 1]['x'] + items[i - 1]['r'] + it['r'] + gap)
    for i in range(n - 1, -1, -1):
        it = items[i]
        it['x'] = min(it['x'], b - it['r'])
        if i < n - 1:
            it['x'] = min(it['x'], items[i + 1]['x'] - items[i + 1]['r'] - it['r'] - gap)


def _beat(al, eid):
    return (al.get('beats') or {}).get(eid)


def fic_shown(f, e, thr, c_shown):
    if tier_of(e) >= thr:
        return True
    al = f.get('al')
    if not al or al.get('stale'):
        return False
    b = _beat(al, e['id'])
    return bool(b and b.get('o') and b.get('rel') != 'new' and b['o'] in c_shown)


# ------------------------------------------------------------------ project accessors (state lines 798-800, 1803)

def orig(P):
    return P['stories'].get(P['originalId']) if P else None


def fics(P):
    return [P['stories'][i] for i in P['ficIds'] if P['stories'].get(i)] if P else []


def vis_fics(P):
    hid = P.get('hidden') or []
    return [f for f in fics(P) if f['id'] not in hid]


def canon_num(P, eid):
    o = orig(P)
    if o and o.get('an'):
        for i, e in enumerate(o['an']['events']):
            if e['id'] == eid:
                return i + 1
    return 0


def finding(P, SC):
    """lines 1829-1840."""
    o = orig(P)
    if not o:
        return 'Add the original story to start.'
    if not o.get('an'):
        return f'Analyse “{S(o.get("title"))}” to map its beats, then add fanfics to compare against it.'
    ev = o['an']['events']
    n_maj = len([e for e in ev if e.get('weight') == 'major'])
    sc = [(f, SC.get(f['id'])) for f in fics(P) if SC.get(f['id'])]
    if not sc:
        tail = 'Analyse the fanfics to see how they line up.' if fics(P) else 'Add a fanfic to compare.'
        return f'The original maps to {len(ev)} beats ({n_maj} major). {tail}'
    if len(sc) == 1:
        f, s = sc[0]
        div = f' and first departs at beat {canon_num(P, s["div"]["id"])}, “{S(s["div"]["title"])}”' if s.get('div') else ''
        return f'“{S(f["title"])}” is {pct(s["overall"])} similar: it keeps or reworks {s["kept"]} of {s["total"]} canon beats{div}.'
    sc.sort(key=lambda x: -x[1]['overall'])           # JS: sort((a, b) => b.overall - a.overall), stable
    (bf, bs), (wf, ws) = sc[0], sc[-1]
    return (f'“{S(bf["title"])}” tracks the original most closely ({pct(bs["overall"])}, {bs["counts"]["same"]} beats unchanged); '
            f'“{S(wf["title"])}” departs furthest ({pct(ws["overall"])}, {ws["counts"]["inverted"] + ws["counts"]["omitted"]} beats inverted or dropped).')


def sel_tier(P, sel):
    """lines 2089-2096."""
    o = orig(P)
    if not sel or not o or not o.get('an'):
        return 3
    if sel['t'] == 'c':
        e = next((x for x in o['an']['events'] if x['id'] == sel['id']), None)
        return tier_of(e) if e else 3
    f = P['stories'].get(sel.get('fid'))
    e = next((x for x in f['an']['events'] if x['id'] == sel['id']), None) if f and f.get('an') else None
    if not e:
        return 3
    t = tier_of(e)
    b = f.get('al') and not f['al'].get('stale') and _beat(f['al'], e['id'])
    if b and b.get('o') and b.get('rel') != 'new':
        c = next((x for x in o['an']['events'] if x['id'] == b['o']), None)
        if c:
            t = max(t, tier_of(c))
    return t


def pick_default(P, SC, zoom):
    """lines 2111-2120."""
    o = orig(P)
    if not o or not o.get('an') or not o['an']['events']:
        return None
    best, best_n, thr = None, -math.inf, thr_of(zoom)
    for e in o['an']['events']:
        n = 0
        for f in vis_fics(P):
            s = SC.get(f['id'])
            if s and s['status'].get(e['id']) != 'same':
                n += 1
        k = n + (1.5 if e.get('weight') == 'major' else -.5 if e.get('weight') == 'detail' else 0) + (100 if tier_of(e) >= thr else 0)
        if k > best_n:
            best_n, best = k, e
    return {'t': 'c', 'id': best['id'], 'auto': True}


def valid_sel(P, s):
    """lines 2121-2125."""
    if not s:
        return False
    o = orig(P)
    if s['t'] == 'c':
        return bool(o and o.get('an') and any(e['id'] == s['id'] for e in o['an']['events']))
    f = P['stories'].get(s.get('fid'))
    return bool(f and f.get('an') and any(e['id'] == s['id'] for e in f['an']['events']))


# ------------------------------------------------------------------ mapSVG (lines 1898-2043)

def map_svg(P, SC, tw, exp, avail_w, zoom, fic=None, sel=None):
    """Returns dict(svg, W, H, heads, geo={L, plotW}, hidden, thr). exp=True is the export; exp=False the live map
    (then sel = the page's ui.sel). `fic` is the page's ui.fic (bold lane title, also in the export)."""
    z = zoom
    thr = thr_of(z)
    col = (lambda k: PAL_EXP[k]) if exp else (lambda k: f'var(--{k})')
    fit = lambda s, mx, size=13, wt=600: fit_text(tw, s, mx, size, wt)  # noqa: E731
    o = orig(P)
    oa = o.get('an') if o else None
    lanes = vis_fics(P)
    narrow = not exp and avail_w < 560
    L = 104 if narrow else 178
    R = 26
    c_shown_ev = [e for e in oa['events'] if tier_of(e) >= thr] if oa else []
    c_shown = set(e['id'] for e in c_shown_ev)
    f_shown_ev = lambda f: [e for e in f['an']['events'] if fic_shown(f, e, thr, c_shown)] if f.get('an') else []  # noqa: E731

    def need(evs):
        a = 0
        for e in evs:
            a = a + 2 * rad(e) + 5
        return a * 1.12
    fit_w = 1280 if exp else avail_w
    plot_w = js_round(max((fit_w - L - R) * max(1, z), need(c_shown_ev), *[need(f_shown_ev(f)) for f in lanes], 300))
    W = L + R + plot_w
    x0, x1 = L, W - R
    X = lambda p: x0 + clamp(p, 0, 100) / 100 * (x1 - x0)  # noqa: E731
    rows_n = 3 if z >= 2 else 2
    fic_labels = z >= 1.5
    TOP = 70 if exp else 0
    yC = TOP + (108 if rows_n == 3 else 84)
    LH = 128 if fic_labels else 104
    H = yC + 36 + len(lanes) * LH + (64 if exp else 10)
    lbl_w = (90 if narrow else 150) * (1.7 if z >= 3 else 1.35 if z >= 1.5 else 1)
    font = 'Overpass, Arial, Helvetica, sans-serif'
    halo = (f' stroke="{PAL_EXP["bg"]}" stroke-width="4" paint-order="stroke" stroke-linejoin="round"' if exp
            else ' style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round"')
    sel = None if exp else sel
    dim_ok = bool(sel and not sel.get('auto') and sel_tier(P, sel) >= thr)
    out, heads = [], []
    hidden = 0
    out.append(f'<svg {"xmlns=\"http://www.w3.org/2000/svg\" " if exp else "id=\"map\" "}width="{S(W)}" height="{S(H)}" '
               f'viewBox="0 0 {S(W)} {S(H)}" font-family="{font}" role="img" aria-label="Beat map comparing '
               f'{esc(o.get("title") if o else "the original")} with {len(lanes)} fanfic{"" if len(lanes) == 1 else "s"}. {LVL[thr]}.">')
    if exp:
        out.append(f'<rect width="{S(W)}" height="{S(H)}" fill="{PAL_EXP["bg"]}"/>')
        out.append(f'<text x="24" y="38" font-size="24" font-weight="800" fill="{PAL_EXP["ink"]}">{esc(P.get("name"))}</text>'
                   f'<text x="24" y="60" font-size="14" fill="{PAL_EXP["mut"]}">{esc(trunc(finding(P, SC), 170))}</text>')
    # canon lane
    cx = {}
    c_items = []
    canon_head = (f'<text x="16" y="{S(yC - 6)}" font-size="13" fill="{col("mut")}">Original</text>'
                  f'<text x="16" y="{S(yC + 13)}" font-size="15" font-weight="800" fill="{col("ink")}">'
                  f'{esc(fit(o.get("title") if o else "", L - 26, 15, 800))}</text>')
    out.append(f'<g class="lanehead">{canon_head}</g>')
    heads.append(canon_head)
    out.append(f'<line x1="{S(x0 - 12)}" y1="{S(yC)}" x2="{S(x1 + 12)}" y2="{S(yC)}" stroke="{col("ink")}" stroke-width="6" stroke-linecap="round"/>')
    if oa:
        num = {}
        for i, e in enumerate(oa['events']):
            num[e['id']] = i + 1                 # Object.fromEntries: a repeated id keeps its last index
        c_items = [{'e': e, 'i': num[e['id']] - 1, 'x': X(e['pos']), 'r': rad(e)} for e in c_shown_ev]
        spread(c_items, x0, x1, 5)
        for it in c_items:
            cx[it['e']['id']] = it['x']
        for e in oa['events']:
            if e['id'] not in c_shown:
                cx[e['id']] = X(e['pos'])
                hidden += 1
        rows = [[] for _ in range(rows_n)]
        row_y = [yC - 26, yC - 50, yC - 74]
        leaders, texts = [], []
        order = sorted(c_items, key=lambda it: (-tier_of(it['e']), it['x']))
        for it in order:
            tier = tier_of(it['e'])
            size = 12 if tier == 1 else 13
            wt = 600 if tier == 3 else 400
            txt = fit(it['e'].get('title'), lbl_w * .85 if tier == 1 else lbl_w, size, wt)
            if not txt:
                continue
            w = tw(txt, size, wt) + 10
            c = clamp(it['x'], w / 2 + 2, W - w / 2 - 2)
            ri = next((k for k, row in enumerate(rows) if all(c + w / 2 < a or c - w / 2 > b for a, b in row)), -1)
            if ri < 0:
                continue
            rows[ri].append((c - w / 2, c + w / 2))
            dim = dim_ok and sel['t'] == 'c' and sel['id'] != it['e']['id']
            op = S(.45 if dim else 1)
            if ri > 0:
                leaders.append(f'<line x1="{S(it["x"])}" y1="{S(row_y[ri] + 5)}" x2="{S(it["x"])}" y2="{S(yC - it["r"] - 18)}" '
                               f'stroke="{col("rail")}" stroke-width="1" opacity="{op}"/>')
            texts.append(f'<text x="{S(c)}" y="{S(row_y[ri])}" text-anchor="middle" font-size="{size}" font-weight="{wt}" '
                         f'fill="{col("ink" if tier == 3 else "mut")}" opacity="{op}"{halo}>{esc(txt)}</text>')
        out += leaders + texts
        for e in oa['events']:
            if e['id'] not in c_shown:
                out.append(f'<g class="st tick" data-k="c|{esc(e["id"])}" tabindex="-1" role="button" aria-label="Canon beat '
                           f'{S(num[e["id"]])}: {esc(e.get("title"))} (zoom in to show)"><circle cx="{S(cx[e["id"]])}" cy="{S(yC)}" r="7" '
                           f'fill="transparent"/><circle cx="{S(cx[e["id"]])}" cy="{S(yC)}" r="2.3" fill="{col("bg")}"/></g>')
        for it in c_items:
            e = it['e']
            on = bool(sel and sel['t'] == 'c' and sel['id'] == e['id'])
            sf = P['stories'].get(sel.get('fid')) if sel and sel['t'] == 'f' else None
            rel = bool(sf and sf.get('al') and (_beat(sf['al'], sel['id']) or {}).get('o') == e['id'])
            dim = dim_ok and not on and not rel
            fs = 11 if e.get('weight') == 'detail' else 13
            sw = 3.5 if e.get('weight') == 'major' else 2.5 if e.get('weight') == 'detail' else 3
            out.append(f'<g class="st" data-k="c|{esc(e["id"])}" tabindex="{-1 if exp else 0}" role="button" aria-label="Canon beat '
                       f'{S(it["i"] + 1)}: {esc(e.get("title"))}" opacity="{S(.55 if dim else 1)}"><circle class="ring" cx="{S(it["x"])}" '
                       f'cy="{S(yC)}" r="{S(it["r"] + 5)}" fill="none" stroke="{col("ink") if on or rel else "transparent"}" stroke-width="2"/>'
                       f'<circle cx="{S(it["x"])}" cy="{S(yC)}" r="{S(it["r"] + 6)}" fill="transparent"/><circle cx="{S(it["x"])}" cy="{S(yC)}" '
                       f'r="{S(it["r"])}" fill="{col("bg")}" stroke="{col("ink")}" stroke-width="{S(sw)}"/><text x="{S(it["x"])}" '
                       f'y="{S(yC + fs * .35)}" text-anchor="middle" font-size="{fs}" font-weight="800" fill="{col("ink")}">{S(it["i"] + 1)}</text></g>')
    # fic lanes
    for li, f in enumerate(lanes):
        top = yC + 36 + li * LH
        yR, yF = top + 14, top + 68
        s = SC.get(f['id'])
        fa, al = f.get('an'), f.get('al')
        usable = bool(fa and al and not al.get('stale') and s)
        out.append(f'<line x1="0" y1="{S(top - 4)}" x2="{S(W)}" y2="{S(top - 4)}" stroke="{col("line")}" stroke-width="1"/>')
        sub = 'Not analysed yet' if not fa else 'Needs comparing again' if not usable else f'{pct(s["overall"])} similar'
        sel_lane = fic == f['id']
        lw = 800 if sel_lane else 600
        head_txt = (f'<text x="16" y="{S(yF - 6)}" font-size="15" font-weight="{lw}" fill="{col("ink")}">{esc(fit(f.get("title"), L - 26, 15, lw))}</text>'
                    f'<text x="16" y="{S(yF + 14)}" font-size="13" fill="{col("mut")}">{esc(sub)}</text>')
        rect = f'<rect x="0" y="{S(top)}" width="{S(L - 8)}" height="{S(LH - 8)}" fill="transparent"/>'
        out.append(f'<g class="lanehead" data-lane="{esc(f["id"])}">{rect}{head_txt}</g>')
        heads.append(f'<line x1="0" y1="{S(top - 4)}" x2="{S(L)}" y2="{S(top - 4)}" stroke="{col("line")}" stroke-width="1"/>'
                     f'<g class="lanehead" data-lane="{esc(f["id"])}" style="cursor:pointer">{rect}{head_txt}</g>')
        out.append(f'<line x1="{S(x0 - 12)}" y1="{S(yR)}" x2="{S(x1 + 12)}" y2="{S(yR)}" stroke="{col("rail")}" stroke-width="2" stroke-linecap="round"/>')
        shown = set(e['id'] for e in f_shown_ev(f)) if fa else set()
        linked = set()
        if usable:
            for i in shown:
                b = _beat(al, i)
                if b and b.get('o') and b.get('rel') != 'new':
                    linked.add(b['o'])
        if oa:
            for e in oa['events']:
                if e['id'] not in c_shown and e['id'] not in linked:
                    continue
                x, small = cx[e['id']], e['id'] not in c_shown
                st = (s['status'].get(e['id']) or 'omitted') if usable else None
                hi = bool(sel and sel['t'] == 'c' and sel['id'] == e['id'])
                if not st:
                    out.append(f'<circle cx="{S(x)}" cy="{S(yR)}" r="3.5" fill="{col("rail")}"/>')
                elif st == 'omitted':
                    out.append(f'<circle cx="{S(x)}" cy="{S(yR)}" r="{S(7 if hi else 3.5 if small else 5)}" fill="{col("bg")}" stroke="{col("om")}" '
                               f'stroke-width="2" stroke-dasharray="3 2.2"/>')
                else:
                    out.append(f'<circle cx="{S(x)}" cy="{S(yR)}" r="{S(6.5 if hi else 3 if small else 4.5)}" fill="{col(REL[st]["c"])}"/>')
        out.append(f'<line x1="{S(x0 - 12)}" y1="{S(yF)}" x2="{S(x1 + 12)}" y2="{S(yF)}" stroke="{col("fl")}" stroke-width="5" stroke-linecap="round"/>')
        if not fa:
            out.append(f'<text x="{S((x0 + x1) / 2)}" y="{S(yF + 30)}" text-anchor="middle" font-size="13" fill="{col("mut")}">'
                       f'Analyse this fanfic in Sources to place its beats</text>')
            continue
        for e in fa['events']:
            if e['id'] not in shown:
                hidden += 1
                xe = S(X(e['pos']))
                out.append(f'<g class="st tick" data-k="f|{esc(f["id"])}|{esc(e["id"])}" tabindex="-1" role="button" aria-label="'
                           f'{esc(f.get("title"))} beat: {esc(e.get("title"))} (zoom in to show)"><circle cx="{xe}" cy="{S(yF)}" r="7" '
                           f'fill="transparent"/><circle cx="{xe}" cy="{S(yF)}" r="2" fill="{col("bg")}"/></g>')
        items = [{'e': e, 'x': X(e['pos']), 'r': rad(e)} for e in fa['events'] if e['id'] in shown]
        spread(items, x0, x1, 5)
        conns, stations, labels = [], [], []
        lrows = [[], []] if fic_labels else [[]]
        lbl_order = []
        for it in items:
            e = it['e']
            b = _beat(al, e['id']) if usable else None
            if not usable:
                rel = 'unk'
            else:
                rel = b['rel'] if (b and b.get('o') and b.get('rel') != 'new' and cx.get(b['o']) is not None) else 'new'
            on = bool(sel and sel['t'] == 'f' and sel.get('fid') == f['id'] and sel['id'] == e['id'])
            lk = bool(sel and sel['t'] == 'c' and b and b.get('o') == sel['id'] and rel != 'new')
            dim = dim_ok and not on and not lk
            op = .3 if dim else 1
            if rel in ('same', 'altered', 'inverted'):
                ox = cx[b['o']]
                y1 = yF - it['r'] - 1
                y2 = yR + (5 if b['o'] in c_shown else 3)
                my = (y1 + y2) / 2
                dash = ' stroke-dasharray="6 4"' if rel == 'altered' else ' stroke-dasharray="1.5 4.5"' if rel == 'inverted' else ''
                conns.append(f'<path d="M{S(it["x"])} {S(y1)} C{S(it["x"])} {S(my)} {S(ox)} {S(my)} {S(ox)} {S(y2)}" fill="none" '
                             f'stroke="{col(REL[rel]["c"])}" stroke-width="{S(3.5 if on or lk else 2.5)}" stroke-linecap="round"{dash} '
                             f'opacity="{S(.18 if dim else .95)}"/>')
            nn = (canon_num(P, b['o']) if cx.get(b['o']) is not None else '') if rel not in ('new', 'unk') else ''
            ring = (f'<circle class="ring" cx="{S(it["x"])}" cy="{S(yF)}" r="{S(it["r"] + 5)}" fill="none" '
                    f'stroke="{col("ink") if on or lk else "transparent"}" stroke-width="2"/><circle cx="{S(it["x"])}" cy="{S(yF)}" '
                    f'r="{S(it["r"] + 6)}" fill="transparent"/>')
            det = e.get('weight') == 'detail'
            fs = 10 if det else 13
            if rel == 'new':
                d = it['r'] + 2
                x = it['x']
                shape = (f'<path d="M{S(x)} {S(yF - d)} L{S(x + d)} {S(yF)} L{S(x)} {S(yF + d)} L{S(x - d)} {S(yF)} Z" fill="{col("ink")}" '
                         f'stroke="{col("bg")}" stroke-width="2"/><text x="{S(x)}" y="{S(yF + (4 if det else 5))}" text-anchor="middle" '
                         f'font-size="{12 if det else 15}" font-weight="800" fill="{col("bg")}">+</text>')
            elif rel == 'unk':
                shape = f'<circle cx="{S(it["x"])}" cy="{S(yF)}" r="{S(it["r"])}" fill="{col("om")}" stroke="{col("bg")}" stroke-width="2"/>'
            else:
                fill_k = REL[rel]['c']
                txt_k = {'same': 'onsame', 'alt': 'onalt', 'inv': 'oninv'}[fill_k]
                shape = (f'<circle cx="{S(it["x"])}" cy="{S(yF)}" r="{S(it["r"])}" fill="{col(fill_k)}" stroke="{col("bg")}" stroke-width="2"/>'
                         f'<text x="{S(it["x"])}" y="{S(yF + fs * .35)}" text-anchor="middle" font-size="{fs}" font-weight="800" '
                         f'fill="{col(txt_k)}">{S(nn)}</text>')
            tail = 'New in fic' if rel == 'new' else '' if rel == 'unk' else REL[rel]['verb'] + ' canon beat ' + S(nn)
            aria = f'{S(f.get("title"))} beat: {S(e.get("title"))}. {tail}'
            stations.append(f'<g class="st" data-k="f|{esc(f["id"])}|{esc(e["id"])}" tabindex="{-1 if exp else 0}" role="button" '
                            f'aria-label="{esc(aria)}" opacity="{S(op)}">{ring}{shape}</g>')
            if fic_labels or (rel == 'new' and e.get('weight') == 'major' and not narrow):
                lbl_order.append((it, rel, op))
        lbl_order.sort(key=lambda t: (t[1] != 'new', -tier_of(t[0]['e']), t[0]['x']))
        for it, rel, op in lbl_order:
            tier = tier_of(it['e'])
            size = 12 if fic_labels else 13
            wt = 600 if tier == 3 or rel == 'new' else 400
            txt = fit(it['e'].get('title'), lbl_w * .9 if fic_labels else 140, size, wt)
            if not txt:
                continue
            w = tw(txt, size, wt) + 10
            c = clamp(it['x'], x0 + w / 2 - 20, W - w / 2 - 2)
            ri = next((k for k, row in enumerate(lrows) if all(c + w / 2 < a or c - w / 2 > zz for a, zz in row)), -1)
            if ri < 0:
                continue
            lrows[ri].append((c - w / 2, c + w / 2))
            y = yF + 31 + ri * 16 if fic_labels else yF + it['r'] + 17
            labels.append(f'<text x="{S(c)}" y="{S(y)}" text-anchor="middle" font-size="{size}" font-weight="{wt}" '
                          f'fill="{col("ink" if rel == "new" or tier == 3 else "mut")}" opacity="{S(op)}"{halo}>{esc(txt)}</text>')
        out += conns + stations + labels
    if exp:
        ly = H - 26
        lx = 24
        mut = PAL_EXP['mut']

        def item(draw, label):
            nonlocal lx
            out.append(draw(lx))
            out.append(f'<text x="{S(lx + 30)}" y="{S(ly + 5)}" font-size="13" fill="{mut}">{label}</text>')
            lx = lx + 30 + tw(label, 13, 400) + 22
        item(lambda x: f'<circle cx="{S(x + 10)}" cy="{S(ly)}" r="8" fill="{PAL_EXP["same"]}"/>', 'Same beat')
        item(lambda x: f'<circle cx="{S(x + 10)}" cy="{S(ly)}" r="8" fill="{PAL_EXP["alt"]}"/>', 'Altered (dashed link)')
        item(lambda x: f'<circle cx="{S(x + 10)}" cy="{S(ly)}" r="8" fill="{PAL_EXP["inv"]}"/>', 'Inverted (dotted link)')
        item(lambda x: f'<path d="M{S(x + 10)} {S(ly - 9)} L{S(x + 19)} {S(ly)} L{S(x + 10)} {S(ly + 9)} L{S(x + 1)} {S(ly)} Z" fill="{PAL_EXP["ink"]}"/>', 'New in fic')
        item(lambda x: f'<circle cx="{S(x + 10)}" cy="{S(ly)}" r="6" fill="#fff" stroke="{PAL_EXP["om"]}" stroke-width="2" stroke-dasharray="3 2.2"/>', 'Dropped canon beat')
        item(lambda x: f'<circle cx="{S(x + 10)}" cy="{S(ly)}" r="8" fill="#fff" stroke="{PAL_EXP["ink"]}" stroke-width="3"/>', 'Numbers = canon beat')
        more = f' ({hidden} smaller beats not shown)' if hidden else ''
        out.append(f'<text x="{S(W - 24)}" y="{S(ly + 5)}" text-anchor="end" font-size="13" fill="{mut}">{esc(LVL[thr])}{more}</text>')
    out.append('</svg>')
    hw = L - 6
    head_svg = '' if exp else (f'<svg width="{S(hw)}" height="{S(H)}" viewBox="0 0 {S(hw)} {S(H)}" font-family="{font}" aria-hidden="true">'
                               f'<rect width="{S(hw)}" height="{S(H)}" fill="{col("bg")}"/><line x1="{S(hw - .5)}" y1="0" x2="{S(hw - .5)}" '
                               f'y2="{S(H)}" stroke="{col("line")}"/>{"".join(heads)}</svg>')
    return {'svg': ''.join(out), 'W': W, 'H': H, 'heads': head_svg, 'geo': {'L': L, 'plotW': x1 - x0}, 'hidden': hidden, 'thr': thr}


def export_svg(P, tw, zoom=1, fic=None):
    """exportSvg (line 3111): mapSVG(true, 1280) after computeAll(). The page's current ui.zoom and ui.fic decide
    the output; the caller must refuse when the original has no analysis (doExport 3192)."""
    SC = compute_all(P)
    return map_svg(P, SC, tw, True, 1280, zoom, fic)
