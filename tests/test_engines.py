"""engines: probes, engine states and defaults (D8, D21), the config payload (5.6), model lists and connection tests
(server.md 6.8.1-6.8.3, 12; server tests 4, 8, 13, 14 and 19 at the Engines level), with and without the SDK."""
from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

import pytest

from canon_beat_mapper.engines import Engines
from canon_beat_mapper.jscompat import js_json, now_ms
from canon_beat_mapper.providers import anthropic as claude
from canon_beat_mapper.settings import Settings, format_env_value
from canon_beat_mapper.store import DataDir, Prefs
from tests.mocks.mock_anthropic import KEY, start_mock_anthropic
from tests.mocks.mock_ollama import start_mock_ollama

needs_sdk = pytest.mark.skipif(not claude.sdk_available(), reason='the anthropic package is not installed')


@pytest.fixture(scope='module')
def cm():
    mock = start_mock_anthropic()
    yield mock
    mock.close()


@pytest.fixture(scope='module')
def om():
    mock = start_mock_ollama()
    yield mock
    mock.close()


@pytest.fixture(autouse=True)
def _fresh_clients(monkeypatch):
    for k in [k for k in os.environ if k.startswith('ANTHROPIC_')]:
        monkeypatch.delenv(k)
    monkeypatch.setattr(claude, '_effort_caps', {})
    claude.clear_clients()
    yield
    claude.clear_clients()


class Setup:
    """Settings in their own folder, real Prefs in a data folder, and a publish counter."""

    def __init__(self, tmp_path: Path, values: dict[str, str], shell: dict[str, str] | None = None) -> None:
        folder = Path(tempfile.mkdtemp(dir=tmp_path))
        self.env = folder / '.env'
        self.write(values)
        self.settings = Settings(str(self.env), {}, shell or {})
        self.data = folder / 'data'
        self.prefs = Prefs(DataDir(str(self.data)))
        self.published = 0
        self.engines = Engines(self.settings, self.prefs, self._publish)

    def _publish(self) -> None:
        self.published += 1

    def write(self, values: dict[str, str]) -> None:
        self.env.write_text(''.join(f'{k}={format_env_value(v)}\n' for k, v in values.items()), encoding='utf-8')
        os.utime(self.env, ns=(time.time_ns(), time.time_ns()))

    def probe_all(self) -> None:
        for p in ('anthropic', 'ollama'):
            self.engines.probe(p, now_ms()).result(10)


def both(cm, om, **extra: str) -> dict[str, str]:
    return {'ANTHROPIC_BASE_URL': cm.url, 'ANTHROPIC_API_KEY': KEY, 'OLLAMA_HOST': om.url,
            'OLLAMA_MODEL': 'mock-llm:1b', **extra}


def closed_url() -> str:
    import socket
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return f'http://127.0.0.1:{port}'


# ---------------------------------------------------------------- the config payload

@needs_sdk
def test_config_payload(tmp_path, cm, om):
    s = Setup(tmp_path, both(cm, om))
    s.probe_all()
    c = s.engines.config_payload()
    assert list(c) == ['app', 'version', 'serverVersion', 'envFile', 'anthropic', 'ollama', 'overridden', 'engines',
                       'defaults', 'prefs', 'dataDir']
    assert (c['app'], c['version'], c['serverVersion']) == ('canon-beat-mapper', 1, '2.0.0')
    assert c['envFile'] == {'path': str(s.env), 'exists': True, 'writable': True}
    a = c['anthropic']
    assert list(a) == ['keySet', 'keyHint', 'model', 'effort', 'baseUrlCustom', 'ready', 'error', 'checkedAt', 'sdk']
    assert a['keySet'] and a['keyHint'] == '…-key' and a['baseUrlCustom'] and a['sdk']
    assert (a['model'], a['effort'], a['ready'], a['error']) == ('claude-opus-5-5', 'high', True, '')
    o = c['ollama']
    assert list(o) == ['host', 'model', 'numCtx', 'keySet', 'concurrency', 'ready', 'error', 'models', 'version',
                       'checkedAt']
    assert (o['host'], o['model'], o['numCtx'], o['keySet'], o['concurrency']) == (om.url, 'mock-llm:1b', 16384,
                                                                                   False, 1)
    assert (o['ready'], o['version'], o['models']) == (True, '0.5.7-mock', ['mock-llm:1b', 'mock-llm:8b'])
    assert a['checkedAt'] and o['checkedAt']
    assert c['overridden'] == []
    assert c['engines'] == {'api': {'ok': True}, 'ollama': {'ok': True}, 'quick': {'ok': True}}
    assert c['defaults'] == {'eng': 'api', 'model': ''}
    assert c['prefs'] == {'engine': '', 'models': {'api': '', 'ollama': ''}}
    assert c['dataDir'] == str(s.data)
    assert KEY not in js_json(c)


