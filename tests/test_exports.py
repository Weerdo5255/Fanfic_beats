"""exports: the CSV, Markdown, HTML and JSON files against the page's builders (exports/golden-exports.json), the print
figure of P23, build_export, and the comparison report kinds (REPORT.md 6.1)."""
import datetime
import io
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from canon_beat_mapper import exports
from canon_beat_mapper.errors import ApiError
from canon_beat_mapper.example import make_sample
from canon_beat_mapper.jscompat import lone_to_fffd, parse_json
from canon_beat_mapper.mapsvg import export_svg, map_svg, pct
from canon_beat_mapper.model import fics
from canon_beat_mapper.normalize import hydrate
from canon_beat_mapper.report import build_report_html, build_report_zip
from canon_beat_mapper.scoring import compute_all
from tests.test_mapsvg import fake_measure

KINDS = ('svg', 'html', 'md', 'csv', 'json')          # the browser version's kinds (the golden loops)
REPORT_KINDS = ('report', 'reportzip')
REPORT_GOLDEN = Path(__file__).parent / 'golden' / 'report'
EXAMPLE_BASE = 'romeo-and-juliet-three-fics-compared-comparison-report'
STYLE = 'th{color:#5a606a}@media print{h2{break-before:auto}figure{break-inside:avoid}figure svg{max-width:100%}}'
P23_STYLE = ('th{color:#5a606a}.prt{display:none}@media print{h2{break-before:auto}figure{break-inside:avoid}'
             'figure svg{max-width:100%}.scr{display:none}.prt{display:block}}')


def _export(p: dict, kind: str, **kw) -> tuple[bytes, str, str]:
    kw = {'date_text': '12/8/2026', 'now_iso': '2026-12-08T12:00:00.000Z', 'tw': fake_measure, **kw}
    return exports.build_export(p, kind, **kw)


def _with_print_figure(html: str, svg: str, print_svg: str) -> str:
    """A report written before P23, changed as section 9.2 says: the style string and the figure pair."""
    figure = f'<figure>{svg}</figure><h2>Scores</h2>'
    assert html.count(STYLE) == 1 and html.count(figure) == 1
    pair = f'<figure class="scr">{svg}</figure><figure class="prt">{print_svg}</figure><h2>Scores</h2>'
    return html.replace(STYLE, P23_STYLE).replace(figure, pair)


def _root_width(svg: str) -> str:
    return re.match(r'<svg xmlns="http://www.w3.org/2000/svg" width="([^"]+)"', svg).group(1)


def _print_svg(sc: dict) -> str:
    """The print figure's map of a zoomed scenario: the same map at zoom 1."""
    p = sc['project']
    svg = map_svg(p, compute_all(p), fake_measure, True, 1280, 1, sc['fic'])['svg']
    assert _root_width(svg) == '1280'
    return svg


def test_files_match_javascript(golden):
    g = golden('exports/golden-exports.json')
    bad = []
    for sc in g['scenarios']:
        p, name = sc['project'], sc['name']
        scores = compute_all(p)
        md = exports.build_md(p, scores, g['dateText'])
        m = export_svg(p, fake_measure, sc['zoom'], sc['fic'])
        print_svg = _print_svg(sc) if 'class="prt"' in sc['html'] else ''       # a golden frozen after P23
        got = {'csv': exports.build_csv(p, scores), 'md': md, 'svg': m['svg'], 'W': m['W'], 'H': m['H'],
               'html': exports.build_html(p, md, m['svg'], m['W'], print_svg),
               'json': exports.project_file(p, g['iso'])}
        want = dict(sc, svg=lone_to_fffd(sc['svg']), html=lone_to_fffd(sc['html']))
        got['html'] = lone_to_fffd(got['html'])
        bad += [f'{name} {k}' for k in got if got[k] != want[k]]
        bad += [f'{name} file {k}' for k in KINDS if exports.file_name(p, k) != sc['files'][k]]
    assert bad == []


def test_build_export_matches_javascript(golden):
    g = golden('exports/golden-exports.json')
    bad = []
    for sc in g['scenarios']:
        p, name = sc['project'], sc['name']
        for kind in KINDS:
            if sc['refused'] and kind != 'json':
                with pytest.raises(ApiError) as e:
                    _export(p, kind, zoom=sc['zoom'], fic=sc['fic'])
                assert (e.value.status, e.value.code, e.value.message) == (409, 'not_analysed',
                                                                           'Analyse the original first.')
                continue
            body, ctype, fname = _export(p, kind, zoom=sc['zoom'], fic=sc['fic'])
            assert ctype == exports.MIME[kind] + '; charset=utf-8' and fname == sc['files'][kind]
            want = sc[kind]
            if kind == 'html' and sc['zoom'] > 1 and 'class="prt"' not in want:
                want = _with_print_figure(want, sc['svg'], _print_svg(sc))
            if body != lone_to_fffd(want).encode('utf-8'):
                bad.append(f'{name} {kind}')
    assert bad == []


