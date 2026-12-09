"""The 19 tests of server.md 15.3, in order, against the Python server (design 11.2), plus the body-limit and
early-answer cases of design 5.1 and a server with no credentials at all."""
from __future__ import annotations

import http.client
import json
import os
import re
import socket
import struct
import threading
import time
import urllib.error
import urllib.request

import pytest

from canon_beat_mapper.jscompat import parse_json
from canon_beat_mapper.providers.anthropic import FALLBACK_BETA, NO_KEY, NO_SDK, bump_effort, fit_effort, sdk_available
from canon_beat_mapper.server import WEB_DIR
from canon_beat_mapper.settings import format_env_value, normalize_ollama_host, parse_env, update_env_text
from tests.mocks.fake_llm import fake_reply

from .conftest import EXTRACT, SCHEMA, Resp, needs_sdk, new_client, wait_for

MIB = 1 << 20


def closed_port() -> int:
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture(autouse=True)
def reset_mocks(mocks):
    for m in mocks:
        m.set_delay(0)
    yield


# ---------------------------------------------------------------- 1-3: helpers

def test_env_parser_reads_back_what_the_writer_writes():
    values = ['plain', 'with space', 'hash#inside', 'say "hi"', "it's", 'back\\slash', 'mix "a" #b \\c \'d\'', "''",
              'a=b', '!#$%&()*+,-./:;<=>?@[]^_`{|}~']
    updates = {f'K{i}': v for i, v in enumerate(values)}
    text = update_env_text('# header\nexport K0=old # note\nOTHER=1\n', updates)
    assert parse_env(text) == {**updates, 'OTHER': '1'}
    assert text.startswith('# header\nexport K0=plain # note\nOTHER=1\n')
    assert parse_env("A='single # quoted'\nB=x # comment\n  export C = \"q\\\"\" # c\nD=\nE= # only a comment\n") == \
        {'A': 'single # quoted', 'B': 'x', 'C': 'q"', 'D': '', 'E': ''}
    assert format_env_value('simple-value') == 'simple-value'


def test_helpers_ollama_host_normalisation_and_effort_bump():
    assert normalize_ollama_host('') == 'http://127.0.0.1:11434'
    assert normalize_ollama_host('0.0.0.0:11500') == 'http://127.0.0.1:11500'
    assert normalize_ollama_host('myhost:8080') == 'http://myhost:8080'
    assert normalize_ollama_host('http://[::]:11434/') == 'http://[::1]:11434'
    assert [bump_effort(e) for e in ('low', 'medium', 'high', 'xhigh', 'max')] == ['medium', 'high', 'xhigh', 'max',
                                                                                    'max']
    no_x = {'supported': True, 'low': {'supported': True}, 'medium': {'supported': True},
            'high': {'supported': True}, 'xhigh': None, 'max': {'supported': True}}
    assert fit_effort('xhigh', no_x) == 'high'
    assert fit_effort('max', no_x) == 'max'
    assert fit_effort('high', {'supported': False}) == ''
    assert fit_effort('xhigh', None) == 'xhigh'
    assert fit_effort('', no_x) == ''


def test_fake_llm_parts_consolidation_alignment_and_beats():
    story = EXTRACT.split('<<<\n')[1].split('\n>>>')[0]
    r = fake_reply(f'PART 2 of 3, covering roughly 33% to 66%.\nSTORY TEXT:\n<<<\n{story}\n>>>')
    assert len(r['events']) == 9 and all(33 <= e['pos'] <= 66 for e in r['events'])
    assert [e['weight'] for e in r['events'][:4]] == ['minor', 'minor', 'detail', 'major']
    assert {'Romeo', 'Juliet'} <= {c['name'] for c in r['characters']}
    assert fake_reply('Consolidate them into one view\ne1 | a\ne2 | b\ne3 | c\ne4 | d\n')['major'] == ['e3']
    listing = 'OC1 Romeo\nOC2 Juliet\nO1 | a\nO2 | b\nFANFIC: "x"\nFC1 Romeo\nF1 | a\nF2 | b\nF3 | c\n'
    a = fake_reply(listing)
    assert a['charMap'] == [{'canon': 'OC1', 'fic': 'FC1'}]
    assert [(b['fic'], b['canon'], b['rel']) for b in a['beats']] == [('F1', 'O1', 'same'), ('F2', 'O2', 'altered'),
                                                                    ('F3', None, 'new')]
    assert a['omitted'] == []
    assert list(fake_reply(listing + 'Reply with ONLY the beats array.')) == ['beats']
    assert fake_reply('hello') == {'ok': True}


