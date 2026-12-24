"""The export files: beat matrix (CSV), report (Markdown and HTML), beat map (SVG), project file (JSON) and the
comparison report (HTML, or a ZIP bundle; REPORT.md).

Ports the page's buildCsv, buildMd, buildHtml and doExport. The text of every file equals what fix3 writes for the
same project, zoom, fanfic and date text; the HTML report also carries the print figure of P23 when the map is zoomed.
The comparison report is new in the port: it is built by the report package.
"""
from __future__ import annotations

import datetime
import re
from typing import Any

from .errors import ApiError
from .jscompat import UNDEF, esc, from_js, js_json, js_num, js_round, js_str, js_trim, js_truthy, lone_to_fffd, slug, \
    to_js
from .mapsvg import EXPORT_W, export_zoom, finding, map_svg, pct
from .model import CST, REL, fics, orig
from .normalize import serialize
from .report import build_report_html, build_report_zip
from .scoring import canon_num, compute_all, verdict_for
from .textmeasure import DEFAULT_MEASURE, Measure

MIME = {'svg': 'image/svg+xml', 'html': 'text/html', 'md': 'text/markdown', 'csv': 'text/csv',
        'json': 'application/json', 'report': 'text/html', 'reportzip': 'application/zip'}
SUFFIX = {'svg': '-beat-map.svg', 'html': '-report.html', 'md': '-report.md', 'csv': '-beat-matrix.csv',
          'json': '.json', 'report': '-comparison-report.html', 'reportzip': '-comparison-report.zip'}
MONTH = ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
         'November', 'December')
METHOD = ('Similarity = 40% beats kept (same 1, altered 0.6, inverted 0.3; major beats count double, small details '
          'half) + 10% order preserved + 20% motivation match + 15% character match + 15% (1 \u2212 share of invented '
          'beats).')


def file_name(p: dict, kind: str) -> str:
    """The download name of an export: the project name's slug plus the kind's suffix."""
    return slug(p.get('name')) + SUFFIX[kind]


def local_date_text(d: datetime.date | None = None) -> str:
    """The date line of a report written from the command line: '8 December 2026' (today by default)."""
    d = d or datetime.date.today()
    return f'{d.day} {MONTH[d.month - 1]} {d.year}'


# ---------------------------------------------------------------- JS value helpers

def _get(d: Any, k: str) -> Any:
    """d[k] the JavaScript way: a missing key (or a missing object) is undefined."""
    return d[k] if isinstance(d, dict) and k in d else UNDEF


def _or(v: Any, default: Any) -> Any:
    """v || default."""
    return v if js_truthy(v) else default


def _item(v: Any) -> str:
    """An array element as Array.prototype.join writes it: null and undefined give ''."""
    return '' if v is None or v is UNDEF else js_str(v)


def _join(xs: list, sep: str) -> str:
    return sep.join(_item(x) for x in xs)


def _round(v: Any) -> float:
    """Math.round of a stored position: undefined gives NaN, null gives 0."""
    if v is UNDEF:
        return float('nan')
    return js_round(v or 0)


def _find(items: list[dict], id_: Any) -> dict | None:
    return next((x for x in items if x.get('id') == id_), None)


def _adds(f: dict, e: dict) -> bool:
    """Whether a fanfic beat counts as one the fic adds: no alignment entry, no canon beat, or marked new."""
    b = f['al']['beats'].get(e['id'])
    return not b or not js_truthy(b.get('o')) or b.get('rel') == 'new'


def _analysed(p: dict) -> bool:
    o = orig(p)
    return bool(o) and js_truthy(o.get('an'))


# ---------------------------------------------------------------- CSV

_CSV_QUOTE = re.compile('[",\n]')


def csv_cell(v: Any) -> str:
    """One CSV cell: quoted (with doubled quotes) when it holds a quote, a comma or a line feed."""
    s = _item(v)
    return '"' + s.replace('"', '""') + '"' if _CSV_QUOTE.search(s) else s


