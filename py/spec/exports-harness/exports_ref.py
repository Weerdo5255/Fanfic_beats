"""Reference Python port of the export builders (index.html lines 3083-3201) for exports.md.

Checked byte for byte against the real JavaScript by test_exports_ref.py (golden-exports.json, made by golden.mjs).
Not the production module: the port may restructure it, but must keep the output.

Covers: slug/baseName (472, 3084), MIME (3085), file names (3194-3199), csvCell (3125), buildCsv (3126-3139),
buildMd (3140-3168), buildHtml (3169-3188, given the SVG), the project file (3199), and the PNG scale rule of
svgToPng (3112-3124). Scores (scoreFic), finding(), verdictFor() and the export SVG come from quickscore_ref.py and
map-harness/map_ref.py.
"""
import json
import math
import os
import re
import sys

_here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_here, '..'))
sys.path.insert(0, os.path.join(_here, '..', 'map-harness'))
from quickscore_ref import compute_all, verdict_for, js_round, js_trim, to_js, from_js   # noqa: E402
from map_ref import js_num, esc, pct, finding, canon_num, orig, fics, export_svg   # noqa: E402

# ------------------------------------------------------------------ JS value -> text

_UNDEF = object()


def tpl(v):
    """`${v}` in a template literal: undefined -> 'undefined', null -> 'null', numbers like JS, strings as is."""
    if v is _UNDEF:
        return 'undefined'
    if v is None:
        return 'null'
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, (int, float)):
        return js_num(v)
    if isinstance(v, list):
        return ','.join(join_item(x) for x in v)
    return v


def join_item(v):
    """Array.prototype.join turns null/undefined elements into ''."""
    return '' if v is None or v is _UNDEF else tpl(v)


def g(d, k):
    """d[k] with JS semantics: a missing key is undefined (prints 'undefined' in a template)."""
    return d[k] if isinstance(d, dict) and k in d else _UNDEF


def jround(v):
    """Math.round(v) for a stored position: null -> 0, undefined -> NaN."""
    if v is _UNDEF:
        return math.nan
    if v is None:
        return 0
    return js_round(v)


def truthy(v):
    return not (v is None or v is _UNDEF or v is False or v == '' or (isinstance(v, (int, float)) and (v == 0 or v != v)))


# ------------------------------------------------------------------ names (472, 3084-3085, 3194-3199)

def slug(s):
    s = tpl(s) if truthy(s) else 'story'
    s = re.sub(r'[^a-z0-9]+', '-', s.lower())
    s = re.sub(r'\A-|-\Z', '', s)   # one leading, one trailing (runs are already collapsed)
    return s[:40] or 'story'


MIME = {'png': 'image/png', 'svg': 'image/svg+xml', 'html': 'text/html', 'md': 'text/markdown', 'csv': 'text/csv',
        'json': 'application/json'}
SUFFIX = {'png': '-beat-map.png', 'svg': '-beat-map.svg', 'html': '-report.html', 'md': '-report.md',
          'csv': '-beat-matrix.csv', 'json': '.json'}


def file_name(P, kind):
    return slug(P.get('name')) + SUFFIX[kind]


def content_type(kind):
    """plainDownload (3088) labels every text Blob '<mime>;charset=utf-8' (the PNG Blob keeps 'image/png')."""
    return MIME[kind] if kind == 'png' else MIME[kind] + ';charset=utf-8'


# ------------------------------------------------------------------ CSV (3125-3139)

_CSV_NEEDS_QUOTES = re.compile('[",\n]')


def csv_cell(v):
    s = '' if v is None or v is _UNDEF else tpl(v)
    return '"' + s.replace('"', '""') + '"' if _CSV_NEEDS_QUOTES.search(s) else s


def _is_new_beat(f, e):
    b = f['al']['beats'].get(e['id'])
    return not b or not truthy(b.get('o')) or b.get('rel') == 'new'


def _find_event(events, eid):
    return next((x for x in events if x['id'] == eid), None)