# ---------------------------------------------------------------- 4-19: the server

def test_config_reports_settings_and_probes_and_never_the_key(server, mocks):
    ollama = mocks[1]
    r = server.get('/api/config?probe=1')
    assert r.status == 200 and r.headers['cache-control'] == 'no-store'
    c = r.json
    assert (c['app'], c['version']) == ('canon-beat-mapper', 1)
    assert c['envFile'] == {'path': str(server.env_file), 'exists': True, 'writable': True}
    a, o = c['anthropic'], c['ollama']
    assert a['keyHint'].endswith('-key') and a['keySet'] and a['baseUrlCustom']
    assert (a['model'], a['effort']) == ('claude-opus-5-5', 'high')
    assert a['ready'] is sdk_available() and o['ready'] is True
    assert (o['host'], o['model'], o['numCtx'], o['version']) == (ollama.url, 'mock-llm:1b', 16384, '0.5.7-mock')
    assert o['models'] == ['mock-llm:1b', 'mock-llm:8b']
    assert a['checkedAt'] and o['checkedAt']
    assert c['overridden'] == []
    assert 'test-key' not in r.text


def test_guards_host_xcbm_origin_sec_fetch_site_options_unknown_paths(server):
    p = server.port
    r = server.get('/api/config', headers={'Host': f'evil.example:{p}'})
    assert (r.status, r.code) == (403, 'forbidden')
    assert server.get('/', cbm=False, headers={'Host': 'evil.example'}).status == 403
    assert server.get('/api/config', headers={'Host': f'localhost:{p}'}).status == 200
    r = server.get('/api/config', cbm=False)
    assert (r.status, r.message) == (403, 'Missing X-CBM header.')
    r = server.get('/api/config', headers={'Origin': 'http://evil.example'})
    assert (r.status, r.code) == (403, 'forbidden')
    assert server.get('/api/config', headers={'Origin': f'http://127.0.0.1:{p}'}).status == 200
    assert server.get('/api/config', headers={'Sec-Fetch-Site': 'cross-site'}).status == 403
    assert server.get('/api/config', headers={'Sec-Fetch-Site': 'same-origin'}).status == 200
    r = server.request('OPTIONS', '/api/llm')
    assert (r.status, r.message) == (403, 'Cross-origin requests are not allowed.')
    for path in ('/.env', '/canon_beat_mapper/server.py', '/canon_beat_mapper/settings.py', '/server.mjs',
                 '/app/../.env', '/%2e%2e/.env'):
        r = server.get(path, cbm=False)
        assert r.status == 404 and 'test-key' not in r.text, path
    r = server.get('/api/nope')
    assert (r.status, r.message) == (404, 'No such API route: /api/nope')
    r = server.get('/api/llm')
    assert (r.status, r.code, r.headers['allow']) == (405, 'method_not_allowed', 'POST')
    assert r.message == 'Use POST for /api/llm.'


def test_index_html_is_served_with_the_security_headers(server):
    for path in ('/', '/index.html'):
        r = server.get(path, cbm=False)
        if not os.path.isfile(os.path.join(WEB_DIR, 'index.html')):     # the page is not in the package yet
            assert (r.status, r.message) == (404, ('index.html was not found in the package '
                                                   f'({os.path.join(WEB_DIR, "index.html")}).'))
            continue
        assert r.status == 200
        assert r.headers['content-type'] == 'text/html; charset=utf-8'
        assert "script-src 'self' 'unsafe-inline'" in r.headers['content-security-policy']
        assert r.headers['x-frame-options'] == 'DENY' and r.headers['x-content-type-options'] == 'nosniff'
        assert r.headers['referrer-policy'] == 'no-referrer' and r.headers['cache-control'] == 'no-cache'
        assert '<html' in r.text
    r = server.post('/index.html', cbm=False)
    assert (r.status, r.message, r.headers['allow']) == (405, 'Use GET.', 'GET, HEAD')