def test_zoomed_scenarios_get_the_print_figure(golden):
    zoomed = [sc for sc in golden('exports/golden-exports.json')['scenarios'] if sc['zoom'] > 1]
    assert {sc['name'] for sc in zoomed} == {'zoom3-fic-fb', 'zoom12-wide'}
    for sc in zoomed:
        html = _export(sc['project'], 'html', zoom=sc['zoom'], fic=sc['fic'])[0].decode('utf-8')
        assert html.count('<figure class="prt">') == 1 and html.count('<figure class="scr">') == 1
        assert 'figure svg{display:block;max-width:none;height:auto}' in html


def test_print_figure_at_zoom_2():
    p = make_sample()
    html = _export(p, 'html', zoom=2, tw=None)[0].decode('utf-8')
    screen = export_svg(p, zoom=2)
    printed = export_svg(p, zoom=1)
    assert screen['W'] > 1280 and printed['W'] == 1280
    assert f'<figure class="scr">{screen["svg"]}</figure><figure class="prt">{printed["svg"]}</figure>' \
           '<h2>Scores</h2>' in html
    assert P23_STYLE in html and STYLE not in html
    assert html.count('<figure') == 2


@pytest.mark.parametrize('zoom', [0.5, 1, 'x', None])
def test_no_print_figure_at_zoom_1_or_less(zoom):
    p = make_sample()
    html = _export(p, 'html', zoom=zoom)[0].decode('utf-8')
    m = export_svg(p, fake_measure, zoom)
    assert html == exports.build_html(p, exports.build_md(p, compute_all(p), '12/8/2026'), m['svg'], m['W'])
    assert 'class="prt"' not in html and STYLE in html


def test_wide_map_at_zoom_1_scrolls_without_print_figure(golden):
    sc = next(s for s in golden('map/golden-map.json')['scenarios'] if s['name'] == 'z1-crowded-original')
    html = _export(sc['project'], 'html', zoom=1, fic=sc['fic'])[0].decode('utf-8')
    assert sc['expectedFake']['W'] > 1280
    assert 'max-width:none' in html and 'class="prt"' not in html


def test_build_export_defaults_and_errors():
    p = make_sample()
    assert _export(p, 'svg')[0] == _export(p, 'svg', fic='fa', zoom=1)[0]
    assert _export(p, 'svg', zoom=50)[0] == _export(p, 'svg', zoom=12)[0]
    body, ctype, fname = _export(p, 'svg', tw=None)
    assert body == export_svg(p)['svg'].encode('utf-8') and ctype == 'image/svg+xml; charset=utf-8'
    assert fname == 'romeo-and-juliet-three-fics-compared-beat-map.svg'
    with pytest.raises(ApiError) as e:
        _export(p, 'png')
    assert (e.value.status, e.value.code, e.value.message) == (400, 'invalid', 'Unknown export kind.')
    p['stories']['o1']['an'] = None
    for kind in ('svg', 'html', 'md', 'csv', *REPORT_KINDS):
        with pytest.raises(ApiError, match='Analyse the original first.') as e:
            _export(p, kind)
        assert (e.value.status, e.value.code) == (409, 'not_analysed'), kind
    body, ctype, fname = _export(p, 'json')
    assert ctype == 'application/json; charset=utf-8' and fname == 'romeo-and-juliet-three-fics-compared.json'
    assert parse_json(body.decode('utf-8'))['project']['stories']['o1']['an'] is None


def test_text_is_written_as_utf8_with_lone_surrogates_replaced():
    p = make_sample()
    p['name'] = 'Name \ud83c end'
    html = _export(p, 'html')[0]
    assert '<title>Name \ufffd end</title>'.encode('utf-8') in html
    body = _export(p, 'json')[0]
    assert b'"name": "Name \\ud83c end"' in body                     # JSON.stringify escapes it instead


def test_big_positions_are_written_as_javascript_writes_them():
    p = make_sample()
    p['stories']['o1']['an']['events'][0]['pos'] = parse_json('12345678901234567890')
    for kind in ('csv', 'md', 'json'):
        body = _export(p, kind)[0].decode('utf-8')
        assert '12345678901234567000' in body, kind                   # as fix3 writes Math.round(pos) and pos
        assert '12345678901234567890' not in body and '12345678901234567168' not in body, kind


