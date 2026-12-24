"""The comparison report from the page (REPORT.md 6.4, 8.3): the two Export dialog buttons download the report and
the bundle, an unanalysed original is refused, the bundle is not offered as text when downloads fail, and the
downloaded report opens offline with JavaScript off and shows its graphs.

Needs Python Playwright and an installed Chromium; skipped otherwise."""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from canon_beat_mapper.example import make_sample
from tests.api.conftest import STORY, Server, new_client

pytestmark = pytest.mark.browser

EXAMPLE_BASE = 'romeo-and-juliet-three-fics-compared-comparison-report'
BUTTONS = {'report': ('Comparison report', 'HTML with graphs and summaries of every difference; prints to PDF'),
           'reportzip': ('Report bundle', 'ZIP with the comparison report, each graph as SVG and the numbers as CSV')}
NO_DOWNLOADS = "Downloads aren't available in this view. Export the comparison report instead."
# the section ids of report.html, in order (REPORT.md 4.2)
SECTIONS = ['s-summary', 's-original', 's-scores', 's-beats', 's-timing', 's-closeness', 's-characters', 's-themes',
            's-pairs', 's-fics', 's-map', 's-method']


def url(server: Server) -> str:
    return f'http://127.0.0.1:{server.port}/'


def show(page: Any, pid: str) -> None:
    """Opens a project in the page as the project list does."""
    page.evaluate('pid => openProject(pid)', pid)
    page.wait_for_function('pid => P.id === pid && statusState !== "loading"', arg=pid)


def open_project(server: Server, pages: Any, pid: str) -> Any:
    page = pages.open(url(server))
    page.wait_for_function('() => !firstProjects')
    show(page, pid)
    return page


def wait_toast(page: Any, text: str) -> None:
    page.wait_for_function('t => window.__toasts.includes(t)', arg=text)


def import_example(server: Server, pid: str, name: str) -> None:
    """The example stored as a project of its own (analysed and compared)."""
    p = make_sample()
    p.update(id=pid, name=name)
    body = json.dumps({'format': 'canon-beat-mapper', 'version': 1, 'exported': '2026-12-24T00:00:00.000Z',
                       'project': p})
    assert server.ok('POST', f'/api/import?client={new_client()}', body)['pid'] == pid


def download(page: Any, kind: str, out: Path) -> tuple[str, bytes]:
    """Clicks the kind's button in the Export dialog; returns the download's file name and bytes."""
    page.click('#bExport')
    page.wait_for_selector('#dlgExport[open]')
    with page.expect_download() as info:
        page.click(f'#xList button[data-x="{kind}"]')
    dl = info.value
    assert dl.failure() is None
    path = out / dl.suggested_filename
    dl.save_as(path)
    return dl.suggested_filename, path.read_bytes()


def zip_names(data: bytes) -> list[str]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert z.testzip() is None
        return z.namelist()


def test_the_buttons_download_the_report_and_the_bundle(server: Server, pages: Any, tmp_path: Path) -> None:
    page = open_project(server, pages, 'example')
    page.click('#bExport')
    page.wait_for_selector('#dlgExport[open]')
    kinds = page.eval_on_selector_all('#xList button', 'bs => bs.map(b => b.dataset.x)')
    assert kinds == ['png', 'svg', 'html', 'md', 'report', 'reportzip', 'csv', 'json']
    for kind, (title, sub) in BUTTONS.items():
        assert page.inner_text(f'#xList [data-x="{kind}"] b') == title
        assert page.inner_text(f'#xList [data-x="{kind}"] span') == sub
        assert page.is_visible(f'#xList [data-x="{kind}"]')
    page.keyboard.press('Escape')

    date = page.evaluate('() => new Date().toLocaleDateString()')
    name, html = download(page, 'report', tmp_path)
    assert name == f'{EXAMPLE_BASE}.html'
    assert html.startswith(b'<!DOCTYPE html>') and b'<script' not in html
    assert html == server.get(f'/api/projects/example/export/report?date={quote(date)}').body
    wait_toast(page, f'Saved {EXAMPLE_BASE}.html')
    assert page.evaluate('() => document.querySelector("#dlgExport").open') is False

    name, data = download(page, 'reportzip', tmp_path)
    assert name == f'{EXAMPLE_BASE}.zip'
    assert zip_names(data)[:3] == [f'{EXAMPLE_BASE}/README.txt', f'{EXAMPLE_BASE}/report.html',
                                   f'{EXAMPLE_BASE}/summary.md']
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert z.read(f'{EXAMPLE_BASE}/report.html') == html          # the same report, inside the bundle
    wait_toast(page, f'Saved {EXAMPLE_BASE}.zip')