def test_bodies_over_8_mb_get_413_and_invalid_llm_bodies_get_400(server):
    big = json.dumps({'provider': 'ollama', 'prompt': 'x' * (9 * MIB)}).encode()
    r = server.request('POST', '/api/llm', big, headers={'Content-Type': 'application/json'})
    assert (r.status, r.code, r.message) == (413, 'too_large', 'The request body is larger than 8 MB.')
    assert r.headers['connection'] == 'close'
    req = urllib.request.Request(f'http://127.0.0.1:{server.port}/api/llm', data=big, method='POST',
                                 headers={'x-cbm': '1', 'Content-Type': 'application/json'})
    with pytest.raises(urllib.error.HTTPError) as err:
        urllib.request.urlopen(req, timeout=30)
    assert err.value.code == 413 and json.loads(err.value.read())['error']['code'] == 'too_large'
    for body in ({'provider': 'nope', 'prompt': 'x'}, {'provider': 'ollama'},
                 {'provider': 'ollama', 'prompt': 'x', 'schema': [1]},
                 {'provider': 'anthropic', 'prompt': 'x', 'model': 'bad model!'}, '{not json'):
        r = server.post('/api/llm', body)
        assert (r.status, r.code) == (400, 'invalid'), body


def test_models_and_test(server):
    for q in ('provider=ollama', 'engine=ollama'):
        ms = server.ok('GET', f'/api/models?{q}')['models']
        assert [[m['id'], m['name'], m['family'], m['params']] for m in ms] == [
            ['mock-llm:1b', 'mock-llm:1b', 'llama', '1B'], ['mock-llm:8b', 'mock-llm:8b', 'llama', '8B']]
        assert all(isinstance(m['size'], int) for m in ms)
    claude_models = ({'models': [{'id': 'claude-opus-5-5', 'name': 'Claude Opus 5.5'}]} if sdk_available()
                     else {'models': [], 'error': NO_SDK})
    for q in ('provider=anthropic', 'engine=api'):
        assert server.ok('GET', f'/api/models?{q}') == claude_models
    for q in ('provider=x', 'engine=quick', ''):
        r = server.get(f'/api/models?{q}')
        assert (r.status, r.code) == (400, 'invalid'), q
    t = server.ok('POST', '/api/test', {'provider': 'ollama'})
    assert t['ok'] and 'Connected to Ollama' in t['message'] and t['models'] == ['mock-llm:1b', 'mock-llm:8b']
    r = server.post('/api/test', {'engine': 'api'})
    assert r.json['ok'] is sdk_available() and r.json['models'] == [] and 'test-key' not in r.text


def test_llm_with_ollama_streams_to_a_done_line(server, mocks):
    _, ollama = mocks
    r = server.llm({'provider': 'ollama', 'prompt': EXTRACT, 'system': 'Be terse.'})
    assert r['status'] == 200 and r['headers']['content-type'] == 'application/x-ndjson; charset=utf-8'
    assert r['headers']['cache-control'] == 'no-store'
    assert r['lines'][0] == {'type': 'start', 'provider': 'ollama', 'model': 'mock-llm:1b'}
    assert any(x['type'] == 'progress' and x['phase'] == 'writing' and x['chars'] > 0 for x in r['lines'])
    done = r['last']
    assert done['type'] == 'done' and len(parse_json(done['text'])['events']) == 9
    assert (done['model'], done['stopReason']) == ('mock-llm:1b', 'stop')
    assert done['usage']['input'] > 0 and done['usage']['output'] > 0 and 'warning' not in done
    sent = ollama.last()
    assert sent['body']['format'] == 'json'
    assert sent['body']['options'] == {'num_ctx': 16384, 'temperature': 0.2}
    assert sent['body']['stream'] is True and sent['body']['keep_alive'] == '10m'
    assert [m['role'] for m in sent['body']['messages']] == ['system', 'user']
    assert 'authorization' not in sent['headers']
    r = server.llm({'provider': 'ollama', 'prompt': EXTRACT, 'schema': SCHEMA, 'model': 'mock-llm:8b'})
    assert r['last']['type'] == 'done' and r['last']['model'] == 'mock-llm:8b'
    assert ollama.last()['body']['format'] == SCHEMA and ollama.last()['body']['model'] == 'mock-llm:8b'


