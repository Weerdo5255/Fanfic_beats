"""The comparison report's files (REPORT.md 4): one self-contained HTML file, a Markdown summary and the ZIP bundle
(HTML, Markdown, every graph as a standalone SVG, the numbers as CSV and a README).

Nothing in the HTML loads anything: inline CSS and SVG, no script, no web font. Outputs are deterministic for a given
project, date text and text measure (the ZIP entries carry a fixed timestamp).
"""
from __future__ import annotations

import io
import re
import zipfile
from typing import Any

from ..jscompat import lone_to_fffd
from ..mapsvg import export_svg, pct
from ..textmeasure import Measure
from . import svg as S
from .charts import CHARTS, TITLES, Chart
from .data import bidi_clean, build_report_data, compared_fics
from .summary import Q, fic_summary, is_are, iso, join, overall_summary, pair_summary, plural, pts
from .tables import EMPTY, empty_code, html_value, table_scores, to_csv, to_html

__all__ = ['build_report_html', 'build_report_md', 'build_report_zip', 'REPORT_CSS', 'EMPTY', 'METHOD_PARAS']

MAP_CAPTION = 'The timeline at zoom 1 (major and minor beats).'
SECTIONS = (('s-summary', 'Summary'), ('s-original', 'The original'), ('s-scores', 'Scores'),
            ('s-beats', "What happens to the canon's beats"), ('s-timing', 'Timing and order'),
            ('s-closeness', 'How close the matched beats stay'), ('s-characters', 'Characters'),
            ('s-themes', 'Themes'), ('s-pairs', 'The fanfics compared with each other'),
            ('s-fics', 'Each fanfic in detail'), ('s-map', 'Timeline map'),
            ('s-method', 'How the numbers are worked out'))
SECTION_GRAPHS = {'s-scores': (1,), 's-beats': (2, 3), 's-timing': (4,), 's-closeness': (5,), 's-characters': (6,),
                  's-themes': (7,)}


# Paragraph 1 is exports.METHOD (the existing similarity sentence), copied because exports imports this module;
# tests/test_report_render.py checks that the two stay equal.
METHOD_PARAS = [
    'Similarity = 40% beats kept (same 1, altered 0.6, inverted 0.3; major beats count double, small details half) + '
    '10% order preserved + 20% motivation match + 15% character match + 15% (1 \u2212 share of invented beats).',
    'Keeps means the beat is still there, the same or altered. Turned around means inverted: the beat happens with '
    'the opposite outcome or meaning. Dropped means the fanfic has no match for it. A matched beat is one the '
    'fanfic keeps or turns around.',
    'Fanfics are listed from the closest retelling to the loosest; those not compared come last.',
    'Positions are how far through each story a beat happens, from 0% to 100%. A timing shift is the difference in '
    'points between a fanfic beat and the canon beat it matches.',
    "Out of order: the fewest matched beats that must be set aside for the rest to follow the original's order.",
    'Agreement between two fanfics: each canon beat scores 1 when a fanfic keeps it the same, 0.6 when altered, '
    "0.3 when inverted and 0 when dropped. Agreement is 100% minus the average gap between the two fanfics' "
    'scores, with major beats counting double and small details half.',
    'Disagreement on a canon beat: the average gap between those scores over every pair of compared fanfics.',
    'Beat similarity, character traits and motives are as the comparison judged them. A match set by hand counts '
    'as 60% similar.',
]

