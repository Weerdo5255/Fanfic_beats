"""The beat map as SVG (a port of the page's mapSVG) and the one-line finding above it.

The export (exp=True) is what the SVG and PNG exports and the HTML report show; the page draws the live map itself
with the same code (exp=False here gives that output too, for parity checks). The output must equal the page's byte
for byte, so numbers are written as JavaScript writes them (js_num), arithmetic keeps the JavaScript order, label
widths come from the measure function `tw`, and elements are emitted in the page's order.
"""
from __future__ import annotations

from collections.abc import Callable

from .jscompat import UNDEF, clamp, esc, js_num, js_round, js_str, js_truthy, lone_to_fffd, trunc
from .model import REL, fics, orig, vis_fics
from .scoring import canon_num, compute_all
from .textmeasure import DEFAULT_MEASURE, Measure, fit_text

# Export colours: the page's light theme.
PAL_EXP = {'bg': '#ffffff', 'ink': '#121418', 'mut': '#5a606a', 'line': '#e4e6ea', 'rail': '#b9bec6',
           'same': '#1f6fd1', 'alt': '#e89a00', 'inv': '#d42a5b', 'om': '#9aa0a8', 'fl': '#9097a1',
           'onsame': '#ffffff', 'oninv': '#ffffff', 'onalt': '#121418'}
# Which beats a zoom level draws, by tier (3 major, 2 minor, 1 detail).
LVL = {3: 'Major beats only', 2: 'Major and minor beats', 1: 'Every beat, down to small details'}
ZMIN, ZMAX = 0.5, 12
EXPORT_W = 1280
FONT = 'Overpass, Arial, Helvetica, sans-serif'
_ON_COLOUR = {'same': 'onsame', 'alt': 'onalt', 'inv': 'oninv'}


def pct(v: object) -> str:
    """The page's pct: Math.round((v || 0) * 100) + '%'."""
    return js_num(js_round((v if js_truthy(v) else 0) * 100)) + '%'


def _rad(e: dict) -> float:
    w = e.get('weight')
    return 13 if w == 'major' else 8 if w == 'detail' else 10.5


def _tier(e: dict) -> int:
    w = e.get('weight')
    return 3 if w == 'major' else 1 if w == 'detail' else 2


def thr_of(z: float) -> int:
    """The smallest tier drawn at zoom z."""
    return 3 if z < 1 else 2 if z < 2 else 1


def spread(items: list[dict], a: float, b: float, gap: float = 4) -> None:
    """Sorts items ({x, r, ...}) by x in place and moves them apart so that circles of radius r keep `gap` between
    them inside [a, b]: a forward pass, then a backward pass."""
    items.sort(key=lambda it: it['x'])
    n = len(items)
    for i, it in enumerate(items):
        it['x'] = max(it['x'], a + it['r'])
        if i:
            prev = items[i - 1]
            it['x'] = max(it['x'], prev['x'] + prev['r'] + it['r'] + gap)
    for i in range(n - 1, -1, -1):
        it = items[i]
        it['x'] = min(it['x'], b - it['r'])
        if i < n - 1:
            nxt = items[i + 1]
            it['x'] = min(it['x'], nxt['x'] - nxt['r'] - it['r'] - gap)


def _beat(al: dict, eid: str) -> dict | None:
    return (al.get('beats') or {}).get(eid)


def _matched(b: dict | None) -> bool:
    return bool(b and b.get('o') and b.get('rel') != 'new')


def _fic_shown(f: dict, e: dict, thr: int, c_shown: set[str]) -> bool:
    # a fanfic beat matched to a drawn canon beat is drawn even when it is smaller than the zoom shows
    if _tier(e) >= thr:
        return True
    al = f.get('al')
    if not al or al.get('stale'):
        return False
    b = _beat(al, e['id'])
    return _matched(b) and b['o'] in c_shown