def test_llm_with_ollama_missing_model_truncation_full_context_think_and_errors(server):
    def run(model: str, prompt: str = 'hello') -> dict:
        return server.llm({'provider': 'ollama', 'prompt': prompt, 'model': model})
    last = run('missing-model')['last']
    assert (last['type'], last['code']) == ('error', 'model_not_found')
    assert last['message'] == 'Ollama has no model "missing-model". Pull it with: ollama pull missing-model'
    last = run('length-model')['last']
    assert last['code'] == 'truncated' and 'OLLAMA_NUM_CTX' in last['message']
    last = run('full-ctx-model')['last']
    assert last['type'] == 'done' and 'context' in last['warning']
    r = run('think-model', EXTRACT)
    assert r['last']['type'] == 'done' and len(parse_json(r['last']['text'])['events']) == 9
    assert any(x['type'] == 'progress' and x['phase'] == 'thinking' for x in r['lines'])
    assert run('error-model', EXTRACT)['last']['code'] == 'api_error'


@needs_sdk
def test_llm_with_anthropic_schema_effort_fallback_and_deep(server, mocks):
    claude, _ = mocks
    r = server.llm({'provider': 'anthropic', 'prompt': EXTRACT, 'system': 'Be terse.', 'schema': SCHEMA})
    assert r['lines'][0] == {'type': 'start', 'provider': 'anthropic', 'model': 'claude-opus-5-5'}
    assert {x['phase'] for x in r['lines'] if x['type'] == 'progress'} == {'thinking', 'writing'}
    done = r['last']
    assert done['type'] == 'done' and len(parse_json(done['text'])['events']) == 9
    assert (done['stopReason'], done['model']) == ('end_turn', 'claude-opus-5-5')
    assert done['usage']['input'] > 0 and done['usage']['output'] > 0
    body, headers = claude.last()['body'], claude.last()['headers']
    assert body['output_config'] == {'effort': 'high', 'format': {'type': 'json_schema', 'schema': SCHEMA}}
    assert body['fallbacks'] == 'default' and FALLBACK_BETA in headers['anthropic-beta']
    assert (body['model'], body['max_tokens'], body['system'], body['stream']) == ('claude-opus-5-5', 64000,
                                                                                 'Be terse.', True)
    assert not {'temperature', 'top_p', 'top_k', 'thinking', 'betas'} & set(body)
    r = server.llm({'provider': 'anthropic', 'prompt': 'hello', 'deep': True})
    assert parse_json(r['last']['text']) == {'ok': True}
    assert claude.last()['body']['output_config'] == {'effort': 'xhigh'}
    server.llm({'provider': 'anthropic', 'prompt': 'hello', 'deep': True, 'model': 'claude-sonnet-4-6'})
    assert claude.last()['body']['output_config'] == {'effort': 'high'}
    server.llm({'provider': 'anthropic', 'prompt': 'hello', 'model': 'claude-haiku-4-5'})
    assert 'output_config' not in claude.last()['body']
    server.llm({'provider': 'anthropic', 'prompt': 'hello', 'model': 'claude-haiku-5-5'})
    assert 'fallbacks' not in claude.last()['body'] and 'anthropic-beta' not in claude.last()['headers']


@needs_sdk
def test_llm_with_anthropic_missing_model_refusal_truncation_retry(server, mocks):
    claude, _ = mocks
    def run(model: str | None = None) -> dict:
        return server.llm({'provider': 'anthropic', 'prompt': 'hello', **({'model': model} if model else {})})
    assert run('missing-model')['last']['code'] == 'model_not_found'
    last = run('refuse-model')['last']
    assert last['code'] == 'refused' and 'cyber' in last['message']
    assert run('truncate-model')['last']['code'] == 'truncated'
    claude.fail_next(529)
    r = run()
    retry = next(x for x in r['lines'] if x['type'] == 'retry')
    assert retry['attempt'] == 1 and retry['waitMs'] > 0
    assert r['last']['type'] == 'done'


@needs_sdk
def test_a_wrong_claude_api_key_gives_an_auth_error_line(server):
    c = server.ok('POST', '/api/settings', {'anthropic': {'apiKey': 'wrong-key-123'}})
    assert c['anthropic']['keyHint'] == '…-123' and c['anthropic']['ready'] is False
    assert 'wrong-key-123' not in json.dumps(c, ensure_ascii=False)
    r = server.llm({'provider': 'anthropic', 'prompt': 'hello'})
    assert (r['last']['type'], r['last']['code']) == ('error', 'auth')
    assert not any('wrong-key-123' in json.dumps(x, ensure_ascii=False) for x in r['lines'])
    c = server.ok('POST', '/api/settings', {'anthropic': {'apiKey': 'test-key'}})
    assert c['anthropic']['ready'] is True