REPORT_CSS = (
    f':root{{color-scheme:light dark;{S.LIGHT_VARS_CSS}}}'
    f'@media (prefers-color-scheme:dark){{:root{{{S.DARK_VARS_CSS}}}}}'
    'body{margin:0 auto;max-width:960px;padding:24px 20px 48px;background:var(--bg);color:var(--ink);'
    'font:16px/1.55 Overpass,Arial,Helvetica,sans-serif}'
    'h1{font-size:32px;line-height:1.15;margin:0 0 4px}h2{font-size:22px;margin:40px 0 8px;padding-top:12px;'
    'border-top:2px solid var(--ink)}h3{font-size:18px;margin:24px 0 4px}'
    '.meta,.fnote,figcaption span,.kpi .l{color:var(--mut);font-size:14px}'
    '.kpis{display:flex;flex-wrap:wrap;gap:12px;margin:16px 0}'
    '.kpi{border:1px solid var(--line);border-radius:12px;padding:10px 14px;min-width:140px}'
    '.kpi .v{display:block;font-size:28px;font-weight:800}.stat .v{font-size:48px;font-weight:800;display:block}'
    'figure.chart{margin:16px 0;break-inside:avoid;overflow-x:auto}figcaption b{display:block;font-size:16px}'
    'figure.chart svg{display:block;width:100%;height:auto}'
    '.tw{overflow-x:auto}table{border-collapse:collapse;font-size:13px;margin:8px 0}th,td{padding:4px 8px;'
    'border-bottom:1px solid var(--line);text-align:left;vertical-align:top}th{color:var(--mut);font-weight:600}'
    'td.n{text-align:right;font-variant-numeric:tabular-nums}'
    '.empty{color:var(--mut);font-style:italic}'
    'figure.map{background:#ffffff;border-radius:12px;padding:8px;overflow-x:auto}'
    'figure.map svg{display:block;max-width:none;height:auto}'
    # additions (they change none of the rules above)
    'th.n{text-align:right}figure{margin-left:0;margin-right:0}figcaption{margin-bottom:8px}'
    'figure.map figcaption{color:#5a606a;font-size:14px;margin:4px 8px 0}'
    '.fnote{margin:6px 0 0}ul.sum{padding-left:22px}ul.sum li{margin:6px 0}'
    'details.nums{margin:4px 0 24px}details.nums summary{cursor:pointer;color:var(--mut);font-size:14px}'
    '.stat{margin:16px 0}.stat .l{color:var(--mut);font-size:14px}article.fic p{margin:6px 0}'
    'nav.toc ol{margin:8px 0;padding-left:22px}a{color:var(--same)}'
    # a long word or URL in a name, title or note wraps inside the column instead of widening the page
    'h1,h2,h3,p,li,figcaption,summary,.kpi,.stat{overflow-wrap:anywhere}'
    + S.CHART_CSS
    + f'@media print{{:root{{{S.LIGHT_VARS_CSS}}}@page{{size:A4;margin:14mm}}'
    'body{max-width:none;padding:0}nav.toc{display:none}h2,h3{break-after:avoid}'
    'figure,.kpis,.stat,article.fic{break-inside:avoid}details:not([open]){display:none}'
    'figure.map svg{max-width:100%}a{color:inherit;text-decoration:none}'
    # a printed table cannot scroll: it shrinks and wraps its words to the A4 column instead of losing columns at its
    # edge; one too wide for that (print_class) prints on landscape pages, and if need be breaks inside words
    '.tw{overflow:visible}table{width:100%;font-size:10px}th,td{padding:2px 4px;overflow-wrap:break-word}'
    '.tw.wide{page:wide}.tw.xwide th,.tw.xwide td{overflow-wrap:anywhere}.tw.xwide td.n{overflow-wrap:break-word}}'
    '@page wide{size:A4 landscape;margin:14mm}'
)


def _h(s: Any) -> str:
    return S.text(s)


def _nl_space(s: str) -> str:
    return re.sub('\r\n|\r|\n', ' ', s)


def md(s: str) -> str:
    """Markdown escaping of user text and of sentences built from it (4.3)."""
    s = _nl_space(s).replace('\\', '\\\\')
    return re.sub(r'([`*_~\[\]<>|#])', r'\\\1', s)


# ---------------------------------------------------------------- shared pieces

def _build_parts(d: dict, tw: Measure) -> dict[int, list[Chart]]:
    return {nn: fn(d, tw) for nn, _, fn, _ in CHARTS}