def test_config_payload_without_the_sdk(tmp_path, om, monkeypatch):
    monkeypatch.setattr(claude, 'sdk_available', lambda: False)
    s = Setup(tmp_path, {'ANTHROPIC_API_KEY': 'sk-some-key', 'OLLAMA_HOST': om.url, 'OLLAMA_MODEL': 'mock-llm:1b'})
    s.probe_all()
    c = s.engines.config_payload()
    assert c['anthropic']['sdk'] is False
    assert (c['anthropic']['ready'], c['anthropic']['error']) == (False, claude.NO_SDK)
    assert c['engines']['api'] == {'ok': False, 'why': 'needs the anthropic package'}
    assert c['defaults'] == {'eng': 'ollama', 'model': ''}
    assert s.engines.models('api') == {'models': [], 'error': claude.NO_SDK}
    assert s.engines.test('api') == {'ok': False, 'message': claude.NO_SDK, 'models': []}


def test_missing_env_file(tmp_path, om):
    s = Setup(tmp_path, {}, shell={'OLLAMA_HOST': om.url, 'OLLAMA_NUM_CTX': '4096', 'OLLAMA_IDLE_TIMEOUT_SEC': '1'})
    s.env.unlink()
    s.probe_all()
    c = s.engines.config_payload()
    assert c['overridden'] == ['OLLAMA_HOST', 'OLLAMA_NUM_CTX', 'OLLAMA_IDLE_TIMEOUT_SEC']
    assert c['envFile']['exists'] is False and c['envFile']['writable'] is True
    assert (c['ollama']['numCtx'], c['ollama']['model'], c['ollama']['ready']) == (4096, '', True)
    assert (c['anthropic']['keySet'], c['anthropic']['keyHint']) == (False, '')
    if claude.sdk_available():
        assert c['anthropic']['ready'] is False
    assert c['engines']['api'] == {'ok': False, 'why': 'needs the anthropic package' if not claude.sdk_available()
                                   else 'no API key'}
    assert c['engines']['ollama'] == {'ok': True}
    assert c['defaults']['eng'] == 'quick'                    # Ollama runs, but no model is set anywhere


# ---------------------------------------------------------------- states and defaults

@needs_sdk
def test_engine_states(tmp_path, cm, om):
    fresh = Setup(tmp_path, both(cm, om))
    assert fresh.engines.states() == {'api': {'ok': True}, 'ollama': {'ok': True}, 'quick': {'ok': True}}
    no_key = Setup(tmp_path, {'ANTHROPIC_BASE_URL': cm.url})
    assert no_key.engines.states()['api'] == {'ok': False, 'why': 'no API key'}
    bad = Setup(tmp_path, both(cm, om, ANTHROPIC_API_KEY='wrong-key-123', OLLAMA_HOST=closed_url()))
    bad.probe_all()
    assert bad.engines.states() == {'api': {'ok': False, 'why': 'key not working'},
                                    'ollama': {'ok': False, 'why': 'not reachable'}, 'quick': {'ok': True}}
    assert bad.engines.default_engine() == 'quick'
    c = bad.engines.config_payload()
    assert c['anthropic']['keyHint'] == '…-123' and 'wrong-key-123' not in js_json(c)
    assert c['anthropic']['error'] == ('The Claude API rejected the API key (HTTP 401). Check ANTHROPIC_API_KEY in '
                                       'Engine settings.')
    assert 'ollama serve' in c['ollama']['error']


@needs_sdk
def test_default_engine(tmp_path, cm, om):
    s = Setup(tmp_path, both(cm, om))
    e = s.engines
    assert e.default_engine() == 'api'
    s.prefs.set(engine='ollama')
    assert e.defaults() == {'eng': 'ollama', 'model': ''}
    s.prefs.set(engine='quick')
    assert e.default_engine() == 'quick'
    s.prefs.set(engine='claude')                              # never a valid stored engine
    assert e.default_engine() == 'api'
    s.write(both(cm, om, OLLAMA_MODEL=''))
    s.prefs.set(engine='ollama')
    assert e.default_engine() == 'api'                        # Ollama has no model anywhere
    s.prefs.set(models={'api': 'claude-x', 'ollama': 'mock-llm:8b'})
    assert e.defaults() == {'eng': 'ollama', 'model': 'mock-llm:8b'}
    assert (e.default_model('api'), e.default_model('quick')) == ('claude-x', '')
    assert (e.server_model('api'), e.server_model('ollama'), e.server_model('quick')) == ('claude-opus-5-5', '', '')


def test_remember(tmp_path, om):
    s = Setup(tmp_path, {'OLLAMA_HOST': om.url})
    s.engines.remember('ollama', 'mock-llm:8b')
    assert s.prefs.get()['engine'] == 'ollama' and s.prefs.get()['models']['ollama'] == 'mock-llm:8b'
    assert s.published == 1
    s.engines.remember('ollama', 'mock-llm:8b')               # no change, nothing published
    s.engines.remember('quick', '')                           # the quick engine is never remembered
    assert s.published == 1 and s.prefs.get()['engine'] == 'ollama'