def test_ollama_host_at_a_closed_port_gives_unreachable(server, mocks):
    _, ollama = mocks
    url = f'http://127.0.0.1:{closed_port()}'
    c = server.ok('POST', '/api/settings', {'ollama': {'host': url}})
    assert c['ollama']['host'] == url and c['ollama']['ready'] is False and 'ollama serve' in c['ollama']['error']
    last = server.llm({'provider': 'ollama', 'prompt': 'hello'})['last']
    assert last['code'] == 'unreachable'
    assert last['message'] == f"Can't reach Ollama at {url}. Is it running? Start it with: ollama serve"
    assert server.ok('POST', '/api/settings', {'ollama': {'host': ollama.url}})['ollama']['ready'] is True


def test_settings_keep_other_lines_write_0600_validate_and_never_echo_the_key(server, mocks):
    ollama = mocks[1]
    key = 'sk-secret_"#key"'
    r = server.post('/api/settings', {
        'anthropic': {'model': 'claude-sonnet-4-6', 'effort': 'max', 'apiKey': key},
        'ollama': {'host': ollama.url, 'model': 'mock-llm:8b', 'numCtx': 8192, 'concurrency': 2}})
    assert r.status == 200 and r.headers['cache-control'] == 'no-store'
    a, o = r.json['anthropic'], r.json['ollama']
    assert (a['model'], a['effort'], a['keyHint']) == ('claude-sonnet-4-6', 'max', '…key"')
    assert (o['model'], o['numCtx'], o['concurrency']) == ('mock-llm:8b', 8192, 2)
    assert 'sk-secret' not in r.text
    text = server.env_file.read_text('utf-8')
    lines = text.split('\n')
    assert lines[:4] == ['# Canon Beat Mapper test settings', '# a comment that must survive',
                         'FOO=bar # an unknown key with a comment', '']
    assert 'UNRELATED="keep me"' in lines and lines[6] == f'export OLLAMA_HOST={ollama.url}'
    assert 'OLLAMA_MODEL=mock-llm:8b' in lines
    assert parse_env(text)['ANTHROPIC_API_KEY'] == key
    assert os.stat(server.env_file).st_mode & 0o777 == 0o600
    assert not [f for f in os.listdir(server.env_file.parent) if f.endswith('.tmp')]
    before = server.env_file.read_bytes()
    for body in ({'anthropic': {'model': 'a\nb'}}, {'ollama': {'model': 'x\r'}},
                 {'anthropic': {'apiKey': 'abc\u0000defghij'}}, {'anthropic': {'apiKey': 'short'}},
                 {'anthropic': {'apiKey': 'has a space'}}, {'anthropic': {'effort': 'extreme'}},
                 {'anthropic': {'baseUrl': 'ftp://x'}}, {'ollama': {'host': 'not a url'}}, {'ollama': {'numCtx': 10}},
                 {'ollama': {'numCtx': 2048.5}}, {'ollama': {'concurrency': 9}}, {'anthropic': {'model': 'bad model'}},
                 {'ollama': 'x'}):
        r = server.post('/api/settings', body)
        assert (r.status, r.code) == (400, 'invalid'), body
    assert server.env_file.read_bytes() == before
    c = server.ok('POST', '/api/settings', {'anthropic': {'clearKey': True}})
    assert c['anthropic']['keySet'] is False
    assert '\nANTHROPIC_API_KEY=\n' in server.env_file.read_text('utf-8')
    c = server.ok('POST', '/api/settings', {
        'anthropic': {'model': 'claude-opus-5-5', 'effort': 'high', 'apiKey': 'test-key'},
        'ollama': {'model': 'mock-llm:1b', 'numCtx': 16384, 'concurrency': 1}})
    assert c['anthropic']['ready'] is sdk_available() and c['ollama']['ready'] is True


def test_editing_env_by_hand_is_picked_up_on_the_next_request(server):
    text = server.env_file.read_text('utf-8')
    assert 'OLLAMA_MODEL=mock-llm:1b' in text
    server.env_file.write_text(text.replace('OLLAMA_MODEL=mock-llm:1b', 'OLLAMA_MODEL=mock-llm:8b'), 'utf-8')
    assert server.ok('GET', '/api/config')['ollama']['model'] == 'mock-llm:8b'
    server.env_file.write_text(text, 'utf-8')
    assert server.ok('GET', '/api/config')['ollama']['model'] == 'mock-llm:1b'


