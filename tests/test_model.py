"""model: ids, story lookups, engine labels and the fingerprints the beat dialog's staleness check uses."""
import copy
import re
import subprocess
import sys
from pathlib import Path

import pytest

from canon_beat_mapper import model
from canon_beat_mapper.jscompat import base36, now_ms
from canon_beat_mapper.model import (
    CLIENT_ID, ENG, NAME_MAX, SAFE_ID, al_fp, an_fp, eng_desc, fics, new_beat_id, new_id, orig, rid, vis_fics)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def sample(golden):
    return golden('core/core_example_serialized.json')


def test_rid_shape():
    before = now_ms()
    r = rid()
    after = now_ms()
    assert re.fullmatch('[0-9a-z]{11}', r)
    assert r[7:] in {base36(t)[-4:] for t in range(before, after + 1)}
    assert len({rid()[:7] for _ in range(200)}) == 200


def test_new_id_retries_taken(monkeypatch):
    assert re.fullmatch('s[0-9a-z]{11}', new_id('s'))
    draws = iter(['aaaaaaa0001', 'bbbbbbb0001', 'ccccccc0001'])
    monkeypatch.setattr(model, 'rid', lambda: next(draws))
    assert new_id('p', {'paaaaaaa0001', 'pbbbbbbb0001'}) == 'pccccccc0001'


def test_new_beat_id_retries_used(monkeypatch):
    assert re.fullmatch('e[0-9a-z]{6}', new_beat_id([]))
    draws = iter(['1xxxxxx0001', 'abcdefg0001'])
    monkeypatch.setattr(model, 'rid', lambda: next(draws))
    assert new_beat_id([{'id': 'e1xxxxx'}, 'not a dict']) == 'eabcdef'


def test_id_patterns():
    assert SAFE_ID.match('example') and SAFE_ID.match('p_A-9') and SAFE_ID.match('x' * 64)
    for bad in ('', 'x' * 65, 'a b', 'a.json', '../x', 'a|b', 'é', 'a\n'):
        assert not SAFE_ID.match(bad), bad
    assert CLIENT_ID.match('abcdefgh') and not CLIENT_ID.match('abcdefg') and not CLIENT_ID.match('x' * 65)
    assert NAME_MAX == 90


def test_story_lookups(sample):
    assert orig(sample)['title'] == 'Romeo and Juliet'
    assert [f['id'] for f in fics(sample)] == ['fa', 'fb', 'fc']
    sample['ficIds'] = ['fc', 'gone', 'fa']
    sample['hidden'] = ['fa']
    assert [f['id'] for f in fics(sample)] == ['fc', 'fa']
    assert [f['id'] for f in vis_fics(sample)] == ['fc']
    del sample['hidden']
    assert [f['id'] for f in vis_fics(sample)] == ['fc', 'fa']
    sample['originalId'] = None
    assert orig(sample) is None


def test_eng_desc():
    assert eng_desc('api', 'claude-x', 'claude-default') == 'Claude API · claude-x'
    assert eng_desc('api', '', 'claude-default') == 'Claude API · claude-default'
    assert eng_desc('ollama', '', '') == 'Ollama · default model'
    assert eng_desc('quick', 'ignored', 'x') == 'Quick'
    assert eng_desc('claude', '', '') == 'Claude'
    assert eng_desc('nonsense', 'm', 'x') == 'Quick'
    assert ENG['claude'] == ('Claude on claude.ai', 'Claude')


def test_an_fp(sample):
    o = sample['stories']['o1']
    fp = an_fp(o)
    assert re.fullmatch('a[0-9a-f]{12}', fp) and an_fp(copy.deepcopy(o)) == fp
    o['an']['events'][0]['title'] = 'Edited beat'
    del o['an']['events'][1]
    o['an']['events'].append({'id': 'enew', 'pos': 0.99, 'title': 'Added'})
    assert an_fp(o) == fp
    assert an_fp({**o, 'analyzedAt': '2026-12-02T10:00:00.000Z'}) != fp
    assert an_fp({**o, 'engine': 'quick'}) != fp
    assert an_fp(None) == '' and an_fp({}) == '' and an_fp({**o, 'an': None}) == ''


def test_al_fp(sample):
    fa = sample['stories']['fa']
    fp = al_fp(fa)
    assert re.fullmatch('c[0-9a-f]{12}', fp) and al_fp(copy.deepcopy(fa)) == fp and fp != al_fp(sample['stories']['fb'])
    beat = next(iter(fa['al']['beats'].values()))
    beat['note'] = beat['note'] + ' '
    assert al_fp(fa) != fp
    fa['al']['verdict'] = 'lone \ud800 surrogate'
    assert re.fullmatch('c[0-9a-f]{12}', al_fp(fa))
    assert al_fp(None) == '' and al_fp(sample['stories']['o1']) == '' and al_fp({**fa, 'al': None}) == ''


def test_foundation_imports_only_the_standard_library():
    # -S: no site-packages on the path, so any third-party import would fail
    code = ('import sys; before = set(sys.modules); '
            'import canon_beat_mapper.example, canon_beat_mapper.errors; canon_beat_mapper.example.make_sample(); '
            "print(sorted({m.split('.')[0] for m in set(sys.modules) - before} - set(sys.stdlib_module_names)))")
    out = subprocess.run([sys.executable, '-S', '-c', code], cwd=ROOT, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "['canon_beat_mapper']"