def test_a_stored_project_downloads_its_report(server: Server, pages: Any, tmp_path: Path) -> None:
    import_example(server, 'pagereport1', 'From the page')
    page = open_project(server, pages, 'pagereport1')
    name, html = download(page, 'report', tmp_path)
    assert name == 'from-the-page-comparison-report.html' and b'<h1>From the page</h1>' in html
    name, data = download(page, 'reportzip', tmp_path)
    assert name == 'from-the-page-comparison-report.zip'
    names = zip_names(data)
    assert 'from-the-page-comparison-report/charts/01-scores.svg' in names
    assert 'from-the-page-comparison-report/data/09-disagreement.csv' in names
    assert page.evaluate('() => window.__toasts') == ['Saved from-the-page-comparison-report.html',
                                                      'Saved from-the-page-comparison-report.zip']


def test_an_unanalysed_original_is_refused(server: Server, pages: Any) -> None:
    pid = server.ok('POST', '/api/projects', {'client': new_client(), 'name': 'Not read yet', 'title': 'Romeo',
                                              'text': STORY})['pid']
    page = open_project(server, pages, pid)
    page.click('#bExport')
    page.wait_for_selector('#dlgExport[open]')
    page.click('#xList button[data-x="reportzip"]')
    wait_toast(page, 'Analyse the original first.')
    page.evaluate("() => { window.__toasts = []; doExport('report'); }")
    wait_toast(page, 'Analyse the original first.')
    assert page.evaluate('() => window.__toasts') == ['Analyse the original first.']


def test_without_downloads_the_bundle_is_not_shown_as_text(server: Server, pages: Any) -> None:
    page = open_project(server, pages, 'example')
    page.evaluate("() => { plainDownload = () => { throw new Error('no downloads here'); }; }")
    page.evaluate("doExport('reportzip')")
    wait_toast(page, NO_DOWNLOADS)
    assert page.evaluate('() => document.querySelector("#dlgOut").open') is False
    page.evaluate("doExport('report')")        # the HTML report is text: it is shown to copy, as the other reports
    page.wait_for_selector('#dlgOut[open]')
    assert page.inner_text('#doTitle') == f'{EXAMPLE_BASE}.html'
    assert page.eval_on_selector('#doBody textarea', 't => t.value.slice(0, 15)') == '<!DOCTYPE html>'


def test_the_downloaded_report_opens_offline_and_shows_its_graphs(server: Server, pages: Any,
                                                                   tmp_path: Path) -> None:
    page = open_project(server, pages, 'example')
    name, html = download(page, 'report', tmp_path)
    report = tmp_path / name
    attempts: list[str] = []

    def guard(route: Any, request: Any) -> None:
        if request.url.startswith(('file:', 'data:')):
            route.continue_()
        else:
            attempts.append(request.url)
            route.abort()

    for scheme in ('light', 'dark'):
        ctx = pages.browser.new_context(java_script_enabled=False, color_scheme=scheme,
                                        viewport={'width': 1100, 'height': 900})
        pages.contexts.append(ctx)
        ctx.route('**/*', guard)
        view = ctx.new_page()
        view.on('request', lambda r: None if r.url.startswith(('file:', 'data:')) else attempts.append(r.url))
        view.goto(report.as_uri())
        view.wait_for_load_state('load')
        assert view.title() == 'Romeo and Juliet: three fics compared – comparison report'
        assert [s.get_attribute('id') for s in view.locator('main > section').all()] == SECTIONS
        figures = view.locator('figure.chart')
        assert figures.count() >= 9                              # nine graphs, some in more than one part
        ids = [f.get_attribute('id') for f in figures.all()]
        assert len(ids) == len(set(ids))
        for fig in figures.all():
            svg = fig.locator('svg').first
            box = svg.bounding_box()
            assert box and box['width'] > 100 and box['height'] > 40, (fig.get_attribute('id'), box)
            assert fig.locator('figcaption b').inner_text().strip()
        box = view.locator('figure.map svg').first.bounding_box()
        assert box and box['width'] > 100 and box['height'] > 40
        assert view.locator('.kpi').count() >= 3
    assert attempts == []


# ---------------------------------------------------------------- report.html in the browser (fixes of the review)

