"""The constants the page and the program both hold are the same, and are fix3's (design 2.2, D25).

The page copies are read out of `web/app/*.js` (a regex per constant, then JSON after quoting keys); the `howHtml`
numbers are read out of its text; the input length limits out of `index.html`. `tests/golden/constants/shared.json` has
fix3's values.
"""
from __future__ import annotations

import inspect
import json
import re
from pathlib import Path
from typing import Any

import pytest

from canon_beat_mapper import mapsvg, model, scoring

WEB = Path(__file__).resolve().parents[1] / 'canon_beat_mapper' / 'web'
GOLDEN = Path(__file__).parent / 'golden' / 'constants' / 'shared.json'


def js_source(name: str) -> str:
    path = WEB / 'app' / name
    if not path.is_file():
        pytest.fail(f'web/app/{name} is missing')
    return path.read_text('utf-8')


def js_value(src: str) -> Any:
    """A JS array or object literal of plain values as Python data."""
    s = re.sub(r"'([^'\\]*)'", lambda m: json.dumps(m[1]), src)          # single-quoted strings
    s = re.sub(r'([{,]\s*)([A-Za-z_$][\w$]*)\s*:', r'\1"\2":', s)         # bare keys
    s = re.sub(r'(?<![\w.])\.(\d)', r'0.\1', s)                           # .5 -> 0.5
    s = re.sub(r',(\s*[}\]])', r'\1', s)                                  # trailing commas
    return json.loads(s)


def js_const(file: str, name: str) -> Any:
    """The value of `const NAME = ...;` (one statement, possibly over several lines)."""
    m = re.search(rf'^const {name} = (.*?);\s*$', js_source(file), re.M | re.S)
    assert m, f'const {name} not found in web/app/{file}'
    return js_value(m[1])


def js_numbers(file: str, names: tuple[str, ...]) -> dict[str, Any]:
    """`const A = 1, B = 2, C = [...]` on one line: {name: value}."""
    m = re.search(rf'^const {names[0]} = .*$', js_source(file), re.M)
    assert m, f'const {names[0]} not found in web/app/{file}'
    found = dict(re.findall(r'(\w+) = (\[[^\]]*\]|[\d.]+)', m[0]))
    return {n: js_value(found[n]) for n in names}


@pytest.fixture(scope='module')
def golden() -> dict:
    return json.loads(GOLDEN.read_text('utf-8'))


def python_values() -> dict:
    """The Python copies, in the golden's JS shapes."""
    return {'FNS': list(model.FNS), 'REL': model.REL, 'RELW': model.RELW, 'WEIGHTW': model.WEIGHTW,
            'WLBL': model.WLBL, 'CST': {k: list(v) for k, v in model.CST.items()}, 'EFFORTS': list(model.EFFORTS),
            'ENG': {k: {'name': n, 'short': s} for k, (n, s) in model.ENG.items()},
            'ZMIN': mapsvg.ZMIN, 'ZMAX': mapsvg.ZMAX}


def overall_weights() -> dict[str, float]:
    """The weights of the overall similarity in `scoring.score_fic`: {retention, order, motives, chars, invention}."""
    m = re.search(r'overall = (.+)', inspect.getsource(scoring.score_fic))
    assert m, 'the overall line was not found in scoring.score_fic'
    terms = re.findall(r'([\d.]+) \* \(?(?:1 - )?(\w+)', m[1])
    return {name: float(w) for w, name in terms}


@pytest.mark.parametrize('name', ['FNS', 'REL', 'RELW', 'WEIGHTW', 'WLBL', 'CST', 'EFFORTS', 'ENG', 'ZMIN', 'ZMAX'])
def test_python_equals_fix3(golden: dict, name: str) -> None:
    assert python_values()[name] == golden[name]


@pytest.mark.parametrize('name', ['FNS', 'REL', 'WLBL', 'CST', 'ENG'])
def test_base_js_equals_fix3(golden: dict, name: str) -> None:
    assert js_const('base.js', name) == golden[name]


def test_efforts_in_dialogs_js(golden: dict) -> None:
    assert js_const('dialogs.js', 'EFFORTS') == golden['EFFORTS'] == list(model.EFFORTS)


def test_zoom_limits(golden: dict) -> None:
    z = js_numbers('base.js', ('ZMIN', 'ZMAX', 'ZSTOPS'))
    assert z == {k: golden[k] for k in ('ZMIN', 'ZMAX', 'ZSTOPS')}
    assert (z['ZMIN'], z['ZMAX']) == (mapsvg.ZMIN, mapsvg.ZMAX)


def test_overall_weights(golden: dict) -> None:
    assert overall_weights() == golden['overallWeights']


def test_how_html_numbers(golden: dict) -> None:
    """The method text in the Scores tab states RELW, WEIGHTW and the overall weights."""
    src = js_source('view.js')
    m = re.search(r'^function howHtml\(\) \{\n(.*?)\n\}$', src, re.M | re.S)
    assert m, 'howHtml not found in web/app/view.js'
    text = re.sub(r'\s+', ' ', m[1])
    rw, ww, ow = model.RELW, model.WEIGHTW, overall_weights()
    assert f'scores {rw["same"]:g} if a fic keeps it, {rw["altered"]:g} if altered, {rw["inverted"]:g} if inverted, ' \
           f'0 if dropped' in text
    words = {2: 'double', .5: 'half'}
    assert f'major beats count {words[ww["major"] / ww["minor"]]} and small details ' \
           f'{words[ww["detail"] / ww["minor"]]}' in text
    pc = {k: round(v * 100) for k, v in ow.items()}
    assert pc == golden['howHtml']['percent']
    assert (f'= {pc["retention"]}% beats kept + {pc["order"]}% order + {pc["motives"]}% motivations + '
            f'{pc["chars"]}% characters + {pc["invention"]}% (1 − invented)') in text


def test_input_length_limits(golden: dict) -> None:
    page = (WEB / 'index.html').read_text('utf-8')
    for field, limit in golden['maxlength'].items():
        tag = re.search(rf'<[^>]*\bid="{field}"[^>]*>', page)
        assert tag, f'#{field} not found in index.html'
        m = re.search(r'\bmaxlength="(\d+)"', tag[0])
        assert m and int(m[1]) == limit, f'#{field} maxlength {m and m[1]}, fix3 {limit}'
    assert golden['maxlength']['pname'] == golden['maxlength']['dsName'] == model.NAME_MAX