def build_csv(P, SC):
    o = orig(P)
    if not o or not o.get('an'):
        return 'No analysis yet'
    fs = fics(P)
    rows = []
    head = ['#', 'Canon beat', 'Weight', 'Function', 'Canon position %']
    for f in fs:
        t = tpl(g(f, 'title'))
        head += [f'{t}: relation', f'{t}: position %', f'{t}: beat', f'{t}: note']
    rows.append(head)
    for i, e in enumerate(o['an']['events']):
        row = [i + 1, g(e, 'title'), g(e, 'weight'), g(e, 'fn'), jround(g(e, 'pos'))]
        for f in fs:
            s = SC.get(f['id'])
            if not s:
                row += ['not compared', '', '', '']
                continue
            st = s['status'].get(e['id']) or 'omitted'
            if st == 'omitted':
                row += ['dropped', '', '', f['al']['omitted'].get(e['id']) or '']
                continue
            fe = _find_event(f['an']['events'], s['best'][e['id']])
            b = f['al']['beats'][fe['id']]
            row += [st, jround(g(fe, 'pos')), g(fe, 'title'), b.get('note') or '']
        rows.append(row)
    for f in fs:
        if not SC.get(f['id']):
            continue
        for e in f['an']['events']:
            b = f['al']['beats'].get(e['id'])
            if not b or not truthy(b.get('o')) or b.get('rel') == 'new':
                row = ['', '', '', '', '']
                for h in fs:
                    row += ['new', jround(g(e, 'pos')), g(e, 'title'), g(b, 'note') if b else ''] if h is f else ['', '', '', '']
                rows.append(row)
    rows.append([])
    row = ['', 'Similarity', '', '', '']
    for f in fs:
        row += [pct(SC[f['id']]['overall']) if SC.get(f['id']) else '', '', '', '']
    rows.append(row)
    return '\n'.join(','.join(csv_cell(c) for c in r) for r in rows)


# ------------------------------------------------------------------ Markdown (3140-3168)

REL_LABEL = {'same': 'Same beat', 'altered': 'Altered', 'inverted': 'Inverted', 'new': 'New in fic', 'omitted': 'Dropped'}
CST_LABEL = {'faithful': 'Faithful', 'changed': 'Changed', 'absent': 'Absent', 'new': 'New'}
METHOD = ('Similarity = 40% beats kept (same 1, altered 0.6, inverted 0.3; major beats count double, small details half) '
          '+ 10% order preserved + 20% motivation match + 15% character match + 15% (1 − share of invented beats).')


def jl(lst, sep):
    """arr.join(sep)."""
    return sep.join(join_item(x) for x in lst)


def build_md(P, SC, date_text):
    o = orig(P)
    fs = fics(P)
    L = []
    L += [f'# {tpl(g(P, "name"))}', '', f'Beat comparison exported {date_text} from Canon Beat Mapper.', '',
          f'**Finding:** {finding(P, SC)}', '']
    if not o or not o.get('an'):
        return '\n'.join(join_item(x) for x in L)
    an = o['an']
    L += ['## Scores', '', '| Fanfic | Similarity | Same | Altered | Inverted | Dropped | New | Order | Motives | Characters | First departure |',
          '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|']
    for f in fs:
        s = SC.get(f['id'])
        t = tpl(g(f, 'title'))
        if s:
            c = s['counts']
            dep = f'{canon_num(P, s["div"]["id"])}. {tpl(g(s["div"], "title"))}' if s.get('div') else 'none'
            L.append(f'| {t} | {pct(s["overall"])} | {c["same"]} | {c["altered"]} | {c["inverted"]} | {c["omitted"]} | {c["new"]} | '
                     f'{pct(s["order"])} | {pct(s["motives"])} | {pct(s["chars"])} | {dep} |')
        else:
            L.append(f'| {t} | not compared | | | | | | | | | |')
    au = g(o, 'author')
    L += ['', f'## Original: {tpl(g(o, "title"))}{f" ({tpl(au)})" if truthy(au) else ""}', '']
    if truthy(g(an, 'logline')):
        L += [f'*{tpl(an["logline"])}*', '']
    L += [g(an, 'summary'), '', f'Themes: {jl(an["themes"], ", ")}', '', '### Beats', '']
    for i, e in enumerate(an['events']):
        L.append(f'{i + 1}. **{tpl(g(e, "title"))}** ({tpl(g(e, "weight"))}, {tpl(g(e, "fn"))}, {js_num(jround(g(e, "pos")))}%): {tpl(g(e, "summary"))}')
    L += ['', '### Characters', '']
    for c in an['chars']:
        L.append(f'- **{tpl(g(c, "name"))}** ({tpl(g(c, "role"))}): {jl(c["traits"], ", ")}. Wants {jl(c["motives"], "; ") or "n/a"}.')
    for f in fs:
        s = SC.get(f['id'])
        au = g(f, 'author')
        L += ['', f'## Fanfic: {tpl(g(f, "title"))}{f" by {tpl(au)}" if truthy(au) else ""}', '']
        if not s:
            L.append('Not compared with the original yet.')
            continue
        al = f['al']
        L += [f'**{pct(s["overall"])} similar.** {verdict_for(f, s)}', '']
        if truthy(g(al, 'divergence')):
            L += [f'**Where it departs:** {tpl(al["divergence"])}', '']
        L += ['| # | Canon beat | In this fic | Relation | Note |', '|---:|---|---|---|---|']
        for i, e in enumerate(an['events']):
            st = s['status'].get(e['id']) or 'omitted'
            fe = _find_event(f['an']['events'], s['best'].get(e['id'])) if st != 'omitted' else None
            note = g(al['beats'][fe['id']], 'note') if fe else g(al['omitted'], e['id'])
            note = note if truthy(note) else ''
            cell = f'{tpl(g(fe, "title"))} ({js_num(jround(g(fe, "pos")))}%)' if fe else '—'
            L.append(f'| {i + 1} | {tpl(g(e, "title"))} | {cell} | {REL_LABEL[st]} | {tpl(note).replace("|", "/")} |')
        nb = [e for e in f['an']['events'] if _is_new_beat(f, e)]
        if nb:
            L += ['', '**Beats the fic adds:**', '']
            for e in nb:
                L.append(f'- {tpl(g(e, "title"))} ({js_num(jround(g(e, "pos")))}%): {tpl(g(e, "summary"))}')
        L += ['', '**Characters:**', '']
        for a in al['chars']:
            oc = next((c for c in an['chars'] if c['id'] == a.get('o')), None) if truthy(a.get('o')) else None
            fc = next((c for c in f['an']['chars'] if c['id'] == a.get('f')), None) if truthy(a.get('f')) else None
            name = tpl(g(oc, 'name')) if oc else '(new)'
            ren = f' → {tpl(g(fc, "name"))}' if fc and (not oc or g(fc, 'name') != g(oc, 'name')) else ''
            sims = f' (motives {pct(a.get("motiveSim"))}, traits {pct(a.get("traitSim"))})' if truthy(a.get('o')) and truthy(a.get('f')) else ''
            note = '. ' + tpl(a['note']) if truthy(g(a, 'note')) else ''
            L.append(f'- {name}{ren}: {CST_LABEL[a["status"]]}{sims}{note}')
        th = al['themes']
        L += ['', f'Themes kept: {jl(th["shared"], ", ") or "none"}. Dropped: {jl(th["dropped"], ", ") or "none"}. Added: {jl(th["added"], ", ") or "none"}.']
    L += ['', '## Method', '', METHOD]
    return '\n'.join(join_item(x) for x in L)


