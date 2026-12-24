"""Comparison report goldens (REPORT.md 8.1 "Goldens"): the example's report, summary, charts, CSV files, ZIP entry
list and data dict at date text `24 December 2026` with DEFAULT_MEASURE.

These goldens are made by the port (there is no browser-version source). Regenerate them only on purpose, after
looking at the render check (tests/test_report_render_check.py):

    cd /home/user/cbm_py && /home/user/.venvs/cbm/bin/python -m tests.test_report_golden --regen

It first runs the chart checks (a)-(f2) on every part of the example and writes nothing if one fails; then it rewrites
tests/golden/report/ and its SOURCE.md (file list with sha256).
"""
from __future__ import annotations

import copy
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest

from canon_beat_mapper.report import build_report_data, build_report_html, build_report_md, build_report_zip
from tests.test_report_projects import example_project

DATE = '24 December 2026'
DIR = Path(__file__).parent / 'golden' / 'report'


def outputs() -> dict[str, bytes]:
    """Every golden file name (relative to DIR) and its bytes, from the current code."""
    p = example_project()
    out = {'example-report.html': build_report_html(p, DATE).encode('utf-8'),
           'example-summary.md': build_report_md(p, DATE).encode('utf-8')}
    z = zipfile.ZipFile(io.BytesIO(build_report_zip(p, DATE)))
    names = []
    for info in z.infolist():
        rel = info.filename.split('/', 1)[1]
        names.append(rel)
        if rel.startswith('charts/'):
            out['example-charts/' + rel[len('charts/'):]] = z.read(info)
        elif rel.startswith('data/'):
            out['example-data/' + rel[len('data/'):]] = z.read(info)
    out['example-zip-names.json'] = (json.dumps(names, indent=1) + '\n').encode('utf-8')
    d = copy.deepcopy(build_report_data(p))
    for F in d['fics']:
        F.pop('score', None)
    out['example-data.json'] = (json.dumps(d, indent=1, ensure_ascii=False, sort_keys=True) + '\n').encode('utf-8')
    return out


OUT = None


def _outputs():
    global OUT
    if OUT is None:
        OUT = outputs()
    return OUT


@pytest.mark.parametrize('name', sorted(outputs()))
def test_golden(name):
    path = DIR / name
    if not path.is_file():
        pytest.fail(f'missing golden {name}: run python -m tests.test_report_golden --regen after the render check')
    assert path.read_bytes() == _outputs()[name], f'{name} differs from the code (see the module docstring)'


def test_no_stray_goldens():
    on_disk = {str(p.relative_to(DIR)) for p in DIR.rglob('*') if p.is_file()} - {'SOURCE.md'}
    assert on_disk == set(_outputs())


def regen() -> None:
    from tests import test_report_charts as T
    _, parts = T.parts_of('example')
    for cs in parts.values():
        for c in cs:
            T.check_part(c, f'example {c.cid}')     # raises before anything is written
    out = outputs()
    for old in DIR.rglob('*'):
        if old.is_file():
            old.unlink()
    rows = []
    for name, data in sorted(out.items()):
        path = DIR / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        rows.append(f'| `report/{name}` | `{hashlib.sha256(data).hexdigest()}` |')
    (DIR / 'SOURCE.md').write_text(
        '# Comparison report goldens\n\n'
        'Made by the port (no browser-version source) with `python -m tests.test_report_golden --regen`, checked by '
        'eye with `tests/test_report_render_check.py`. The example project, date text `24 December 2026`, '
        '`DEFAULT_MEASURE`.\n\n| File | sha256 |\n|---|---|\n' + '\n'.join(rows) + '\n', encoding='utf-8')
    print(f'wrote {len(out)} files to {DIR}')


if __name__ == '__main__':
    if sys.argv[1:] != ['--regen']:
        sys.exit(__doc__)
    regen()
