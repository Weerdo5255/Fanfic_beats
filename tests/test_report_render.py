"""Comparison report output: report.html, summary.md and the ZIP bundle (REPORT.md 4, test list 8.1 test_render)."""
from __future__ import annotations

import csv
import io
import re
import xml.etree.ElementTree as ET
import zipfile

import pytest

from canon_beat_mapper.jscompat import esc, lone_to_fffd
from canon_beat_mapper.report import build_report_html, build_report_md, build_report_zip
from canon_beat_mapper.report import render as R
from canon_beat_mapper.report import svg as S
from canon_beat_mapper.report import tables as T
from canon_beat_mapper.report.charts import CHARTS
from canon_beat_mapper.report.data import build_report_data
from canon_beat_mapper.textmeasure import DEFAULT_MEASURE
from tests.test_report_projects import (FORMULA_SIGNS, example_project, project_formula_signs, project_none_compared,
                                        project_no_fics, project_special, project_two_compared, project_zero_events)

DATE = '24 December 2026'
SECTIONS = ['s-summary', 's-original', 's-scores', 's-beats', 's-timing', 's-closeness', 's-characters', 's-themes',
            's-pairs', 's-fics', 's-map', 's-method']
BASE = 'romeo-and-juliet-three-fics-compared-comparison-report'
NAMES = ['README.txt', 'report.html', 'summary.md'] + [f'charts/{n}.svg' for n in (
    '01-scores', '02-beat-fates', '03-canon-coverage', '04-timing', '05-closeness', '06-characters', '07-themes',
    '08-agreement', '09-disagreement', '10-timeline-map')] + [f'data/{n}.csv' for n in (
        '01-scores', '02-beat-fates', '03-canon-coverage', '04-timing', '05-closeness', '06-characters', '07-themes',
        '08-agreement', '09-disagreement')]
NASTY_TEXT = '<b>&"\' |*_#~ https://example.com/x?a=1&b=2 line\nbreak'


@pytest.fixture(scope='module')
def html():
    return build_report_html(example_project(), DATE)


@pytest.fixture(scope='module')
def special():
    p = project_special()
    return {'html': build_report_html(p, DATE), 'md': build_report_md(p, DATE), 'zip': build_report_zip(p, DATE)}


def svgs(h):
    return re.findall(r'<svg\b.*?</svg>', h, re.S)


def test_self_contained(html):
    assert html.startswith('<!DOCTYPE html>')
    assert '<script' not in html.lower() and '@import' not in html
    assert set(re.findall(r'\b(?:src|href)="([^"]*)"', html)) <= {f'#{s}' for s in SECTIONS} | {
        x for x in re.findall(r'\bhref="(#[^"]*)"', html)}
    assert all(v.startswith('#') for v in re.findall(r'\b(?:src|href)="([^"]*)"', html))
    assert all(u.startswith('#') for u in re.findall(r'url\(([^)]*)\)', html))
    for needle in ('prefers-color-scheme', '@media print', 'forced-colors'):
        assert needle in html


def test_sections_in_order(html):
    ids = re.findall(r'<section id="([^"]+)">', html)
    assert ids == SECTIONS
    assert '<h2>Summary</h2>' in html and "<h2>What happens to the canon's beats</h2>" in html.replace('&#39;', "'")


def test_ids_unique_and_svgs_parse(html):
    ids = re.findall(r'\bid="([^"]+)"', html)
    assert len(ids) == len(set(ids))
    found = svgs(html)
    assert len(found) == 10                                         # nine graphs and the map
    for s in found:
        ET.fromstring(s)


def test_kpis_and_structure(html):
    tiles = re.findall(r'<div class="kpi"><span class="v">([^<]*)</span><span class="l">([^<]*)</span></div>', html)
    assert tiles == [('24', 'Canon beats'), ('3 of 3', 'Fanfics compared'), ('66%–76%', 'Similarity'),
                     ('8 of 24', 'Kept by every fanfic')]
    assert html.count('<figure class="chart"') == 9
    assert html.count('<details class="nums"') == 9
    assert '<details class="nums"><summary>Show the numbers (49 rows)</summary>' in html     # timing: closed
    assert '<details class="nums" open><summary>Show the numbers (3 rows)</summary>' in html
    assert R.MAP_CAPTION in html
    assert html.count('<article class="fic">') == 3


def test_method_paragraph_matches_exports():
    from canon_beat_mapper import exports
    assert R.METHOD_PARAS[0] == exports.METHOD