def build_csv(p: dict, sc: dict) -> str:
    """The beat matrix: one row per canon beat with each fanfic's match, then the beats each fic adds, then the
    similarity row."""
    if not _analysed(p):
        return 'No analysis yet'
    o = orig(p)
    fs = fics(p)
    head: list[Any] = ['#', 'Canon beat', 'Weight', 'Function', 'Canon position %']
    for f in fs:
        t = js_str(_get(f, 'title'))
        head += [f'{t}: relation', f'{t}: position %', f'{t}: beat', f'{t}: note']
    rows = [head]
    for i, e in enumerate(o['an']['events']):
        row = [i + 1, _get(e, 'title'), _get(e, 'weight'), _get(e, 'fn'), _round(_get(e, 'pos'))]
        for f in fs:
            s = sc.get(f['id'])
            if not s:
                row += ['not compared', '', '', '']
                continue
            st = _or(s['status'].get(e['id']), 'omitted')
            if st == 'omitted':
                row += ['dropped', '', '', _or(f['al']['omitted'].get(e['id']), '')]
                continue
            fe = _find(f['an']['events'], s['best'].get(e['id']))
            b = f['al']['beats'][fe['id']]
            row += [st, _round(_get(fe, 'pos')), _get(fe, 'title'), _or(b.get('note'), '')]
        rows.append(row)
    for f in fs:
        if not sc.get(f['id']):
            continue
        for e in f['an']['events']:
            if not _adds(f, e):
                continue
            b = f['al']['beats'].get(e['id'])
            row = ['', '', '', '', '']
            for h in fs:
                row += ['new', _round(_get(e, 'pos')), _get(e, 'title'), _get(b, 'note') if b else ''] if h is f \
                    else ['', '', '', '']
            rows.append(row)
    rows.append([])
    row = ['', 'Similarity', '', '', '']
    for f in fs:
        s = sc.get(f['id'])
        row += [pct(s['overall']) if s else '', '', '', '']
    rows.append(row)
    return '\n'.join(','.join(csv_cell(c) for c in r) for r in rows)


# ---------------------------------------------------------------- Markdown

def build_md(p: dict, sc: dict, date_text: str) -> str:
    """The Markdown report: finding, score table, the original's beats and characters, then one section per fanfic."""
    o = orig(p)
    fs = fics(p)
    lines: list[Any] = [f'# {js_str(_get(p, "name"))}', '',
                        f'Beat comparison exported {date_text} from Canon Beat Mapper.', '',
                        f'**Finding:** {finding(p, sc)}', '']
    if not _analysed(p):
        return _join(lines, '\n')
    an = o['an']
    lines += ['## Scores', '',
              '| Fanfic | Similarity | Same | Altered | Inverted | Dropped | New | Order | Motives | Characters | '
              'First departure |',
              '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|']
    for f in fs:
        s = sc.get(f['id'])
        t = js_str(_get(f, 'title'))
        if not s:
            lines.append(f'| {t} | not compared | | | | | | | | | |')
            continue
        c = s['counts']
        div = s.get('div')
        dep = f'{canon_num(p, div["id"])}. {js_str(_get(div, "title"))}' if div else 'none'
        lines.append(f'| {t} | {pct(s["overall"])} | {js_num(c["same"])} | {js_num(c["altered"])} | '
                     f'{js_num(c["inverted"])} | {js_num(c["omitted"])} | {js_num(c["new"])} | {pct(s["order"])} | '
                     f'{pct(s["motives"])} | {pct(s["chars"])} | {dep} |')
    au = _get(o, 'author')
    by = f' ({js_str(au)})' if js_truthy(au) else ''
    lines += ['', f'## Original: {js_str(_get(o, "title"))}{by}', '']
    if js_truthy(_get(an, 'logline')):
        lines += [f'*{js_str(an["logline"])}*', '']
    lines += [_get(an, 'summary'), '', f'Themes: {_join(an["themes"], ", ")}', '', '### Beats', '']
    for i, e in enumerate(an['events']):
        lines.append(f'{i + 1}. **{js_str(_get(e, "title"))}** ({js_str(_get(e, "weight"))}, '
                     f'{js_str(_get(e, "fn"))}, {js_num(_round(_get(e, "pos")))}%): {js_str(_get(e, "summary"))}')
    lines += ['', '### Characters', '']
    for c in an['chars']:
        lines.append(f'- **{js_str(_get(c, "name"))}** ({js_str(_get(c, "role"))}): {_join(c["traits"], ", ")}. '
                     f'Wants {_join(c["motives"], "; ") or "n/a"}.')
    for f in fs:
        lines += _md_fic(p, an, f, sc.get(f['id']))
    lines += ['', '## Method', '', METHOD]
    return _join(lines, '\n')