def test_closing_the_client_request_aborts_the_upstream_ollama_call(server, mocks):
    _, ollama = mocks
    ollama.set_delay(200)
    r = server.llm({'provider': 'ollama', 'prompt': EXTRACT}, on_line=lambda line, _: line['type'] == 'progress')
    assert r['aborted']
    wait_for(lambda: ollama.last()['aborted'] and not ollama.last()['finished'], 5, 'the mock to see the abort')


def test_with_ollama_concurrency_1_a_second_call_is_queued(server, mocks):
    _, ollama = mocks
    ollama.set_delay(300)
    started = threading.Event()
    results: dict = {}

    def first() -> None:
        results['a'] = server.llm({'provider': 'ollama', 'prompt': 'hello'},
                                  on_line=lambda line, _: line['type'] == 'start' and started.set() and False)
    t = threading.Thread(target=first)
    t.start()
    assert started.wait(10)
    b = server.llm({'provider': 'ollama', 'prompt': 'hello'})
    t.join(30)
    assert b['lines'][0] == {'type': 'queued', 'ahead': 1}
    assert b['lines'][1]['type'] == 'start' and b['last']['type'] == 'done'
    assert results['a']['last']['type'] == 'done'
    assert not any(x['type'] == 'queued' for x in results['a']['lines'])


def test_without_an_env_file_shell_variables_override_and_settings_start_from_the_example(mocks, make_server):
    _, ollama = mocks
    srv = make_server(None, {'OLLAMA_HOST': ollama.url, 'OLLAMA_NUM_CTX': '4096', 'OLLAMA_IDLE_TIMEOUT_SEC': '1'})
    c = srv.ok('GET', '/api/config?probe=1')
    assert c['overridden'] == ['OLLAMA_HOST', 'OLLAMA_NUM_CTX', 'OLLAMA_IDLE_TIMEOUT_SEC']
    assert c['envFile']['exists'] is False
    assert (c['ollama']['numCtx'], c['ollama']['model']) == (4096, '')
    a = c['anthropic']
    assert (a['keySet'], a['keyHint']) == (False, '')
    if a['sdk']:
        assert a['ready'] is False and 'No ANTHROPIC_API_KEY in .env' in a['error']
    last = srv.llm({'provider': 'ollama', 'prompt': 'hello'})['last']
    assert last['code'] == 'model_not_found' and 'Choose an Ollama model in Engine settings' in last['message']
    if a['sdk']:
        assert srv.llm({'provider': 'anthropic', 'prompt': 'hello'})['last']['code'] == 'no_key'
    c = srv.ok('POST', '/api/settings', {'ollama': {'model': 'mock-llm:1b', 'numCtx': 8192}})
    assert srv.env_file.exists() and c['ollama']['numCtx'] == 4096 and c['ollama']['model'] == 'mock-llm:1b'
    text = srv.env_file.read_text('utf-8')
    assert '# Claude model ID.\nANTHROPIC_MODEL=claude-opus-5-5\n' in text and '\nOLLAMA_NUM_CTX=8192\n' in text
    assert os.stat(srv.env_file).st_mode & 0o777 == 0o600
    assert srv.llm({'provider': 'ollama', 'prompt': 'hello'})['last']['type'] == 'done'
    ollama.set_delay(1500)
    last = srv.llm({'provider': 'ollama', 'prompt': 'hello'})['last']
    assert last['code'] == 'timeout' and 'OLLAMA_IDLE_TIMEOUT_SEC' in last['message']
    out = srv.output()
    assert 'Canon Beat Mapper is running at http://127.0.0.1:' in out
    assert 'Ollama: ready' in out
    assert 'Claude API: not ready' in out or 'Claude API: not available' in out


# ---------------------------------------------------------------- added for the Python server (design 11.2)

def test_a_70_mb_import_gets_413(server):
    r = server.request('POST', f'/api/import?client={new_client()}', b'x' * (70 * MIB))
    assert (r.status, r.code, r.message) == (413, 'too_large', 'The request body is larger than 64 MB.')