def test_two_compared_stat_block():
    h = build_report_html(project_two_compared(), DATE)
    assert re.search(r'<div class="stat"><span class="v">\d+%</span><span class="l">Beat agreement between '
                     r'“Wake Before Dawn” and “Rival Roasters”</span></div>', h)


def test_empty_projects_render():
    for p in (project_no_fics(), project_none_compared(), project_zero_events()):
        h = build_report_html(p, DATE)
        assert re.findall(r'<section id="([^"]+)">', h) == SECTIONS
        for s in svgs(h):
            ET.fromstring(s)
    h = build_report_html(project_none_compared(), DATE)
    assert 'Nothing to show yet: no fanfic has been compared with the original.' in h
    assert 'There are no fanfics in this project yet.' in build_report_html(project_no_fics(), DATE)


# ---------------------------------------------------------------- escaping

def test_special_html(special):
    h = special['html']
    assert '<b>&"' not in h and '\x01' not in h and '\ud800' not in h
    assert '&lt;b&gt;&amp;&quot;&#39;' in h
    for s in svgs(h):
        ET.fromstring(s)
    ids = re.findall(r'\bid="([^"]+)"', h)
    assert len(ids) == len(set(ids))


def test_special_markdown(special):
    m = special['md']
    assert "\ud800" not in m
    assert m.startswith('# Proj \\<b\\>&"\' \\|\\*\\_\\#\\~ https://example.com/x?a=1&b=2 line break ')
    assert R.md('a\\b`c*d_e~f[g]h<i>j|k#l') == 'a\\\\b\\`c\\*d\\_e\\~f\\[g\\]h\\<i\\>j\\|k\\#l'
    assert R.md('one\ntwo\r\nthree\rfour') == 'one two three four'


def test_special_zip(special):
    z = zipfile.ZipFile(io.BytesIO(special['zip']))
    names = z.namelist()
    for name in names:
        data = z.read(name)
        text = data.decode('utf-8')                                 # strict: lone surrogates became U+FFFD
        if name.endswith('.svg'):
            ET.fromstring(text)
        if name.endswith('.csv'):
            assert not text.endswith('\n') and not text.startswith('\ufeff')
    readme = z.read(names[0]).decode()
    head = readme.split('\n')[:3]
    assert head[0] == 'Canon Beat Mapper comparison report'
    assert head[1].startswith('Project: Proj <b>&"\' |*_#~ https://example.com/x?a=1&b=2 line break ')
    assert head[2] == f'Exported {DATE}.'


# ---------------------------------------------------------------- summary.md

def test_summary_md_structure():
    m = build_report_md(example_project(), DATE)
    heads = re.findall(r'^(#{1,3}) (.*)$', m, re.M)
    assert [h for h in heads if h[0] != '###'] == [
        ('#', 'Romeo and Juliet: three fics compared'), ('##', 'Summary'), ('##', 'Graphs'), ('##', 'Scores'),
        ('##', 'The fanfics compared with each other'), ('##', 'Each fanfic'), ('##', 'How the numbers are worked out')]
    assert [h[1] for h in heads if h[0] == '###'] == ['Wake Before Dawn by lark\\_and\\_nightingale',
                                                       "The Nurse's Tale by angelica\\_writes",
                                                       'Rival Roasters by oatmilk\\_quill']
    assert f'Comparison report exported {DATE} from Canon Beat Mapper.' in m
    assert '![How close each fanfic is to the original](charts/01-scores.svg)' in m
    assert '| Fanfic | Similarity | Beats kept | Order | Motives | Characters | From canon | Timing shift | ' \
           'First departure |\n|---|---:|---:|---:|---:|---:|---:|---:|---|' in m
    assert "| Wake Before Dawn | 76% | 67% | 99% | 71% | 72% | 94% | 20 | 21. Romeo's suicide (inverted) |" in m
    assert '**76% similar.**' in m


# ---------------------------------------------------------------- the ZIP

def test_zip_entries_and_properties():
    p = example_project()
    data = build_report_zip(p, DATE)
    z = zipfile.ZipFile(io.BytesIO(data))
    assert z.namelist() == [f'{BASE}/{n}' for n in NAMES]
    for info in z.infolist():
        assert info.date_time == (1980, 1, 1, 0, 0, 0)
        assert info.create_system == 3 and info.external_attr == 0o100644 << 16
        assert info.compress_type == zipfile.ZIP_DEFLATED and not info.is_dir()
    assert z.comment == b''
    assert z.read(f'{BASE}/report.html') == lone_to_fffd(build_report_html(p, DATE)).encode('utf-8')
    d = build_report_data(p)
    parts = [c for _, _, fn, _ in CHARTS for c in fn(d, DEFAULT_MEASURE)]
    for c, name in zip(parts, NAMES[3:12]):
        assert z.read(f'{BASE}/{name}') == S.wrap(c, True).encode('utf-8')
    assert build_report_zip(p, DATE) == data