# ------------------------------------------------------------------ HTML (3169-3188)

# JS '.' matches anything except \n \r    ; Python '.' only excludes \n.
_DOT = '[^\n\r  ]'
_STRONG = re.compile(r'\*\*(' + _DOT + r'+?)\*\*')
_EM = re.compile(r'\*(' + _DOT + r'+?)\*')
_SEP = re.compile(r'\|[-:|]+\|')
_OL = re.compile(r'(\d+)\. (' + _DOT + r'*)')
_UL = re.compile(r'- (' + _DOT + r'*)')

HTML_HEAD = ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, '
             'initial-scale=1"><title>{title}</title><style>body{{font:16px/1.55 Overpass,Arial,sans-serif;color:#121418;'
             'max-width:1100px;margin:32px auto;padding:0 20px}}h1{{font-size:34px;line-height:1.1}}h2{{margin-top:36px;'
             'border-top:2px solid #121418;padding-top:12px}}figure{{margin:20px 0;overflow-x:auto}}figure svg{{display:block;'
             'max-width:{mw};height:auto}}table{{border-collapse:collapse;width:100%;font-size:14px;margin:10px 0}}th,td{{'
             'border-bottom:1px solid #e4e6ea;padding:6px 8px;text-align:left;vertical-align:top}}th{{color:#5a606a}}'
             '@media print{{h2{{break-before:auto}}figure{{break-inside:avoid}}figure svg{{max-width:100%}}}}</style></head>'
             '<body>{body}</body></html>')


def inline(s):
    s = esc(s)
    s = _STRONG.sub(r'<strong>\1</strong>', s)
    return _EM.sub(r'<em>\1</em>', s)