# every displayed table wrapper of one print class (a CSS selector): [scroll width, client width, table width, summary]
PRINT_TABLES_JS = r"""
(sel) => [...document.querySelectorAll(sel)].filter(w => w.offsetParent !== null).map(w => [
  w.scrollWidth, w.clientWidth, w.querySelector('table').getBoundingClientRect().width,
  w.closest('details').querySelector('summary').textContent])
"""

# for every mark of graph 4: what the pointer finds at the centre of the mark's visible shape. A failure is an
# invisible hit area of another mark there (another mark's visible shape drawn on top is fine: it is what one sees)
TIMING_HITS_JS = r"""
() => {
  const out = [];
  document.querySelectorAll('figure[id^="f-c04"] g.k-m').forEach(g => {
    const shape = [...g.children].find(e => e.tagName !== 'title' && e.getAttribute('fill-opacity') !== '0');
    shape.scrollIntoView({block: 'center', inline: 'center'});
    const b = shape.getBBox(), m = shape.getScreenCTM();
    const p = new DOMPoint(b.x + b.width / 2, b.y + b.height / 2).matrixTransform(m);
    const el = document.elementFromPoint(p.x, p.y);
    const owner = el && el.closest('g.k-m');
    if (!el) out.push(g.querySelector('title').textContent + ' -> nothing');
    else if (owner !== g && el.getAttribute('fill-opacity') === '0')
      out.push(g.querySelector('title').textContent + ' -> ' + owner.querySelector('title').textContent);
  });
  return [document.querySelectorAll('figure[id^="f-c04"] g.k-m').length, out];
}
"""


def report_file(tmp_path: Path, make: Any, name: str) -> Path:
    from canon_beat_mapper.report import build_report_html
    path = tmp_path / f'{name}.html'
    path.write_text(build_report_html(make(), '24 December 2026'), encoding='utf-8')
    return path


def printed_table_overflow(browser: Any, path: Path) -> list[str]:
    """Tables that would lose columns at the edge of the printed A4 column: 688 CSS px on a portrait page, 1017 on
    the landscape pages that tables of class `wide` print on."""
    out = []
    for width, sel in ((688, '.tw:not(.wide)'), (1017, '.tw.wide')):
        ctx = browser.new_context(viewport={'width': width, 'height': 1000})
        try:
            page = ctx.new_page()
            page.goto(path.as_uri())
            page.emulate_media(media='print')
            rows = page.evaluate(PRINT_TABLES_JS, sel)
            out += [f'{s}: {sw} > {cw} (table {tw:.0f})' for sw, cw, tw, s in rows if sw > cw + 1 or tw > cw + 1]
        finally:
            ctx.close()
    return out


def phone_width(browser: Any, path: Path) -> int:
    ctx = browser.new_context(viewport={'width': 390, 'height': 844}, java_script_enabled=True)
    try:
        page = ctx.new_page()
        page.goto(path.as_uri())
        return page.evaluate('document.documentElement.scrollWidth')
    finally:
        ctx.close()


def timing_hit_failures(browser: Any, path: Path) -> tuple[int, list[str]]:
    ctx = browser.new_context(viewport={'width': 1100, 'height': 900})
    try:
        page = ctx.new_page()
        page.goto(path.as_uri())
        n, bad = page.evaluate(TIMING_HITS_JS)
        return n, bad
    finally:
        ctx.close()


def test_printed_tables_fit_the_a4_column(browser: Any, tmp_path: Path) -> None:
    from tests.test_report_projects import example_project, project_long_titles, project_long_tokens
    for name, make in (('example', example_project), ('long-titles', project_long_titles),
                       ('long-tokens', project_long_tokens)):
        assert printed_table_overflow(browser, report_file(tmp_path, make, name)) == [], name


def test_long_words_do_not_widen_the_page_on_a_phone(browser: Any, tmp_path: Path) -> None:
    from tests.test_report_projects import example_project, project_long_tokens
    assert phone_width(browser, report_file(tmp_path, project_long_tokens, 'long-tokens')) <= 390
    assert phone_width(browser, report_file(tmp_path, example_project, 'example')) <= 390


def test_pointing_at_a_timing_mark_shows_its_own_tooltip(browser: Any, tmp_path: Path) -> None:
    from tests.test_report_projects import example_project, project_long_titles
    for name, make in (('example', example_project), ('long-titles', project_long_titles)):
        n, bad = timing_hit_failures(browser, report_file(tmp_path, make, name))
        assert n > 50 and bad == [], (name, bad[:5])