def _sel_tier(p: dict, sel: dict) -> int:
    """The tier of the selected beat (a fanfic beat counts at least as its matched canon beat's tier)."""
    o = orig(p)
    if not sel or not o or not o.get('an'):
        return 3
    if sel['t'] == 'c':
        e = next((x for x in o['an']['events'] if x['id'] == sel['id']), None)
        return _tier(e) if e else 3
    f = p['stories'].get(sel.get('fid'))
    e = next((x for x in f['an']['events'] if x['id'] == sel['id']), None) if f and f.get('an') else None
    if not e:
        return 3
    t = _tier(e)
    b = f.get('al') and not f['al'].get('stale') and _beat(f['al'], e['id'])
    if _matched(b):
        c = next((x for x in o['an']['events'] if x['id'] == b['o']), None)
        if c:
            t = max(t, _tier(c))
    return t


def _free_row(rows: list[list[tuple[float, float]]], c: float, w: float) -> int:
    """The first row where a label of width w centred at c overlaps no placed label, or -1."""
    return next((k for k, row in enumerate(rows) if all(c + w / 2 < a or c - w / 2 > b for a, b in row)), -1)


def finding(p: dict, sc: dict) -> str:
    """The one-line finding over the map and in the reports (not escaped). Counts every fanfic, hidden or not."""
    o = orig(p)
    if not o:
        return 'Add the original story to start.'
    if not o.get('an'):
        return f'Analyse “{js_str(o.get("title", UNDEF))}” to map its beats, then add fanfics to compare against it.'
    ev = o['an']['events']
    n_major = sum(1 for e in ev if e.get('weight') == 'major')
    scored = [(f, sc.get(f['id'])) for f in fics(p) if sc.get(f['id'])]
    if not scored:
        tail = 'Analyse the fanfics to see how they line up.' if fics(p) else 'Add a fanfic to compare.'
        return f'The original maps to {len(ev)} beats ({n_major} major). {tail}'
    if len(scored) == 1:
        f, s = scored[0]
        div = s.get('div')
        at = f' and first departs at beat {canon_num(p, div["id"])}, “{js_str(div.get("title", UNDEF))}”' if div else ''
        return (f'“{js_str(f.get("title", UNDEF))}” is {pct(s["overall"])} similar: it keeps or reworks '
                f'{s["kept"]} of {s["total"]} canon beats{at}.')
    scored.sort(key=lambda x: -x[1]['overall'])
    (bf, bs), (wf, ws) = scored[0], scored[-1]
    return (f'“{js_str(bf.get("title", UNDEF))}” tracks the original most closely ({pct(bs["overall"])}, '
            f'{bs["counts"]["same"]} beats unchanged); “{js_str(wf.get("title", UNDEF))}” departs furthest '
            f'({pct(ws["overall"])}, {ws["counts"]["inverted"] + ws["counts"]["omitted"]} beats inverted or dropped).')


