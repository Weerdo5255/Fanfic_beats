"""Rendering check for the comparison report (REPORT.md 8.4). Run it, then look at every picture it writes.

    cd /home/user/cbm_py && PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers \\
      /tmp/claude-0/s/774633803909/scratchpad/py/work/WP7/pwvenv/bin/python -m tests.test_report_render_check OUT_DIR [CASE ...]

Run it as a module from the repository root (neither venv has the package installed). For each case it writes into
OUT_DIR/<case>/: report.html, the unzipped bundle (bundle/), full-page screenshots in light and dark (1100x900,
JavaScript off, every network request aborted and counted), a phone screenshot (390x844, light), report.pdf (A4, light)
and a screenshot of every standalone chart SVG in light and dark; for the example also a grayscale print-media
screenshot. Then it runs the automatic checks in a JavaScript-enabled page and prints PASS/FAIL lines. It exits 1
when a check fails.

pytest collects this file only for the one browser-free test at the bottom (the cases build and unzip).
"""
from __future__ import annotations

import io
import os
import re
import sys
import zipfile

from canon_beat_mapper.report import build_report_html, build_report_zip
from tests.test_report_projects import (example_project, make_big_project, project_emoji_titles, project_long_titles,
                                        project_long_tokens, project_mixed, project_none_compared,
                                        project_one_compared, project_same_titles, project_two_compared)

DATE = '24 December 2026'
CASES = {
    'example': example_project, 'big': make_big_project, 'none-compared': project_none_compared,
    'one-compared': project_one_compared, 'two-compared': project_two_compared, 'mixed': project_mixed,
    'long-titles': project_long_titles, 'same-titles': project_same_titles, 'emoji-titles': project_emoji_titles,
    'long-tokens': project_long_tokens,
}

# Every <text> inside its SVG's viewBox and no two <text> overlapping, by getBBox mapped into the SVG's user space
# (a rotated header by its rotated box: separating axes on the two quadrilaterals); 0.5px tolerance.
CHECK_JS = r"""
(sel) => {
  const tol = 0.5, out = [];
  const quad = (el, root) => {
    const b = el.getBBox();
    const m = root.getScreenCTM().inverse().multiply(el.getScreenCTM());
    return [[b.x, b.y], [b.x + b.width, b.y], [b.x + b.width, b.y + b.height], [b.x, b.y + b.height]]
      .map(([x, y]) => { const p = new DOMPoint(x, y).matrixTransform(m); return [p.x, p.y]; });
  };
  const axes = (q) => q.map((p, i) => { const r = q[(i + 1) % 4]; const dx = r[0] - p[0], dy = r[1] - p[1];
    const l = Math.hypot(dx, dy) || 1; return [-dy / l, dx / l]; });
  const overlap = (a, b) => {
    for (const ax of axes(a).concat(axes(b))) {
      const pa = a.map(p => p[0] * ax[0] + p[1] * ax[1]), pb = b.map(p => p[0] * ax[0] + p[1] * ax[1]);
      if (Math.min(Math.max(...pa), Math.max(...pb)) - Math.max(Math.min(...pa), Math.min(...pb)) <= tol) return false;
    }
    return true;
  };
  document.querySelectorAll(sel).forEach((svg, si) => {
    const id = (svg.closest('figure') || {}).id || ('svg' + si);
    const vb = svg.viewBox.baseVal;
    const texts = [...svg.querySelectorAll('text')].filter(t => t.textContent.length && t.getBBox().width > 0);
    const qs = texts.map(t => quad(t, svg));
    qs.forEach((q, i) => {
      if (q.some(([x, y]) => x < vb.x - tol || y < vb.y - tol || x > vb.x + vb.width + tol || y > vb.y + vb.height + tol))
        out.push(`${id}: text outside the viewBox: ${JSON.stringify(texts[i].textContent)}`);
    });
    for (let i = 0; i < qs.length; i++) for (let j = i + 1; j < qs.length; j++)
      if (overlap(qs[i], qs[j]))
        out.push(`${id}: texts overlap: ${JSON.stringify(texts[i].textContent)} / ${JSON.stringify(texts[j].textContent)}`);
  });
  return out;
}
"""