def md_to_html_body(md, svg):
    out = []
    in_table = False
    in_list = ''

    def close():
        nonlocal in_table, in_list
        if in_table:
            out.append('</table>')
            in_table = False
        if in_list:
            out.append(f'</{in_list}>')
            in_list = ''
    for ln in md.split('\n'):
        if ln.startswith('|'):
            if _SEP.fullmatch(ln):
                continue
            cells = [js_trim(c) for c in from_js(to_js(ln)[1:-1]).split('|')]   # slice(1, -1) on UTF-16 units: may split an emoji
            if not in_table:
                close()
                out.append('<table>')
                in_table = True
                out.append('<tr>' + ''.join(f'<th>{inline(c)}</th>' for c in cells) + '</tr>')
            else:
                out.append('<tr>' + ''.join(f'<td>{inline(c)}</td>' for c in cells) + '</tr>')
            continue
        li = _OL.fullmatch(ln)
        ul = _UL.fullmatch(ln)
        if li:
            if in_list != 'ol':
                close()
                out.append('<ol>')
                in_list = 'ol'
            out.append(f'<li>{inline(li.group(2))}</li>')
            continue
        if ul:
            if in_list != 'ul':
                close()
                out.append('<ul>')
                in_list = 'ul'
            out.append(f'<li>{inline(ul.group(1))}</li>')
            continue
        close()
        if ln.startswith('# '):
            out.append(f'<h1>{inline(ln[2:])}</h1>')
            continue
        if ln.startswith('## Scores'):
            out.append(f'<figure>{svg}</figure><h2>Scores</h2>')
            continue
        if ln.startswith('## '):
            out.append(f'<h2>{inline(ln[3:])}</h2>')
            continue
        if ln.startswith('### '):
            out.append(f'<h3>{inline(ln[4:])}</h3>')
            continue
        if js_trim(ln):
            out.append(f'<p>{inline(ln)}</p>')
    close()
    return '\n'.join(out)


def build_html(P, md, svg, W):
    return HTML_HEAD.format(title=esc(g(P, 'name')) if g(P, 'name') is not _UNDEF else '', mw='none' if W > 1280 else '100%',
                            body=md_to_html_body(md, svg))


# ------------------------------------------------------------------ project file (3199)

def _jsonable(v):
    """Integral floats print as integers in JSON.stringify; NaN/Infinity become null."""
    if isinstance(v, float):
        if v != v or v in (math.inf, -math.inf):
            return None
        if v.is_integer():
            return int(v)
        return v
    if isinstance(v, dict):
        return {k: _jsonable(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_jsonable(x) for x in v]
    return v


def story_body(s):
    """storyBody(s, true) (808-812): fixed key order, defaults for missing fields."""
    return {'id': s.get('id'), 'role': s.get('role'), 'title': s.get('title'), 'author': s.get('author') or '',
            'engine': s.get('engine') or None, 'model': s.get('model') or None, 'analyzedAt': s.get('analyzedAt') or None,
            'textEdited': s.get('textEdited') or None, 'an': s.get('an') or None, 'al': s.get('al') or None, 'text': s.get('text') or ''}


def serialize(P):
    """serialize(p) (813-815). Story order = JS object key order (see exports.md: integer-like ids first)."""
    return {'id': P.get('id'), 'name': P.get('name'), 'created': P.get('created'), 'updated': P.get('updated'),
            'originalId': P.get('originalId'), 'ficIds': list(P['ficIds']), 'hidden': list(P.get('hidden') or []),
            'stories': {s['id']: story_body(s) for s in js_key_order(P['stories']).values()}}


_ARRAY_INDEX = re.compile(r'0|[1-9][0-9]*')


def js_key_order(d):
    """Own-key order of a JS object: array-index keys (canonical integers < 2**32 - 1) ascending, then the rest in insertion order."""
    idx = sorted((k for k in d if _ARRAY_INDEX.fullmatch(k) and int(k) < 2 ** 32 - 1), key=int)
    return {**{k: d[k] for k in idx}, **{k: v for k, v in d.items() if k not in set(idx)}}


_LONE = re.compile('[\ud800-\udfff]')   # json.loads joins valid escaped pairs, so any surrogate left is lone


def project_file(P, exported):
    obj = {'format': 'canon-beat-mapper', 'version': 1, 'exported': exported, 'project': serialize(P)}
    s = json.dumps(_jsonable(obj), indent=1, ensure_ascii=False)
    return _LONE.sub(lambda m: '\\u%04x' % ord(m.group()), s)   # JSON.stringify writes lone surrogates as \udxxx


def encode_text(s):
    """Bytes of a text export as a browser Blob writes them: UTF-8, lone surrogates replaced by U+FFFD."""
    return _LONE.sub('\ufffd', s).encode('utf-8')


# ------------------------------------------------------------------ PNG size (3112-3124)

def png_scale(w, h, max_area=1.2e8):
    """Scale factor svgToPng uses with the first (desktop) canvas limit; the PNG is round(w*k) x round(h*k)."""
    return max(.25, min(2, 16000 / w, math.sqrt(max_area / (w * h))))


# ------------------------------------------------------------------ all files

def build_all(P, tw, zoom=1, fic=None, date_text='', exported=''):
    SC = compute_all(P)
    r = {'csv': build_csv(P, SC), 'md': build_md(P, SC, date_text)}
    s = export_svg(P, tw, zoom, fic)
    r.update(svg=s['svg'], W=s['W'], H=s['H'])
    r['html'] = build_html(P, r['md'], s['svg'], s['W'])
    r['json'] = project_file(P, exported)
    return r