def chart_files(parts: dict[int, list[Chart]]) -> list[tuple[str, Chart]]:
    """(path in the bundle, chart part) for every graph part, in graph order."""
    out = []
    for nn, name, _, _ in CHARTS:
        ps = parts[nn]
        for c in ps:
            suffix = f'-{c.part}' if len(ps) > 1 else ''
            out.append((f'charts/{nn:02d}-{name}{suffix}.svg', c))
    return out


def _map_text(p: dict, tw: Measure) -> str:
    """The timeline map with every lane (2.14), XML-invalid characters cleaned, bidi controls dropped (its header
    sentence quotes fanfic titles too) and the half characters its fitting leaves before a '…' removed."""
    return S.mend_cuts(S.clean(bidi_clean(export_svg({**p, 'hidden': []}, tw, 1, None)['svg'])))


def _not_shown(d: dict) -> str:
    comp = compared_fics(d)
    rest = [F for F in d['fics'] if F['state'] != 'compared']
    if not comp or not rest:
        return ''
    items = ', '.join(f'{Q(F["label"])} ({F["state_label"].lower()})' for F in rest)
    return f'Not shown: {items}.'


def _left_out_note(d: dict) -> str:
    dis, shown = d['disagree'], d['shown_disagree']
    if len(dis) <= shown or shown < 10:
        return ''
    tenth = dis[9]['dn']
    k = sum(1 for x in dis[shown:] if x['dn'] == tenth)
    if not k:
        return ''
    return (f'{plural(k, "more beat")} with {pct(dis[9]["d"])} disagreement {is_are(k)} left out of the graph; the '
            'numbers below list every beat.')


# ---------------------------------------------------------------- HTML

def _figure(c: Chart, notes: list[str]) -> str:
    fn = ''.join(f'<p class="fnote">{_h(x)}</p>' for x in notes if x)
    return (f'<figure class="chart" id="f-{c.cid}"><figcaption><b>{_h(c.title)}</b><span>{_h(c.subtitle)}</span>'
            f'</figcaption>\n{S.wrap(c, False)}{fn}</figure>\n')


# a run of CJK or Hangul characters breaks between any two of them; other text only at spaces
_TOKEN = re.compile('[\u1100-\u11ff\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff\uff00-\uffef]|'
                    '[^\\s\u1100-\u11ff\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff\uff00-\uffef]+')
# printed table widths (4.2): a portrait A4 column is 688 CSS px, a landscape one 1017. Estimates of the whole-word
# width run about 10% over what Chromium lays out, so the limits sit a little above the columns.
PRINT_PORTRAIT = 720
PRINT_LANDSCAPE = 1064


def print_width(tb: Any, tw: Measure) -> float:
    """The estimated width of a table printed at 10px with only whole words: the longest word of each column
    (measured at 12px and scaled to 10, as width() does; CJK and Hangul break between any two characters) plus 9px
    of padding and border, added up."""
    total = 0.0
    for j, h in enumerate(tb.head):
        w = max((S.width(tw, x, 12, 600) for x in _TOKEN.findall(S.clean(h))), default=0)
        for r in tb.rows:
            for x in _TOKEN.findall(S.clean(html_value(r[j], tb.kinds[j]))):
                w = max(w, S.width(tw, x, 12, 400))
        total += w * 10 / 12 + 9
    return total


def print_class(tb: Any, tw: Measure) -> str:
    """The wrapper's print class (4.2): '' when the table fits the portrait column with whole words, ' wide' (it
    prints on landscape pages) when it fits the landscape one, ' wide xwide' (landscape, and it may break inside
    words) when it fits neither. Only open tables (30 rows or fewer) print, so only they are measured."""
    if len(tb.rows) > 30:
        return ''
    w = print_width(tb, tw)
    return '' if w <= PRINT_PORTRAIT else ' wide' if w <= PRINT_LANDSCAPE else ' wide xwide'


def _details(tb: Any, tw: Measure) -> str:
    rows = len(tb.rows)
    op = ' open' if rows <= 30 else ''
    return (f'<details class="nums"{op}><summary>Show the numbers ({plural(rows, "row")})</summary>\n'
            f'<div class="tw{print_class(tb, tw)}">{to_html(tb)}</div></details>\n')