# ---------------------------------------------------------------- model lists and connection tests

@needs_sdk
def test_models(tmp_path, cm, om):
    s = Setup(tmp_path, both(cm, om))
    assert s.engines.models('api') == {'models': [{'id': 'claude-opus-5-5', 'name': 'Claude Opus 5.5'}]}
    got = s.engines.models('ollama')['models']
    assert [m['id'] for m in got] == ['mock-llm:1b', 'mock-llm:8b']
    bad = Setup(tmp_path, both(cm, om, ANTHROPIC_API_KEY='wrong-key-123', OLLAMA_HOST=closed_url()))
    r = bad.engines.models('api')
    assert r['models'] == [] and r['error'].startswith('The Claude API rejected the API key')
    r = bad.engines.models('ollama')
    assert r['models'] == [] and 'ollama serve' in r['error']


@needs_sdk
def test_connection_tests(tmp_path, cm, om):
    s = Setup(tmp_path, both(cm, om))
    assert s.engines.test('ollama') == {
        'ok': True, 'message': f'Connected to Ollama 0.5.7-mock at {om.url}, with 2 models installed. "mock-llm:1b" is '
                               'ready.', 'models': ['mock-llm:1b', 'mock-llm:8b']}
    assert s.engines.test('api') == {'ok': True, 'message': f'Connected to the Claude API at {cm.url}, using the API '
                                                            'key ending -key.', 'models': []}
    s.write(both(cm, om, OLLAMA_MODEL=''))
    assert s.engines.test('ollama')['message'].endswith('2 models installed. Choose a model in Engine settings.')
    s.write(both(cm, om, OLLAMA_MODEL='other'))
    assert s.engines.test('ollama')['message'].endswith(' "other" is not installed. Pull it with: ollama pull other')
    s.write(both(cm, om, OLLAMA_MODEL='mock-llm'))
    assert s.engines.test('ollama')['message'].endswith('installed. "mock-llm" is not installed. Pull it with: '
                                                        'ollama pull mock-llm')
    s.write(both(cm, om, ANTHROPIC_API_KEY='wrong-key-123', OLLAMA_HOST=closed_url()))
    r = s.engines.test('api')
    assert r['ok'] is False and r['message'].startswith('The Claude API rejected the API key')
    r = s.engines.test('ollama')
    assert r['ok'] is False and 'ollama serve' in r['message'] and r['models'] == []


# ---------------------------------------------------------------- probes and settings changes

def test_probe_reuses_the_one_in_flight(tmp_path, om):
    s = Setup(tmp_path, {'OLLAMA_HOST': om.url})
    s.engines.probe('anthropic').result(10)                   # no key: settles at once
    om.set_header_delay(0.5)
    try:
        first = s.engines.probe('ollama')
        assert s.engines.probe('ollama') is first
        newer = s.engines.probe('ollama', now_ms() + 1)
        assert newer is not first
        newer.result(10)
        first.result(10)
    finally:
        om.set_header_delay(0)
    assert s.engines.config_payload()['ollama']['ready'] is True


def test_settings_change_probes_again(tmp_path, om):
    s = Setup(tmp_path, {'OLLAMA_HOST': om.url, 'OLLAMA_MODEL': 'mock-llm:1b'})
    s.settings.on_change = s.engines.settings_changed
    s.probe_all()
    assert s.engines.states()['ollama'] == {'ok': True}
    published = s.published
    dead = closed_url()
    s.write({'OLLAMA_HOST': dead, 'OLLAMA_MODEL': 'mock-llm:1b'})
    s.settings.config()                                       # sees the change: on_change -> settings_changed
    assert s.published > published
    deadline = time.monotonic() + 10
    while s.engines.states()['ollama']['ok'] and time.monotonic() < deadline:
        time.sleep(0.02)
    assert s.engines.states()['ollama'] == {'ok': False, 'why': 'not reachable'}

    s.write({'OLLAMA_HOST': dead, 'OLLAMA_MODEL': 'mock-llm:1b', 'OLLAMA_CONCURRENCY': '2'})
    before = s.engines.config_payload()['ollama']['checkedAt']
    s.settings.config()                                       # not a connection change: no new probe
    assert s.engines.config_payload()['ollama']['checkedAt'] == before


def test_refresh_stale(tmp_path, om):
    s = Setup(tmp_path, {'OLLAMA_HOST': om.url})
    s.engines.refresh_stale()
    deadline = time.monotonic() + 10
    while s.engines.config_payload()['ollama']['checkedAt'] is None and time.monotonic() < deadline:
        time.sleep(0.02)
    checked = s.engines.config_payload()['ollama']['checkedAt']
    assert checked is not None
    n = om.count('/api/tags')
    s.engines.refresh_stale()                                 # checked just now: not probed again
    time.sleep(0.1)
    assert om.count('/api/tags') == n