WIDTH_JS = r"""
() => {
  const col = document.body.clientWidth - parseFloat(getComputedStyle(document.body).paddingLeft)
    - parseFloat(getComputedStyle(document.body).paddingRight);
  return [...document.querySelectorAll('figure.chart svg')]
    .filter(s => s.getBoundingClientRect().width > col + 0.5)
    .map(s => `${s.closest('figure').id}: ${s.getBoundingClientRect().width} > ${col}`);
}
"""

# printed tables: every displayed table of one print class (a selector) fits its wrapper, so no column is cut at the
# edge (the A4 column is 688 CSS px on a portrait page, 1017 on the landscape pages of class `wide`)
PRINT_TABLES_JS = r"""
(sel) => [...document.querySelectorAll(sel)].filter(w => w.offsetParent !== null)
  .filter(w => w.scrollWidth > w.clientWidth + 1)
  .map(w => `${w.closest('details').querySelector('summary').textContent}: ${w.scrollWidth} > ${w.clientWidth}`)
"""

PRINT_JS = r"""
() => [...document.querySelectorAll('details')].filter(d => !d.open && getComputedStyle(d).display !== 'none')
  .map(d => (d.querySelector('summary') || d).textContent)
"""


def build_case(name: str, out_dir: str) -> str:
    """Writes report.html and the unzipped bundle of one case; returns the case directory."""
    p = CASES[name]()
    d = os.path.join(out_dir, name)
    os.makedirs(os.path.join(d, 'bundle'), exist_ok=True)
    with open(os.path.join(d, 'report.html'), 'w', encoding='utf-8') as f:
        f.write(build_report_html(p, DATE))
    with zipfile.ZipFile(io.BytesIO(build_report_zip(p, DATE))) as z:
        for info in z.infolist():  # entries sit under one {base}/ folder; drop it
            path = os.path.join(d, 'bundle', info.filename.split('/', 1)[1])
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'wb') as f:
                f.write(z.read(info))
    return d


def _pdf_pages(path: str) -> int:
    with open(path, 'rb') as f:
        return len(re.findall(rb'/Type\s*/Page[^s]', f.read()))