def map_svg(p: dict, sc: dict, tw: Measure, exp: bool, avail_w: float, zoom: float, fic: str | None = None,
            sel: dict | None = None) -> dict:
    """The page's mapSVG: {svg, W, H, heads, geo: {L, plotW}, hidden, thr}. `sc` holds the internal scores of
    compute_all, `fic` is the lane whose title is bold, `sel` the live map's selection (ignored by the export)."""
    z = zoom
    thr = thr_of(z)
    col: Callable[[str], str] = (lambda k: PAL_EXP[k]) if exp else (lambda k: f'var(--{k})')
    o = orig(p)
    oa = o.get('an') if o else None
    lanes = vis_fics(p)
    narrow = not exp and avail_w < 560
    L = 104 if narrow else 178
    R = 26
    c_shown_ev = [e for e in oa['events'] if _tier(e) >= thr] if oa else []
    c_shown = {e['id'] for e in c_shown_ev}

    def f_shown_ev(f: dict) -> list[dict]:
        return [e for e in f['an']['events'] if _fic_shown(f, e, thr, c_shown)] if f.get('an') else []

    def need(evs: list[dict]) -> float:
        a = 0
        for e in evs:
            a = a + 2 * _rad(e) + 5
        return a * 1.12

    fit_w = EXPORT_W if exp else avail_w
    plot_w = js_round(max((fit_w - L - R) * max(1, z), need(c_shown_ev), *[need(f_shown_ev(f)) for f in lanes], 300))
    W = L + R + plot_w
    x0, x1 = L, W - R

    def X(pos: float) -> float:
        return x0 + clamp(pos, 0, 100) / 100 * (x1 - x0)

    rows_n = 3 if z >= 2 else 2
    fic_labels = z >= 1.5
    top0 = 70 if exp else 0
    yC = top0 + (108 if rows_n == 3 else 84)
    LH = 128 if fic_labels else 104
    H = yC + 36 + len(lanes) * LH + (64 if exp else 10)
    lbl_w = (90 if narrow else 150) * (1.7 if z >= 3 else 1.35 if z >= 1.5 else 1)
    halo = (f' stroke="{PAL_EXP["bg"]}" stroke-width="4" paint-order="stroke" stroke-linejoin="round"' if exp
            else ' style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round"')
    sel = None if exp else sel
    dim_ok = bool(sel and not sel.get('auto') and _sel_tier(p, sel) >= thr)
    n = js_num
    out: list[str] = []
    heads: list[str] = []
    hidden = 0

    root = 'xmlns="http://www.w3.org/2000/svg"' if exp else 'id="map"'
    out.append(f'<svg {root} width="{n(W)}" '
               f'height="{n(H)}" viewBox="0 0 {n(W)} {n(H)}" font-family="{FONT}" role="img" aria-label="Beat map '
               f'comparing {esc(o.get("title") if o else "the original")} with {len(lanes)} '
               f'fanfic{"" if len(lanes) == 1 else "s"}. {LVL[thr]}.">')
    if exp:
        out.append(f'<rect width="{n(W)}" height="{n(H)}" fill="{PAL_EXP["bg"]}"/>')
        out.append(f'<text x="24" y="38" font-size="24" font-weight="800" fill="{PAL_EXP["ink"]}">{esc(p.get("name"))}'
                   f'</text><text x="24" y="60" font-size="14" fill="{PAL_EXP["mut"]}">'
                   f'{esc(trunc(finding(p, sc), 170))}</text>')

    # canon lane: head, line, labels, ticks for beats not drawn, stations
    canon_head = (f'<text x="16" y="{n(yC - 6)}" font-size="13" fill="{col("mut")}">Original</text>'
                  f'<text x="16" y="{n(yC + 13)}" font-size="15" font-weight="800" fill="{col("ink")}">'
                  f'{esc(fit_text(tw, o.get("title") if o else "", L - 26, 15, 800))}</text>')
    out.append(f'<g class="lanehead">{canon_head}</g>')
    heads.append(canon_head)
    out.append(f'<line x1="{n(x0 - 12)}" y1="{n(yC)}" x2="{n(x1 + 12)}" y2="{n(yC)}" stroke="{col("ink")}" '
               f'stroke-width="6" stroke-linecap="round"/>')
    cx: dict[str, float] = {}
    if oa:
        num = {e['id']: i + 1 for i, e in enumerate(oa['events'])}   # a repeated id keeps its last index, as in JS
        c_items = [{'e': e, 'i': num[e['id']] - 1, 'x': X(e['pos']), 'r': _rad(e)} for e in c_shown_ev]
        spread(c_items, x0, x1, 5)
        for it in c_items:
            cx[it['e']['id']] = it['x']
        for e in oa['events']:
            if e['id'] not in c_shown:
                cx[e['id']] = X(e['pos'])
                hidden += 1
        rows: list[list[tuple[float, float]]] = [[] for _ in range(rows_n)]
        row_y = [yC - 26, yC - 50, yC - 74]
        leaders, texts = [], []
        for it in sorted(c_items, key=lambda it: (-_tier(it['e']), it['x'])):
            tier = _tier(it['e'])
            size = 12 if tier == 1 else 13
            wt = 600 if tier == 3 else 400
            txt = fit_text(tw, it['e'].get('title'), lbl_w * .85 if tier == 1 else lbl_w, size, wt)
            if not txt:
                continue
            w = tw(txt, size, wt) + 10
            c = clamp(it['x'], w / 2 + 2, W - w / 2 - 2)
            ri = _free_row(rows, c, w)
            if ri < 0:
                continue
            rows[ri].append((c - w / 2, c + w / 2))
            dim = dim_ok and sel['t'] == 'c' and sel['id'] != it['e']['id']
            op = n(.45 if dim else 1)
            if ri > 0:
                leaders.append(f'<line x1="{n(it["x"])}" y1="{n(row_y[ri] + 5)}" x2="{n(it["x"])}" '
                               f'y2="{n(yC - it["r"] - 18)}" stroke="{col("rail")}" stroke-width="1" opacity="{op}"/>')
            texts.append(f'<text x="{n(c)}" y="{n(row_y[ri])}" text-anchor="middle" font-size="{size}" '
                         f'font-weight="{wt}" fill="{col("ink" if tier == 3 else "mut")}" opacity="{op}"{halo}>'
                         f'{esc(txt)}</text>')
        out += leaders + texts
        for e in oa['events']:
            if e['id'] not in c_shown:
                out.append(f'<g class="st tick" data-k="c|{esc(e["id"])}" tabindex="-1" role="button" '
                           f'aria-label="Canon beat {n(num[e["id"]])}: {esc(e.get("title"))} (zoom in to show)">'
                           f'<circle cx="{n(cx[e["id"]])}" cy="{n(yC)}" r="7" fill="transparent"/>'
                           f'<circle cx="{n(cx[e["id"]])}" cy="{n(yC)}" r="2.3" fill="{col("bg")}"/></g>')
        for it in c_items:
            e = it['e']
            on = bool(sel and sel['t'] == 'c' and sel['id'] == e['id'])
            sf = p['stories'].get(sel.get('fid')) if sel and sel['t'] == 'f' else None
            rel = bool(sf and sf.get('al') and (_beat(sf['al'], sel['id']) or {}).get('o') == e['id'])
            dim = dim_ok and not on and not rel
            fs = 11 if e.get('weight') == 'detail' else 13
            sw = 3.5 if e.get('weight') == 'major' else 2.5 if e.get('weight') == 'detail' else 3
            x = n(it['x'])
            out.append(f'<g class="st" data-k="c|{esc(e["id"])}" tabindex="{-1 if exp else 0}" role="button" '
                       f'aria-label="Canon beat {n(it["i"] + 1)}: {esc(e.get("title"))}" opacity="{n(.55 if dim else 1)}">'
                       f'<circle class="ring" cx="{x}" cy="{n(yC)}" r="{n(it["r"] + 5)}" fill="none" '
                       f'stroke="{col("ink") if on or rel else "transparent"}" stroke-width="2"/>'
                       f'<circle cx="{x}" cy="{n(yC)}" r="{n(it["r"] + 6)}" fill="transparent"/>'
                       f'<circle cx="{x}" cy="{n(yC)}" r="{n(it["r"])}" fill="{col("bg")}" stroke="{col("ink")}" '
                       f'stroke-width="{n(sw)}"/><text x="{x}" y="{n(yC + fs * .35)}" text-anchor="middle" '
                       f'font-size="{fs}" font-weight="800" fill="{col("ink")}">{n(it["i"] + 1)}</text></g>')

    # one lane per visible fanfic
    for li, f in enumerate(lanes):
        top = yC + 36 + li * LH
        yR, yF = top + 14, top + 68
        s = sc.get(f['id'])
        fa, al = f.get('an'), f.get('al')
        usable = bool(fa and al and not al.get('stale') and s)
        out.append(f'<line x1="0" y1="{n(top - 4)}" x2="{n(W)}" y2="{n(top - 4)}" stroke="{col("line")}" '
                   f'stroke-width="1"/>')
        sub = 'Not analysed yet' if not fa else 'Needs comparing again' if not usable else f'{pct(s["overall"])} similar'
        lw = 800 if fic == f['id'] else 600
        head_txt = (f'<text x="16" y="{n(yF - 6)}" font-size="15" font-weight="{lw}" fill="{col("ink")}">'
                    f'{esc(fit_text(tw, f.get("title"), L - 26, 15, lw))}</text>'
                    f'<text x="16" y="{n(yF + 14)}" font-size="13" fill="{col("mut")}">{esc(sub)}</text>')
        rect = f'<rect x="0" y="{n(top)}" width="{n(L - 8)}" height="{n(LH - 8)}" fill="transparent"/>'
        out.append(f'<g class="lanehead" data-lane="{esc(f["id"])}">{rect}{head_txt}</g>')
        heads.append(f'<line x1="0" y1="{n(top - 4)}" x2="{n(L)}" y2="{n(top - 4)}" stroke="{col("line")}" '
                     f'stroke-width="1"/><g class="lanehead" data-lane="{esc(f["id"])}" style="cursor:pointer">'
                     f'{rect}{head_txt}</g>')
        out.append(f'<line x1="{n(x0 - 12)}" y1="{n(yR)}" x2="{n(x1 + 12)}" y2="{n(yR)}" stroke="{col("rail")}" '
                   f'stroke-width="2" stroke-linecap="round"/>')
        shown = {e['id'] for e in f_shown_ev(f)} if fa else set()
        linked = {_beat(al, i)['o'] for i in shown if _matched(_beat(al, i))} if usable else set()
        if oa:
            # rail dots: how this fanfic treats each drawn (or linked) canon beat
            for e in oa['events']:
                if e['id'] not in c_shown and e['id'] not in linked:
                    continue
                x, small = n(cx[e['id']]), e['id'] not in c_shown
                st = (s['status'].get(e['id']) or 'omitted') if usable else None
                hi = bool(sel and sel['t'] == 'c' and sel['id'] == e['id'])
                if not st:
                    out.append(f'<circle cx="{x}" cy="{n(yR)}" r="3.5" fill="{col("rail")}"/>')
                elif st == 'omitted':
                    out.append(f'<circle cx="{x}" cy="{n(yR)}" r="{n(7 if hi else 3.5 if small else 5)}" '
                               f'fill="{col("bg")}" stroke="{col("om")}" stroke-width="2" stroke-dasharray="3 2.2"/>')
                else:
                    out.append(f'<circle cx="{x}" cy="{n(yR)}" r="{n(6.5 if hi else 3 if small else 4.5)}" '
                               f'fill="{col(REL[st]["c"])}"/>')
        out.append(f'<line x1="{n(x0 - 12)}" y1="{n(yF)}" x2="{n(x1 + 12)}" y2="{n(yF)}" stroke="{col("fl")}" '
                   f'stroke-width="5" stroke-linecap="round"/>')
        if not fa:
            out.append(f'<text x="{n((x0 + x1) / 2)}" y="{n(yF + 30)}" text-anchor="middle" font-size="13" '
                       f'fill="{col("mut")}">Analyse this fanfic in Sources to place its beats</text>')
            continue
        for e in fa['events']:
            if e['id'] not in shown:
                hidden += 1
                xe = n(X(e['pos']))
                out.append(f'<g class="st tick" data-k="f|{esc(f["id"])}|{esc(e["id"])}" tabindex="-1" role="button" '
                           f'aria-label="{esc(f.get("title"))} beat: {esc(e.get("title"))} (zoom in to show)">'
                           f'<circle cx="{xe}" cy="{n(yF)}" r="7" fill="transparent"/>'
                           f'<circle cx="{xe}" cy="{n(yF)}" r="2" fill="{col("bg")}"/></g>')
        items = [{'e': e, 'x': X(e['pos']), 'r': _rad(e)} for e in fa['events'] if e['id'] in shown]
        spread(items, x0, x1, 5)
        conns, stations, labels = [], [], []
        candidates = []
        for it in items:
            e = it['e']
            x = n(it['x'])
            b = _beat(al, e['id']) if usable else None
            if not usable:
                rel = 'unk'
            else:   # a match to a canon beat that no longer exists is drawn as new
                rel = b['rel'] if _matched(b) and cx.get(b['o']) is not None else 'new'
            on = bool(sel and sel['t'] == 'f' and sel.get('fid') == f['id'] and sel['id'] == e['id'])
            lk = bool(sel and sel['t'] == 'c' and b and b.get('o') == sel['id'] and rel != 'new')
            dim = dim_ok and not on and not lk
            op = .3 if dim else 1
            if rel in ('same', 'altered', 'inverted'):
                ox = n(cx[b['o']])
                y1 = yF - it['r'] - 1
                y2 = yR + (5 if b['o'] in c_shown else 3)
                my = n((y1 + y2) / 2)
                dash = (' stroke-dasharray="6 4"' if rel == 'altered' else ' stroke-dasharray="1.5 4.5"'
                        if rel == 'inverted' else '')
                conns.append(f'<path d="M{x} {n(y1)} C{x} {my} {ox} {my} {ox} {n(y2)}" fill="none" '
                             f'stroke="{col(REL[rel]["c"])}" stroke-width="{n(3.5 if on or lk else 2.5)}" '
                             f'stroke-linecap="round"{dash} opacity="{n(.18 if dim else .95)}"/>')
            num_txt = js_str(canon_num(p, b['o'])) if rel not in ('new', 'unk') else ''
            ring = (f'<circle class="ring" cx="{x}" cy="{n(yF)}" r="{n(it["r"] + 5)}" fill="none" '
                    f'stroke="{col("ink") if on or lk else "transparent"}" stroke-width="2"/>'
                    f'<circle cx="{x}" cy="{n(yF)}" r="{n(it["r"] + 6)}" fill="transparent"/>')
            detail = e.get('weight') == 'detail'
            fs = 10 if detail else 13
            if rel == 'new':
                d = it['r'] + 2
                shape = (f'<path d="M{x} {n(yF - d)} L{n(it["x"] + d)} {n(yF)} L{x} {n(yF + d)} '
                         f'L{n(it["x"] - d)} {n(yF)} Z" fill="{col("ink")}" stroke="{col("bg")}" stroke-width="2"/>'
                         f'<text x="{x}" y="{n(yF + (4 if detail else 5))}" text-anchor="middle" '
                         f'font-size="{12 if detail else 15}" font-weight="800" fill="{col("bg")}">+</text>')
            elif rel == 'unk':
                shape = (f'<circle cx="{x}" cy="{n(yF)}" r="{n(it["r"])}" fill="{col("om")}" stroke="{col("bg")}" '
                         f'stroke-width="2"/>')
            else:
                fill_k = REL[rel]['c']
                shape = (f'<circle cx="{x}" cy="{n(yF)}" r="{n(it["r"])}" fill="{col(fill_k)}" stroke="{col("bg")}" '
                         f'stroke-width="2"/><text x="{x}" y="{n(yF + fs * .35)}" text-anchor="middle" '
                         f'font-size="{fs}" font-weight="800" fill="{col(_ON_COLOUR[fill_k])}">{num_txt}</text>')
            tail = 'New in fic' if rel == 'new' else '' if rel == 'unk' else REL[rel]['verb'] + ' canon beat ' + num_txt
            aria = f'{js_str(f.get("title", UNDEF))} beat: {js_str(e.get("title", UNDEF))}. {tail}'
            stations.append(f'<g class="st" data-k="f|{esc(f["id"])}|{esc(e["id"])}" tabindex="{-1 if exp else 0}" '
                            f'role="button" aria-label="{esc(aria)}" opacity="{n(op)}">{ring}{shape}</g>')
            if fic_labels or (rel == 'new' and e.get('weight') == 'major' and not narrow):
                candidates.append((it, rel, op))
        lrows: list[list[tuple[float, float]]] = [[], []] if fic_labels else [[]]
        for it, rel, op in sorted(candidates, key=lambda t: (t[1] != 'new', -_tier(t[0]['e']), t[0]['x'])):
            tier = _tier(it['e'])
            size = 12 if fic_labels else 13
            wt = 600 if tier == 3 or rel == 'new' else 400
            txt = fit_text(tw, it['e'].get('title'), lbl_w * .9 if fic_labels else 140, size, wt)
            if not txt:
                continue
            w = tw(txt, size, wt) + 10
            c = clamp(it['x'], x0 + w / 2 - 20, W - w / 2 - 2)
            ri = _free_row(lrows, c, w)
            if ri < 0:
                continue
            lrows[ri].append((c - w / 2, c + w / 2))
            y = yF + 31 + ri * 16 if fic_labels else yF + it['r'] + 17
            labels.append(f'<text x="{n(c)}" y="{n(y)}" text-anchor="middle" font-size="{size}" font-weight="{wt}" '
                          f'fill="{col("ink" if rel == "new" or tier == 3 else "mut")}" opacity="{n(op)}"{halo}>'
                          f'{esc(txt)}</text>')
        out += conns + stations + labels

    if exp:
        out += _legend(tw, W, H, thr, hidden)
    out.append('</svg>')
    hw = L - 6
    head_svg = '' if exp else (
        f'<svg width="{n(hw)}" height="{n(H)}" viewBox="0 0 {n(hw)} {n(H)}" font-family="{FONT}" aria-hidden="true">'
        f'<rect width="{n(hw)}" height="{n(H)}" fill="{col("bg")}"/><line x1="{n(hw - .5)}" y1="0" x2="{n(hw - .5)}" '
        f'y2="{n(H)}" stroke="{col("line")}"/>{"".join(heads)}</svg>')
    return {'svg': ''.join(out), 'W': W, 'H': H, 'heads': head_svg, 'geo': {'L': L, 'plotW': x1 - x0},
            'hidden': hidden, 'thr': thr}