def test_mime_and_suffixes():
    assert tuple(exports.MIME) == tuple(exports.SUFFIX) == KINDS + REPORT_KINDS
    assert (exports.MIME['report'], exports.MIME['reportzip']) == ('text/html', 'application/zip')
    p = {'name': '  Caf\u00e9 -- \u00dcn\u00efcode!! '}
    assert [exports.file_name(p, k) for k in KINDS + REPORT_KINDS] == [
        'caf-n-code-beat-map.svg', 'caf-n-code-report.html', 'caf-n-code-report.md', 'caf-n-code-beat-matrix.csv',
        'caf-n-code.json', 'caf-n-code-comparison-report.html', 'caf-n-code-comparison-report.zip']
    assert exports.file_name({}, 'json') == 'story.json'
    assert exports.file_name({}, 'reportzip') == 'story-comparison-report.zip'


# ---------------------------------------------------------------- the comparison report (REPORT.md 6.1)

def _report(p: dict, kind: str, **kw) -> tuple[bytes, str, str]:
    return _export(p, kind, **{'date_text': '24 December 2026', 'tw': None, **kw})


def test_report_export_of_the_example():
    p = hydrate(make_sample())
    body, ctype, fname = _report(p, 'report')
    assert (ctype, fname) == ('text/html; charset=utf-8', EXAMPLE_BASE + '.html')
    assert body == (REPORT_GOLDEN / 'example-report.html').read_bytes()       # DEFAULT_MEASURE when tw is None
    assert body == build_report_html(p, '24 December 2026').encode('utf-8')
    assert body.startswith(b'<!DOCTYPE html>') and b'<script' not in body


def test_reportzip_export_of_the_example():
    p = hydrate(make_sample())
    body, ctype, fname = _report(p, 'reportzip')
    assert (ctype, fname) == ('application/zip', EXAMPLE_BASE + '.zip')        # bytes, so no charset
    assert body == build_report_zip(p, '24 December 2026')
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        names = z.namelist()
        assert names[:3] == [f'{EXAMPLE_BASE}/README.txt', f'{EXAMPLE_BASE}/report.html', f'{EXAMPLE_BASE}/summary.md']
        assert z.read(f'{EXAMPLE_BASE}/report.html') == _report(p, 'report')[0]
        assert 'Exported 24 December 2026.' in z.read(f'{EXAMPLE_BASE}/README.txt').decode('utf-8')
    assert body == _report(p, 'reportzip')[0]                                  # deterministic


def test_report_kinds_ignore_zoom_and_fic():
    p = hydrate(make_sample())
    for kind in REPORT_KINDS:
        assert _report(p, kind, zoom=3, fic='fb')[0] == _report(p, kind)[0], kind


def test_report_kinds_use_the_measure_and_date_given():
    p = hydrate(make_sample())
    assert _report(p, 'report', tw=fake_measure)[0] == build_report_html(p, '24 December 2026', fake_measure).encode()
    assert b'exported 1/2/2027 from Canon Beat Mapper' in _report(p, 'report', date_text='1/2/2027')[0]


def test_report_kinds_without_compared_fanfics_succeed():
    p = hydrate(make_sample())
    for f in ('fa', 'fb', 'fc'):
        p['stories'][f]['al'] = None
    html = _report(p, 'report')[0].decode('utf-8')
    assert 'Nothing to show yet: no fanfic has been compared with the original.' in html
    p['ficIds'] = []
    for f in ('fa', 'fb', 'fc'):
        del p['stories'][f]
    assert 'There are no fanfics in this project yet.' in _report(p, 'report')[0].decode('utf-8')
    with zipfile.ZipFile(io.BytesIO(_report(p, 'reportzip')[0])) as z:
        assert z.testzip() is None


def test_report_text_is_utf8_with_lone_surrogates_replaced():
    p = hydrate(make_sample())
    p['name'] = 'Name \ud83c end'
    body = _report(p, 'report')[0]
    assert '<h1>Name \ufffd end</h1>'.encode('utf-8') in body
    with zipfile.ZipFile(io.BytesIO(_report(p, 'reportzip')[0])) as z:
        assert all('\ud83c' not in n for n in z.namelist())
        assert 'Project: Name \ufffd end' in z.read('name-end-comparison-report/README.txt').decode('utf-8')


def test_csv_cell():
    assert exports.csv_cell(None) == '' and exports.csv_cell(3) == '3' and exports.csv_cell(2.0) == '2'
    assert exports.csv_cell(float('nan')) == 'NaN'
    assert exports.csv_cell('a\rb') == 'a\rb'                                # a lone \r is not quoted
    assert exports.csv_cell('a"b') == '"a""b"' and exports.csv_cell('a,b') == '"a,b"'
    assert exports.csv_cell('a\nb') == '"a\nb"'