def _md_fic(p: dict, an: dict, f: dict, s: dict | None) -> list[str]:
    """The report section of one fanfic."""
    au = _get(f, 'author')
    by = f' by {js_str(au)}' if js_truthy(au) else ''
    lines = ['', f'## Fanfic: {js_str(_get(f, "title"))}{by}', '']
    if not s:
        return lines + ['Not compared with the original yet.']
    al = f['al']
    lines += [f'**{pct(s["overall"])} similar.** {verdict_for(f, s)}', '']
    if js_truthy(_get(al, 'divergence')):
        lines += [f'**Where it departs:** {js_str(al["divergence"])}', '']
    lines += ['| # | Canon beat | In this fic | Relation | Note |', '|---:|---|---|---|---|']
    for i, e in enumerate(an['events']):
        st = _or(s['status'].get(e['id']), 'omitted')
        fe = _find(f['an']['events'], s['best'].get(e['id'])) if st != 'omitted' else None
        note = _get(al['beats'][fe['id']], 'note') if fe else _get(al['omitted'], e['id'])
        note = js_str(note).replace('|', '/') if js_truthy(note) else ''
        cell = f'{js_str(_get(fe, "title"))} ({js_num(_round(_get(fe, "pos")))}%)' if fe else '\u2014'
        lines.append(f'| {i + 1} | {js_str(_get(e, "title"))} | {cell} | {REL[st]["label"]} | {note} |')
    new_beats = [e for e in f['an']['events'] if _adds(f, e)]
    if new_beats:
        lines += ['', '**Beats the fic adds:**', '']
        lines += [f'- {js_str(_get(e, "title"))} ({js_num(_round(_get(e, "pos")))}%): {js_str(_get(e, "summary"))}'
                  for e in new_beats]
    lines += ['', '**Characters:**', '']
    for a in al['chars']:
        oc = _find(an['chars'], a['o']) if js_truthy(a.get('o')) else None
        fc = _find(f['an']['chars'], a['f']) if js_truthy(a.get('f')) else None
        name = js_str(_get(oc, 'name')) if oc else '(new)'
        renamed = f' \u2192 {js_str(_get(fc, "name"))}' if fc and (not oc or _get(fc, 'name') != _get(oc, 'name')) \
            else ''
        sims = f' (motives {pct(a.get("motiveSim"))}, traits {pct(a.get("traitSim"))})' \
            if js_truthy(a.get('o')) and js_truthy(a.get('f')) else ''
        note = '. ' + js_str(a['note']) if js_truthy(a.get('note')) else ''
        lines.append(f'- {name}{renamed}: {CST[a["status"]][1]}{sims}{note}')
    kept, dropped, added = (_join(al['themes'][k], ', ') or 'none' for k in ('shared', 'dropped', 'added'))
    return lines + ['', f'Themes kept: {kept}. Dropped: {dropped}. Added: {added}.']


# ---------------------------------------------------------------- HTML

_LINE = '[^\n\r\u2028\u2029]'   # JavaScript's '.'
_STRONG = re.compile(rf'\*\*({_LINE}+?)\*\*')
_EM = re.compile(rf'\*({_LINE}+?)\*')
_TABLE_RULE = re.compile(r'\|[-:|]+\|')
_OL = re.compile(rf'([0-9]+)\. ({_LINE}*)')
_UL = re.compile(rf'- ({_LINE}*)')

_STYLE = ('body{font:16px/1.55 Overpass,Arial,sans-serif;color:#121418;max-width:1100px;margin:32px auto;'
          'padding:0 20px}h1{font-size:34px;line-height:1.1}h2{margin-top:36px;border-top:2px solid #121418;'
          'padding-top:12px}figure{margin:20px 0;overflow-x:auto}figure svg{display:block;max-width:%s;height:auto}'
          'table{border-collapse:collapse;width:100%%;font-size:14px;margin:10px 0}th,td{border-bottom:1px solid '
          '#e4e6ea;padding:6px 8px;text-align:left;vertical-align:top}th{color:#5a606a}%s@media print{h2{'
          'break-before:auto}figure{break-inside:avoid}figure svg{max-width:100%%}%s}')


def _inline(s: str) -> str:
    """A Markdown line's text as HTML: escaped, with **strong** and *em*."""
    return _EM.sub(r'<em>\1</em>', _STRONG.sub(r'<strong>\1</strong>', esc(s)))