def test_readme_text():
    z = zipfile.ZipFile(io.BytesIO(build_report_zip(example_project(), DATE)))
    readme = z.read(f'{BASE}/README.txt').decode()
    assert readme.startswith('Canon Beat Mapper comparison report\nProject: Romeo and Juliet: three fics compared\n'
                             f'Exported {DATE}.\n\nreport.html  The whole report:')
    lines = readme.split('\n')
    files = lines[lines.index('Files:') + 1:]
    assert files[0] == '  report.html  The comparison report'
    assert files[1] == '  summary.md  The summaries as Markdown'
    assert files[2] == '  charts/01-scores.svg  How close each fanfic is to the original'
    assert '  charts/10-timeline-map.svg  The timeline map' in files
    assert files[-1] == "  data/09-disagreement.csv  Numbers for: Where the fanfics disagree most"
    assert len(files) == len(NAMES) - 1
    assert '\r' not in readme
    assert ('data/        The numbers behind each graph, as CSV files for spreadsheets. Text cells that start with\n'
            '             = + - or @ have an apostrophe in front so spreadsheets do not run them as formulas; '
            'so does any\n'
            '             = + - or @ that follows a semicolon, tab or line break inside a cell.\n\n'
            'Files:\n') in readme


@pytest.mark.parametrize('sign', FORMULA_SIGNS)
def test_formula_guard_is_for_the_csv_files_only(sign, monkeypatch):
    """The bundle's CSV files guard text cells that start with a formula sign (4.4); report.html, summary.md, the SVGs
    and README.txt show the same texts as they are, so they are the same with the guard switched off."""
    p = project_formula_signs(sign)
    html, md, zdata = build_report_html(p, DATE), build_report_md(p, DATE), build_report_zip(p, DATE)
    monkeypatch.setattr(T, 'formula_guard', lambda s: s)
    assert build_report_html(p, DATE) == html and build_report_md(p, DATE) == md
    plain = zipfile.ZipFile(io.BytesIO(build_report_zip(p, DATE)))
    z = zipfile.ZipFile(io.BytesIO(zdata))
    assert z.namelist() == plain.namelist()
    for name in z.namelist():
        if name.endswith('.csv'):
            assert z.read(name) != plain.read(name), name                      # every table names a fanfic
        else:
            assert z.read(name) == plain.read(name), name
    rows = list(csv.reader(io.StringIO(z.read(f'{BASE}/data/03-canon-coverage.csv').decode(), newline='')))
    assert rows[0][4] == "'" + sign + 'Wake Before Dawn' and rows[1][1] == "'" + sign + 'Street brawl'
    if sign not in '\t\r':                    # (a tab or line break is shown as a space or kept as white space)
        assert esc(sign + 'Wake Before Dawn') in html and esc(sign + 'Street brawl') in html
        assert R.md(sign + 'Wake Before Dawn') in md
    for text in (html, md):
        assert "'" + sign not in text and '&#39;' + esc(sign) not in text


def test_html_is_deterministic():
    assert build_report_html(example_project(), DATE) == build_report_html(example_project(), DATE)


# ---------------------------------------------------------------- fixes of the review

def test_a_bidi_override_in_a_title_reorders_nothing():
    """A stray RIGHT-TO-LEFT OVERRIDE in a title is dropped, so it cannot mirror the rest of a sentence; a title in a
    right-to-left script is isolated (U+2068 … U+2069) inside the sentences that quote it."""
    p = example_project()
    p['stories']['fa']['title'] = 'Wake \u202eBefore Dawn'
    p['stories']['fb']['title'] = 'روميو وجولييت'
    h, m = build_report_html(p, '24 \u202eDecember 2026'), build_report_md(p, DATE)
    z = zipfile.ZipFile(io.BytesIO(build_report_zip(p, DATE)))
    for text in [h, m] + [z.read(n).decode('utf-8') for n in z.namelist()]:
        assert '\u202e' not in text
    assert '“Wake Before Dawn” is the closest retelling' in h
    assert '“\u2068روميو وجولييت\u2069”' in h and '“\u2068روميو وجولييت\u2069”' in m
    assert '<h3>روميو وجولييت</h3>' in h                              # a heading on its own is not isolated
    assert 'exported 24 December 2026 from' in h


