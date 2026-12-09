"""example: the example project equals fix3's serialize(makeSample()), and materialize gives it a project id."""
import re
from importlib import resources

import pytest

from canon_beat_mapper import model
from canon_beat_mapper.example import EXAMPLE_ID, EXAMPLE_PNAME, make_sample, materialize
from canon_beat_mapper.jscompat import js_json, ms_from_iso, now_ms


def test_make_sample_equals_the_serialized_fixture(golden):
    fixture = golden('core/core_example_serialized.json')
    assert make_sample() == fixture
    assert js_json(make_sample(), 1) == js_json(fixture, 1)        # same key order everywhere


def test_example_json_is_in_json_stringify_form():
    text = (resources.files('canon_beat_mapper') / 'data' / 'example.json').read_text(encoding='utf-8')
    assert js_json(make_sample(), 1) == text


def test_fixtures_describe_the_same_project(golden):
    normalize = pytest.importorskip('canon_beat_mapper.normalize', reason='normalize.py (WP4) has not landed yet')
    raw = golden('core/core_example_makeSample.json')
    assert raw.pop('sample') is True
    serialized = golden('core/core_example_serialized.json')
    assert js_json(normalize.serialize(normalize.hydrate(raw)), 1) == js_json(serialized, 1)


def test_make_sample_is_fresh_and_has_no_sample_key():
    a = make_sample()
    assert a['id'] == EXAMPLE_ID == 'example' and 'sample' not in a
    assert a['originalId'] == 'o1' and a['ficIds'] == ['fa', 'fb', 'fc']
    assert list(a['stories']) == ['o1', 'fa', 'fb', 'fc']
    a['name'] = 'changed'
    a['stories']['fa']['an']['events'].clear()
    b = make_sample()
    assert b['name'] == 'Romeo and Juliet: three fics compared' and b['stories']['fa']['an']['events']
    assert EXAMPLE_PNAME == 'Example project'


def test_materialize(monkeypatch):
    p = make_sample()
    before = now_ms()
    out = materialize(p, {'pany'})
    assert out is p
    assert re.fullmatch('p[0-9a-z]{11}', p['id'])
    assert before <= ms_from_iso(p['created']) <= now_ms()
    rest = make_sample()
    del rest['id'], rest['created']
    assert {k: v for k, v in p.items() if k not in ('id', 'created')} == rest
    assert list(p) == list(make_sample())           # id and created keep their places

    draws = iter(['aaaaaaa0001', 'bbbbbbb0001'])
    monkeypatch.setattr(model, 'rid', lambda: next(draws))
    assert materialize(make_sample(), {'paaaaaaa0001'})['id'] == 'pbbbbbbb0001'