def _graph_html(d: dict, nn: int, parts: dict[int, list[Chart]], not_shown: str, tw: Measure) -> str:
    code = empty_code(d, nn)
    if code:
        return f'<p class="empty">{_h(EMPTY[code])}</p>\n'
    tf = CHARTS[nn - 1][3]
    notes = ([_left_out_note(d)] if nn == 9 else []) + ([not_shown] if nn >= 2 else [])
    return ''.join(_figure(c, notes) for c in parts[nn]) + _details(tf(d), tw)


def _kpis(d: dict) -> str:
    comp = compared_fics(d)
    n, t, N = len(comp), len(d['fics']), d['N']
    tiles = [(str(N), 'Canon beats'), (f'{n} of {t}', 'Fanfics compared')]
    if n >= 1:
        lo, hi = pct(comp[-1]['score']['overall']), pct(comp[0]['score']['overall'])
        tiles.append((lo if lo == hi else f'{lo}\u2013{hi}', 'Similarity'))
    if n >= 2 and N > 0:
        tiles.append((f'{len(d["consensus"]["all_keep"])} of {N}', 'Kept by every fanfic'))
    return ''.join(f'<div class="kpi"><span class="v">{_h(v)}</span><span class="l">{_h(lb)}</span></div>'
                   for v, lb in tiles)


def _ul(lines: list[str]) -> str:
    return '<ul class="sum">' + ''.join(f'<li>{_h(x)}</li>' for x in lines) + '</ul>\n'


def _html(d: dict, date_text: str, tw: Measure, parts: dict[int, list[Chart]], map_text: str) -> str:
    not_shown = _not_shown(d)
    comp = compared_fics(d)
    n = len(comp)
    body: dict[str, str] = {}
    body['s-summary'] = _ul(overall_summary(d))
    o = [f'<p>{_h(Q(d["otitle"]) + (" by " + d["oauthor"] if d["oauthor"] else "") + ".")}</p>']
    if d['logline']:
        o.append(f'<p><em>{_h(d["logline"])}</em></p>')
    if d['osummary']:
        o.append(f'<p>{_h(d["osummary"])}</p>')
    o.append(f'<p>{_h("Themes: " + (join([iso(x) for x in d["othemes"]], 100) or "none") + ".")}</p>')
    chars = ', '.join(f'{iso(c["name"])} ({iso(c["role"])})' if c['role'] else iso(c['name'])
                      for c in d['chars'])
    o.append(f'<p>{_h("Characters: " + (chars or "none") + ".")}</p>')
    body['s-original'] = '\n'.join(o) + '\n'
    for sid, nns in SECTION_GRAPHS.items():
        body[sid] = ''.join(_graph_html(d, nn, parts, not_shown, tw) for nn in nns)
    pairs_html = []
    if n == 2 and d['N'] > 0:
        A, B = comp
        label = f"Beat agreement between {Q(A['label'])} and {Q(B['label'])}"     # no nested quotes: Python 3.10
        pairs_html.append(f'<div class="stat"><span class="v">{_h(pct(d["pairs"][0]["agree"]))}</span><span class="l">'
                          f'{_h(label)}</span></div>\n')
        pairs_html.append(_details(CHARTS[7][3](d), tw))
    else:
        pairs_html.append(_graph_html(d, 8, parts, not_shown, tw))
    pairs_html.append(_graph_html(d, 9, parts, not_shown, tw))
    ps = pair_summary(d)
    if ps:
        pairs_html.append(_ul(ps))
    body['s-pairs'] = ''.join(pairs_html)
    arts = []
    for F in d['fics']:
        fs = fic_summary(d, F['id'])
        meta = (f'by {F["author"]} \u00b7 ' if F['author'] else '') + F['state_label']
        a = [f'<article class="fic"><h3>{_h(F["label"])}</h3><p class="meta">{_h(meta)}</p>']
        if F['state'] == 'compared':
            a.append(f'<p><strong>{_h(fs["headline"])}</strong> {_h(fs["verdict"])}</p>')
            a.append(_ul(fs['lines']).rstrip('\n'))
        else:
            a.append(f'<p>{_h(fs["lines"][0])}</p>')
        a.append('</article>\n')
        arts.append(''.join(a))
    body['s-fics'] = ''.join(arts) or f'<p class="empty">{_h(EMPTY["E0"])}</p>\n'
    body['s-map'] = f'<figure class="map">{map_text}<figcaption>{_h(MAP_CAPTION)}</figcaption></figure>\n'
    body['s-method'] = ''.join(f'<p>{_h(x)}</p>' for x in METHOD_PARAS) + '\n'

    name = _h(d['name'])
    toc = ''.join(f'<li><a href="#{sid}">{_h(title)}</a></li>' for sid, title in SECTIONS)
    sections = ''.join(f'<section id="{sid}"><h2>{_h(title)}</h2>\n{body[sid]}</section>\n' for sid, title in SECTIONS)
    return ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="color-scheme" '
            'content="light dark">\n'
            f'<title>{name} \u2013 comparison report</title><style>{REPORT_CSS}</style></head><body>\n'
            f'<header><h1>{name}</h1><p class="meta">Comparison report, exported {_h(date_text)} from Canon Beat '
            f'Mapper.</p>\n<div class="kpis">{_kpis(d)}</div></header>\n'
            f'<nav class="toc"><h2>Contents</h2><ol>{toc}</ol></nav>\n'
            f'<main>\n{sections}</main>\n'
            '<footer><p>Made with Canon Beat Mapper. Numbers are worked out from the stored analyses and comparisons; '
            'see How the numbers are worked out.</p></footer></body></html>\n')