def md_to_html_body(md: str, figure_html: str) -> str:
    """The report's HTML body from its Markdown (the page's small converter: headings, tables, lists, paragraphs).
    The `## Scores` line becomes `figure_html` followed by the Scores heading."""
    out: list[str] = []
    in_table = False
    in_list = ''

    def close() -> None:
        nonlocal in_table, in_list
        if in_table:
            out.append('</table>')
            in_table = False
        if in_list:
            out.append(f'</{in_list}>')
            in_list = ''

    def list_item(tag: str, text: str) -> None:
        nonlocal in_list
        if in_list != tag:
            close()
            out.append(f'<{tag}>')
            in_list = tag
        out.append(f'<li>{_inline(text)}</li>')

    for ln in md.split('\n'):
        if ln.startswith('|'):
            if _TABLE_RULE.fullmatch(ln):
                continue
            # slice(1, -1) counts UTF-16 units, so a line ending in an emoji keeps half of it
            cells = [js_trim(c) for c in from_js(to_js(ln)[1:-1]).split('|')]
            tag = 'td' if in_table else 'th'
            if not in_table:
                close()
                out.append('<table>')
                in_table = True
            out.append('<tr>' + ''.join(f'<{tag}>{_inline(c)}</{tag}>' for c in cells) + '</tr>')
            continue
        if m := _OL.fullmatch(ln):
            list_item('ol', m.group(2))
            continue
        if m := _UL.fullmatch(ln):
            list_item('ul', m.group(1))
            continue
        close()
        if ln.startswith('# '):
            out.append(f'<h1>{_inline(ln[2:])}</h1>')
        elif ln.startswith('## Scores'):
            out.append(f'{figure_html}<h2>Scores</h2>')
        elif ln.startswith('## '):
            out.append(f'<h2>{_inline(ln[3:])}</h2>')
        elif ln.startswith('### '):
            out.append(f'<h3>{_inline(ln[4:])}</h3>')
        elif js_trim(ln):
            out.append(f'<p>{_inline(ln)}</p>')
    close()
    return '\n'.join(out)


def build_html(p: dict, md: str, svg: str, w: float, print_svg: str = '') -> str:
    """The HTML report: the Markdown report as HTML with the beat map above the scores. `w` is the map's width (a
    map wider than 1280 px keeps its size and scrolls). A non-empty `print_svg` (P23) is printed instead of `svg`."""
    max_w = 'none' if w > EXPORT_W else '100%'
    if print_svg:
        figure = f'<figure class="scr">{svg}</figure><figure class="prt">{print_svg}</figure>'
        style = _STYLE % (max_w, '.prt{display:none}', '.scr{display:none}.prt{display:block}')
    else:
        figure = f'<figure>{svg}</figure>'
        style = _STYLE % (max_w, '', '')
    return ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width, initial-scale=1"><title>{esc(_get(p, "name"))}</title><style>{style}'
            f'</style></head><body>{md_to_html_body(md, figure)}</body></html>')


# ---------------------------------------------------------------- project file and the export route

def project_file(p: dict, exported: str) -> str:
    """The project file (Save file and the json export): the serialized project with its format header."""
    return js_json({'format': 'canon-beat-mapper', 'version': 1, 'exported': exported, 'project': serialize(p)}, 1)


def build_export(p: dict, kind: str, *, zoom: Any = 1, fic: str | None = None, date_text: str, now_iso: str,
                 tw: Measure | None = None) -> tuple[bytes, str, str]:
    """One export of a stored project: (file bytes, Content-Type, file name). Every kind but json needs the original
    analysed (409 not_analysed). `zoom` is clamped as for the map; `fic` (the bold lane) defaults to the first fanfic.
    The comparison report (`report`, `reportzip`) covers every fanfic and beat, so it ignores both.
    Text is written as UTF-8 with lone surrogates replaced by U+FFFD, as a browser writes it to a file."""
    if kind not in MIME:
        raise ApiError(400, 'invalid', 'Unknown export kind.')
    if kind == 'json':
        text = project_file(p, now_iso)
    elif not _analysed(p):
        raise ApiError(409, 'not_analysed', 'Analyse the original first.')
    elif kind == 'reportzip':
        return build_report_zip(p, date_text, tw), MIME[kind], file_name(p, kind)     # binary: no charset
    elif kind == 'report':
        text = build_report_html(p, date_text, tw)
    else:
        sc = compute_all(p)
        if kind == 'csv':
            text = build_csv(p, sc)
        elif kind == 'md':
            text = build_md(p, sc, date_text)
        else:
            tw = tw or DEFAULT_MEASURE
            zoom = export_zoom(zoom)
            if fic is None:
                fic = next((f['id'] for f in fics(p)), None)
            m = map_svg(p, sc, tw, True, EXPORT_W, zoom, fic)
            if kind == 'svg':
                text = m['svg']
            else:
                print_svg = map_svg(p, sc, tw, True, EXPORT_W, 1, fic)['svg'] if m['W'] > EXPORT_W and zoom > 1 else ''
                text = build_html(p, build_md(p, sc, date_text), m['svg'], m['W'], print_svg)
    return lone_to_fffd(text).encode('utf-8'), MIME[kind] + '; charset=utf-8', file_name(p, kind)