def _legend(tw: Measure, W: float, H: float, thr: int, hidden: int) -> list[str]:
    """The export's legend row: symbol, label, and on the right the zoom level and the number of beats not drawn."""
    n = js_num
    ly = H - 26
    lx = 24
    ink, mut, om = PAL_EXP['ink'], PAL_EXP['mut'], PAL_EXP['om']
    symbols: list[tuple[Callable[[float], str], str]] = [
        (lambda x: f'<circle cx="{n(x + 10)}" cy="{n(ly)}" r="8" fill="{PAL_EXP["same"]}"/>', 'Same beat'),
        (lambda x: f'<circle cx="{n(x + 10)}" cy="{n(ly)}" r="8" fill="{PAL_EXP["alt"]}"/>', 'Altered (dashed link)'),
        (lambda x: f'<circle cx="{n(x + 10)}" cy="{n(ly)}" r="8" fill="{PAL_EXP["inv"]}"/>', 'Inverted (dotted link)'),
        (lambda x: f'<path d="M{n(x + 10)} {n(ly - 9)} L{n(x + 19)} {n(ly)} L{n(x + 10)} {n(ly + 9)} L{n(x + 1)} '
                   f'{n(ly)} Z" fill="{ink}"/>', 'New in fic'),
        (lambda x: f'<circle cx="{n(x + 10)}" cy="{n(ly)}" r="6" fill="#fff" stroke="{om}" stroke-width="2" '
                   f'stroke-dasharray="3 2.2"/>', 'Dropped canon beat'),
        (lambda x: f'<circle cx="{n(x + 10)}" cy="{n(ly)}" r="8" fill="#fff" stroke="{ink}" stroke-width="3"/>',
         'Numbers = canon beat'),
    ]
    out = []
    for draw, label in symbols:
        out.append(draw(lx))
        out.append(f'<text x="{n(lx + 30)}" y="{n(ly + 5)}" font-size="13" fill="{mut}">{label}</text>')
        lx = lx + 30 + tw(label, 13, 400) + 22
    more = f' ({hidden} smaller beats not shown)' if hidden else ''
    out.append(f'<text x="{n(W - 24)}" y="{n(ly + 5)}" text-anchor="end" font-size="13" fill="{mut}">'
               f'{LVL[thr]}{more}</text>')
    return out


def export_zoom(z: object) -> float:
    """The zoom an export is drawn at: a number clamped to [0.5, 12]; anything else (or NaN) gives 1."""
    if isinstance(z, bool) or not isinstance(z, (int, float)) or z != z:
        return 1
    return clamp(z, ZMIN, ZMAX)


def export_svg(p: dict, tw: Measure | None = None, zoom: float = 1, fic: str | None = None) -> dict:
    """The page's exportSvg (mapSVG(true, 1280)) for the stored project: map_svg's dict, with lone surrogates in the
    svg text replaced by U+FFFD as a browser writes them to a file. `fic` defaults to the first fanfic."""
    if fic is None:
        fic = next((f['id'] for f in fics(p)), None)
    m = map_svg(p, compute_all(p), tw or DEFAULT_MEASURE, True, EXPORT_W, export_zoom(zoom), fic)
    m['svg'] = lone_to_fffd(m['svg'])
    return m