# ---------------------------------------------------------------- Markdown

def _md(d: dict, date_text: str, parts: dict[int, list[Chart]]) -> str:
    L = [f'# {md(d["name"])}', '', f'Comparison report exported {md(date_text)} from Canon Beat Mapper.', '',
         '## Summary', '']
    L += [f'- {md(s)}' for s in overall_summary(d)]
    L += ['', '## Graphs', '']
    files = [(path, c.title) for path, c in chart_files(parts)] + [('charts/10-timeline-map.svg', 'The timeline map')]
    for i, (path, title) in enumerate(files):
        if i:
            L.append('')
        L.append(f'![{md(title)}]({path})')
    L += ['', '## Scores', '',
          '| Fanfic | Similarity | Beats kept | Order | Motives | Characters | From canon | Timing shift | '
          'First departure |',
          '|---|---:|---:|---:|---:|---:|---:|---:|---|']
    for row in table_scores(d).rows:
        label, _, state = row[:3]
        if row[3] is None:
            L.append(f'| {md(label)} | {md(state)} | | | | | | | |')
        else:
            L.append(f'| {md(label)} | ' + ' | '.join(pct(v) for v in row[3:9])
                     + f' | {pts(row[9])} | {md(row[11])} |')
    ps = pair_summary(d)
    if ps:
        L += ['', '## The fanfics compared with each other', '']
        L += [f'- {md(s)}' for s in ps]
    L += ['', '## Each fanfic']
    for F in d['fics']:
        by = ''
        if F['author'] and not F['label'].endswith(f' (by {F["author"]})'):
            by = f' by {F["author"]}'
        L += ['', f'### {md(F["label"] + by)}', '']
        fs = fic_summary(d, F['id'])
        if F['state'] == 'compared':
            L += [f'**{md(fs["headline"])}** {md(fs["verdict"])}'.rstrip(), '']
            L += [f'- {md(x)}' for x in fs['lines']]
        else:
            L.append(md(fs['lines'][0]))
    L += ['', '## How the numbers are worked out', '']
    for i, x in enumerate(METHOD_PARAS):
        if i:
            L.append('')
        L.append(md(x))
    return '\n'.join(L) + '\n'