@pytest.mark.parametrize('method, path, headers, status', [
    ('POST', '/api/nope', {'x-cbm': '1'}, 404),
    ('POST', '/api/config', {}, 403),
    ('PUT', '/api/config', {'x-cbm': '1'}, 405),
])
def test_an_answer_sent_before_the_body_was_read_closes_the_connection(server, method, path, headers, status):
    conn = http.client.HTTPConnection('127.0.0.1', server.port, timeout=10)
    conn.request(method, path, body=b'{"client": "x", "pad": "' + b'y' * 5000 + b'"}',
                 headers={'Content-Type': 'application/json', **headers})
    r = conn.getresponse()
    first = Resp(r.status, r.headers, r.read())
    assert first.status == status and first.json and first.headers['connection'] == 'close'
    conn.request('GET', '/api/config', headers={'x-cbm': '1'})     # http.client reconnects after the close
    r = conn.getresponse()
    second = Resp(r.status, r.headers, r.read())
    conn.close()
    assert second.status == 200 and second.json['app'] == 'canon-beat-mapper'


def test_a_request_pipelined_after_an_early_answer_is_not_read_from_the_leftover_body(server):
    body = b'{"client": "x", "pad": "GET /api/config HTTP/1.1\\r\\n"}'
    raw = (f'POST /api/nope HTTP/1.1\r\nHost: 127.0.0.1:{server.port}\r\nx-cbm: 1\r\n'
           f'Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n').encode() + body + \
          f'GET /api/config HTTP/1.1\r\nHost: 127.0.0.1:{server.port}\r\nx-cbm: 1\r\n\r\n'.encode()
    with socket.create_connection(('127.0.0.1', server.port), timeout=10) as s:
        s.sendall(raw)
        data = b''
        while chunk := s.recv(65536):
            data += chunk
    assert data.count(b'HTTP/1.1 ') == 1
    assert data.startswith(b'HTTP/1.1 404 ') and b'No such API route: /api/nope' in data


def test_a_malformed_request_gets_a_json_400(server):
    with socket.create_connection(('127.0.0.1', server.port), timeout=10) as s:
        s.sendall(b'GARBAGE\r\n\r\n')
        data = b''
        while chunk := s.recv(65536):
            data += chunk
    head, _, body = data.partition(b'\r\n\r\n')
    assert head.startswith(b'HTTP/1.1 400 ') and json.loads(body)['error']['code'] == 'invalid'


def test_a_kept_alive_connection_reset_by_the_client_prints_no_traceback(server):
    """A browser can reset an idle kept-alive connection (a tab closed or reloaded); the program says nothing."""
    seen = len(server.output())
    for _ in range(2):
        s = socket.create_connection(('127.0.0.1', server.port), timeout=10)
        s.sendall(f'GET /api/config HTTP/1.1\r\nHost: 127.0.0.1:{server.port}\r\nx-cbm: 1\r\n\r\n'.encode())
        data = b''
        while b'\r\n\r\n' not in data or len(data.partition(b'\r\n\r\n')[2]) < int(
                re.search(rb'(?i)\r\ncontent-length: *(\d+)', data)[1]):
            data += s.recv(65536)         # the whole answer: the handler then waits for the next request
        assert data.startswith(b'HTTP/1.1 200 ')
        time.sleep(0.1)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack('ii', 1, 0))
        s.close()                    # an RST while the handler waits for the next request line
    assert server.get('/api/config').status == 200
    time.sleep(0.5)                  # the handler threads see the resets at once; give them time to print
    assert 'Traceback' not in server.output()[seen:] and 'ConnectionResetError' not in server.output()[seen:]


def test_no_credentials_in_production_form(mocks, make_server):
    claude, ollama = mocks
    env = f'ANTHROPIC_BASE_URL={claude.url}\nOLLAMA_HOST={ollama.url}\nOLLAMA_MODEL=mock-llm:1b\n'
    srv = make_server(env, {'ANTHROPIC_CONFIG_DIR': None})
    a = srv.ok('GET', '/api/config?probe=1')['anthropic']
    if not a['sdk']:
        pytest.skip('needs the anthropic package')
    assert a['ready'] is False and a['error'] == NO_KEY
    client = new_client()
    made = srv.ok('POST', '/api/projects', {'client': client, 'title': 'Romeo', 'text': 'Romeo meets Juliet.',
                                            'analyse': {'eng': 'api'}})
    jid = made['job']['job']['id']
    job = wait_for(lambda: next((j for j in srv.ok('GET', '/api/jobs')['jobs']
                                 if j['id'] == jid and j['status'] == 'failed'), None), 15, 'the job to fail')
    assert job['errCode'] == 'no_key'