def test_project_file():
    p = {'id': 'p1', 'name': 'n', 'created': 'c', 'updated': 'u', 'originalId': 'o', 'ficIds': ['10', '2'],
         'hidden': [], 'rev': 4,
         'stories': {'o': {'id': 'o', 'role': 'original', 'title': 't',
                           'an': {'events': [{'pos': 12.0}, {'pos': 12.5}]}},
                     '10': {'id': '10', 'role': 'fanfic', 'title': 'a'},
                     '2': {'id': '2', 'role': 'fanfic', 'title': 'b'}}}
    s = exports.project_file(p, 'X')
    assert s.startswith('{\n "format": "canon-beat-mapper",\n "version": 1,\n "exported": "X",\n "project": {')
    assert '"pos": 12\n' in s and '"pos": 12.5' in s and '"rev"' not in s
    assert list(parse_json(s)['project']['stories']) == ['2', '10', 'o']


def test_md_to_html_body():
    md = '\n'.join(['# Title', '## Scores', '| a | **b** |', '|---|---|', '| c | d |', '1. one', '2. two', '- x',
                    'Para *em* & <b>', '1. x\r', 'a *b\rc* d', '### h', '   ', '## Other'])
    assert exports.md_to_html_body(md, '<figure>F</figure>').split('\n') == [
        '<h1>Title</h1>', '<figure>F</figure><h2>Scores</h2>',
        '<table>', '<tr><th>a</th><th><strong>b</strong></th></tr>', '<tr><td>c</td><td>d</td></tr>', '</table>',
        '<ol>', '<li>one</li>', '<li>two</li>', '</ol>', '<ul>', '<li>x</li>', '</ul>',
        '<p>Para <em>em</em> &amp; &lt;b&gt;</p>',
        '<p>1. x\r</p>',                                  # JavaScript's '.' stops at \r: not a list item
        '<p>a *b\rc* d</p>', '<h3>h</h3>', '<h2>Other</h2>']
    # slice(1, -1) counts UTF-16 units: a row that ends in an emoji loses half of it
    assert exports.md_to_html_body('| a \U0001F3AD', '') == '<table>\n<tr><th>a \ud83c</th></tr>\n</table>'


def test_local_date_text():
    assert exports.local_date_text(datetime.date(2026, 12, 8)) == '8 December 2026'
    assert exports.local_date_text(datetime.date(2027, 1, 31)) == '31 January 2027'
    before = datetime.date.today()
    text = exports.local_date_text()
    assert text in {exports.local_date_text(before), exports.local_date_text(datetime.date.today())}   # midnight


def test_example_report_numbers():
    p = make_sample()
    md = _export(p, 'md', date_text='8 December 2026')[0].decode('utf-8')
    assert md.startswith('# Romeo and Juliet: three fics compared\n\nBeat comparison exported 8 December 2026 from '
                         'Canon Beat Mapper.\n')
    rows = _export(p, 'csv')[0].decode('utf-8').split('\n')
    scores = compute_all(p)
    added = sum(1 for f in fics(p) for e in f['an']['events']
                if not (b := f['al']['beats'].get(e['id'])) or not b.get('o') or b.get('rel') == 'new')
    assert len(rows) == 1 + len(p['stories']['o1']['an']['events']) + added + 2
    assert rows[-2] == ''
    assert rows[-1] == ',Similarity,,,,' + ','.join(f"{pct(scores[f]['overall'])},,," for f in ('fa', 'fb', 'fc'))


OLD_PYTHONS = [p for p in (shutil.which('python3.10'), shutil.which('python3.11')) if p]


@pytest.mark.skipif(not OLD_PYTHONS, reason='no Python 3.10 or 3.11 installed')
def test_the_package_compiles_on_the_oldest_supported_python():
    """pyproject says Python 3.10 or later, and exports imports the report package when the program starts, so a
    3.12-only construct there (an f-string reusing its own quotes inside a field) would stop the whole program."""
    pkg = Path(exports.__file__).parent
    files = sorted(str(f) for f in pkg.rglob('*.py'))
    code = ('import sys\nfor f in sys.argv[1:]:\n    compile(open(f, encoding="utf-8").read(), f, "exec")\n')
    r = subprocess.run([OLD_PYTHONS[0], '-B', '-c', code, *files], capture_output=True, text=True, timeout=120,
                       check=False)
    assert r.returncode == 0, r.stderr