# ---------------------------------------------------------------- ZIP

README_HEAD = ('Canon Beat Mapper comparison report\nProject: {name}\nExported {date}.\n\n'
               'report.html  The whole report: graphs, summaries and tables. Open it in a web browser. It needs no '
               'internet\n             connection and prints to PDF.\n'
               'summary.md   The summaries and the score table as Markdown text.\n'
               'charts/      Each graph as an SVG image. In a web browser they follow your light or dark mode. The '
               'timeline map\n             is in light colours only.\n'
               'data/        The numbers behind each graph, as CSV files for spreadsheets. Text cells that start '
               'with\n             = + - or @ have an apostrophe in front so spreadsheets do not run them as '
               'formulas; so does any\n             = + - or @ that follows a semicolon, tab or line break inside a '
               'cell.\n\nFiles:\n')


def _readme(d: dict, date_text: str, entries: list[tuple[str, str]]) -> str:
    head = README_HEAD.format(name=S.clean(_nl_space(d['name'])), date=S.clean(_nl_space(date_text)))
    return head + '\n'.join(f'  {path}  {title}' for path, title in entries)


def _zip_info(path: str) -> zipfile.ZipInfo:
    zi = zipfile.ZipInfo(path, date_time=(1980, 1, 1, 0, 0, 0))
    zi.compress_type = zipfile.ZIP_DEFLATED
    zi.create_system = 3
    zi.external_attr = 0o100644 << 16
    return zi


def _utf8(s: str) -> bytes:
    return lone_to_fffd(s).encode('utf-8')


# ---------------------------------------------------------------- public

def _file_base(p: dict) -> str:
    from ..exports import file_name
    try:
        return file_name(p, 'reportzip')[:-len('.zip')]
    except KeyError:                     # exports.SUFFIX does not know the kind yet
        from ..jscompat import slug
        return slug(p.get('name')) + '-comparison-report'


def build_report_html(p: dict, date_text: str, tw: Measure | None = None) -> str:
    """The comparison report as one self-contained HTML file (text; lone surrogates replaced by U+FFFD)."""
    date_text = bidi_clean(date_text)
    tw = S.cached(tw)
    d = build_report_data(p)
    return lone_to_fffd(_html(d, date_text, tw, _build_parts(d, tw), _map_text(p, tw)))


def build_report_md(p: dict, date_text: str, tw: Measure | None = None) -> str:
    """The summaries and the score table as Markdown (the bundle's summary.md)."""
    date_text = bidi_clean(date_text)
    tw = S.cached(tw)
    d = build_report_data(p)
    return lone_to_fffd(_md(d, date_text, _build_parts(d, tw)))


def build_report_zip(p: dict, date_text: str, tw: Measure | None = None) -> bytes:
    """The report bundle: README.txt, report.html, summary.md, charts/*.svg and data/*.csv under one folder."""
    date_text = bidi_clean(date_text)
    tw = S.cached(tw)
    d = build_report_data(p)
    parts = _build_parts(d, tw)
    map_text = _map_text(p, tw)
    base = _file_base(p)
    files: list[tuple[str, str, str]] = [
        ('report.html', 'The comparison report', _html(d, date_text, tw, parts, map_text)),
        ('summary.md', 'The summaries as Markdown', _md(d, date_text, parts)),
    ]
    files += [(path, c.title, S.wrap(c, True)) for path, c in chart_files(parts)]
    files.append(('charts/10-timeline-map.svg', 'The timeline map', map_text))
    for nn, name, _, tf in CHARTS:
        files.append((f'data/{nn:02d}-{name}.csv', f'Numbers for: {TITLES[nn]}', to_csv(tf(d))))
    readme = _readme(d, date_text, [(path, title) for path, title, _ in files])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path, content in [('README.txt', readme)] + [(path, content) for path, _, content in files]:
            zf.writestr(_zip_info(f'{base}/{path}'), _utf8(content), compress_type=zipfile.ZIP_DEFLATED,
                        compresslevel=6)
    return buf.getvalue()