def run(out_dir: str, names: list[str]) -> int:
    from playwright.sync_api import sync_playwright  # only the browser venv has it

    fails = 0

    def report(ok: bool, what: str, detail: list[str] | None = None) -> None:
        nonlocal fails
        print(('PASS ' if ok else 'FAIL ') + what)
        if not ok:
            fails += 1
            for line in (detail or [])[:12]:
                print('     ' + line)
            if detail and len(detail) > 12:
                print(f'     … and {len(detail) - 12} more')

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for name in names:
            d = build_case(name, out_dir)
            html = os.path.join(d, 'report.html')
            url = 'file://' + os.path.abspath(html)
            attempts: list[str] = []

            def guard(route, request) -> None:
                if request.url.startswith(('file:', 'data:')):
                    route.continue_()
                else:
                    attempts.append(request.url)
                    route.abort()

            for scheme in ('light', 'dark'):
                ctx = browser.new_context(viewport={'width': 1100, 'height': 900}, device_scale_factor=1,
                                          color_scheme=scheme, java_script_enabled=False)
                ctx.route('**/*', guard)
                page = ctx.new_page()
                page.goto(url)
                page.screenshot(path=os.path.join(d, f'page-{scheme}.png'), full_page=True)
                ctx.close()
            ctx = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=1,
                                      color_scheme='light', java_script_enabled=False)
            ctx.route('**/*', guard)
            page = ctx.new_page()
            page.goto(url)
            page.screenshot(path=os.path.join(d, 'page-phone.png'), full_page=True)
            ctx.close()
            report(not attempts, f'{name}: no network request', attempts)

            # (JavaScript on here: add_style_tag waits for a load event that never comes without it)
            ctx = browser.new_context(viewport={'width': 1100, 'height': 900}, device_scale_factor=1,
                                      color_scheme='light')
            ctx.route('**/*', guard)
            page = ctx.new_page()
            page.goto(url)
            if name == 'example':
                page.emulate_media(media='print')
                page.add_style_tag(content='html{filter:grayscale(1)}')
                page.screenshot(path=os.path.join(d, 'print-gray.png'), full_page=True)
                page.reload()
            # page.pdf prints with print media unless screen media is emulated: make sure it is print
            page.emulate_media(media='print')
            pdf = os.path.join(d, 'report.pdf')
            page.pdf(path=pdf, format='A4', print_background=False)
            print(f'INFO {name}: report.pdf has {_pdf_pages(pdf)} pages')
            ctx.close()

            charts = sorted(f for f in os.listdir(os.path.join(d, 'bundle', 'charts')) if f.endswith('.svg'))
            for scheme in ('light', 'dark'):
                ctx = browser.new_context(viewport={'width': 900, 'height': 600}, device_scale_factor=1,
                                          color_scheme=scheme, java_script_enabled=False)
                page = ctx.new_page()
                os.makedirs(os.path.join(d, 'svg'), exist_ok=True)
                for f in charts:
                    if f.startswith('10-') and name == 'big':
                        continue  # the map: very wide, and drawn by the existing map export
                    path = os.path.join(d, 'bundle', 'charts', f)
                    with open(path, encoding='utf-8') as fh:
                        head = fh.read(4000)
                    # a full-page screenshot of an SVG document hangs: size the viewport to the root instead
                    w, h = (float(re.search(rf'<svg[^>]* {a}="([0-9.]+)"', head).group(1)) for a in ('width', 'height'))
                    page.set_viewport_size({'width': int(w + .999), 'height': int(h + .999)})
                    page.goto('file://' + os.path.abspath(path))
                    page.screenshot(path=os.path.join(d, 'svg', f'{f[:-4]}-{scheme}.png'))
                ctx.close()

            ctx = browser.new_context(viewport={'width': 1100, 'height': 900}, device_scale_factor=1)
            page = ctx.new_page()
            page.goto(url)
            report(not (r := page.evaluate(CHECK_JS, 'figure.chart svg')), f'{name}: chart texts inside and apart', r)
            r = page.evaluate(CHECK_JS, 'figure.map svg')
            print(f'INFO {name}: timeline map text checks: {len(r)} findings (the existing map export)')
            report(not (r := page.evaluate(WIDTH_JS)), f'{name}: no figure wider than the column', r)
            page.emulate_media(media='print')
            report(not (r := page.evaluate(PRINT_JS)), f'{name}: no closed table in print', r)
            ctx.close()
            r = []
            for width, sel in ((688, '.tw:not(.wide)'), (1017, '.tw.wide')):
                ctx = browser.new_context(viewport={'width': width, 'height': 1000}, device_scale_factor=1)
                page = ctx.new_page()
                page.goto(url)
                page.emulate_media(media='print')
                r += page.evaluate(PRINT_TABLES_JS, sel)
                ctx.close()
            report(not r, f'{name}: printed tables fit the A4 column', r)
            ctx = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=1)
            page = ctx.new_page()
            page.goto(url)
            sw = page.evaluate('document.documentElement.scrollWidth')
            report(sw <= 390, f'{name}: no horizontal overflow at 390px ({sw})')
            ctx.close()
        browser.close()
    print(f'{fails} failed')
    return 1 if fails else 0


def test_render_check_cases_build(tmp_path):
    for name in CASES:
        if name == 'big':
            continue
        d = build_case(name, str(tmp_path))
        assert os.path.getsize(os.path.join(d, 'report.html')) > 1000
        assert os.path.exists(os.path.join(d, 'bundle', 'charts', '10-timeline-map.svg'))


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.exit(run(sys.argv[1], sys.argv[2:] or list(CASES)))