def test_css_wraps_long_words_and_shrinks_tables_in_print():
    css = R.REPORT_CSS
    assert 'h1,h2,h3,p,li,figcaption,summary,.kpi,.stat{overflow-wrap:anywhere}' in css
    printed = css[css.rindex('@media print{'):]
    assert ('.tw{overflow:visible}table{width:100%;font-size:10px}th,td{padding:2px 4px;overflow-wrap:break-word}'
            '.tw.wide{page:wide}.tw.xwide th,.tw.xwide td{overflow-wrap:anywhere}'
            '.tw.xwide td.n{overflow-wrap:break-word}}'
            '@page wide{size:A4 landscape;margin:14mm}') in printed


def test_tables_too_wide_for_the_page_print_landscape():
    """A printed table keeps whole words in the portrait column when they fit, else prints on landscape pages, and
    breaks inside words only when even those are too narrow (4.2)."""
    from tests.test_report_projects import make_project, project_long_titles, project_long_tokens

    def classes(h):
        return re.findall(r'<details class="nums"( open)?><summary>[^<]*</summary>\n<div class="tw([^"]*)">', h)

    assert all(c == '' for _, c in classes(build_report_html(example_project(), DATE)))
    got = classes(build_report_html(project_long_titles(), DATE))
    assert sum(c == ' wide' for _, c in got) >= 3                       # twelve fanfic columns
    assert all(c == '' for op, c in got if not op)                      # closed tables do not print
    got = classes(build_report_html(project_long_tokens(), DATE))
    assert (' open', ' wide xwide') in got                              # a 120-letter author name
    got = classes(build_report_html(make_project(20, 20, seed=5), DATE))
    assert (' open', ' wide xwide') in got                              # 20 fanfic columns


def test_huge_positions_export():
    """Positions import keeps (finite, however big) never stop the report: drift overflows to infinity and the
    text says `over 999999`."""
    from canon_beat_mapper.exports import build_export
    from canon_beat_mapper.normalize import check_project_file, normalize_import
    from tests.test_report_projects import project_big_positions
    q, _ = normalize_import(check_project_file({'format': 'canon-beat-mapper', 'project': project_big_positions()}))
    for kind in ('report', 'reportzip'):
        data, ctype, name = build_export(q, kind, date_text=DATE, now_iso='2026-12-24T00:00:00.000Z')
        assert data and name.endswith('.html' if kind == 'report' else '.zip')
    h = build_report_html(q, DATE)
    assert 'over 999999' in h and 'Infinity' not in h


def _lone_regional_indicator_before_ellipsis(s: str) -> bool:
    return any(len(run) % 2 for run in re.findall('([\U0001F1E6-\U0001F1FF]+)\u2026', s))


def test_emoji_titles_are_never_cut_in_half_anywhere_in_the_report():
    """No file of the report shows half a character, the timeline map included: its own fitting (the page's, in
    UTF-16 units) may cut inside an emoji or a flag, and the report drops the half it leaves before the '…' (2.14)."""
    from canon_beat_mapper.mapsvg import export_svg
    from tests.test_report_projects import project_emoji_titles
    p = project_emoji_titles()
    raw = export_svg({**p, 'hidden': []}, DEFAULT_MEASURE, 1, None)['svg']
    assert '\ufffd' in lone_to_fffd(raw)               # the map's own fitting does cut inside an emoji here
    h = build_report_html(p, DATE)
    z = zipfile.ZipFile(io.BytesIO(build_report_zip(p, DATE)))
    for name, text in [('report', h)] + [(n, z.read(n).decode('utf-8')) for n in z.namelist()]:
        assert '\ufffd' not in text, name
        assert not _lone_regional_indicator_before_ellipsis(text), name
    m = re.search(r'<figure class="map">.*?</figure>', h, re.S)
    assert m and 'Roses 🌹🌹🌹🌹…' in m.group(0)
    assert S.mend_cuts('Roses 🌹🌹🌹🌹\ufffd…') == 'Roses 🌹🌹🌹🌹…'           # as export_svg writes the lone half
    assert S.mend_cuts('Verona 🇮🇹🇮🇹🇮\ud83c…') == 'Verona 🇮🇹🇮🇹…'
    assert S.mend_cuts('Star-crossed lovers \ud83d…') == 'Star-crossed lovers…'
    assert S.mend_cuts('Café 👩\u200d…') == 'Café 👩…'
    for same in ('Verona 🇮🇹…', 'Plain text…', 'Wake Before Dawn'):
        assert S.mend_cuts(same) == same
