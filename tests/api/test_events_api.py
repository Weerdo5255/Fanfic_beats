"""The event stream (design 6, 11.2): the first lines, project events, pings, one stream per client, no lost or
reordered events for streams that connect while a job runs, and shutdown with a stream open."""
from __future__ import annotations

import threading
import time

from .conftest import STORY, needs_sdk, new_client, wait_for


def create(server, client: str) -> dict:
    return server.ok('POST', '/api/projects', {'client': client, 'title': 'Romeo', 'text': STORY})


def test_the_first_lines_and_headers(server, client):
    ev = server.events(client)
    assert ev.status == 200
    assert ev.headers['content-type'] == 'application/x-ndjson; charset=utf-8'
    assert ev.headers['cache-control'] == 'no-store' and ev.headers['x-content-type-options'] == 'nosniff'
    assert ev.headers['x-accel-buffering'] == 'no' and ev.headers['transfer-encoding'] == 'chunked'
    ev.wait('jobs')
    hello, config, projects, jobs = ev.lines[:4]
    assert [e['type'] for e in ev.lines[:4]] == ['hello', 'config', 'projects', 'jobs']
    assert hello['clientId'] == client and hello['serverVersion'] == '2.0.0'
    assert isinstance(hello['now'], int) and hello['started'].endswith('Z')
    assert config['app'] == 'canon-beat-mapper' and 'test-key' not in str(config)
    assert projects['list'] == server.ok('GET', '/api/projects')['projects']
    assert set(jobs) == {'type', 'now', 'seq', 'paused', 'conc', 'jobs'}
    ev.close()
    assert server.get('/api/events').message == 'Missing client id.'
    assert server.get(f'/api/events?client={client}', cbm=False).status == 403
    assert server.request('POST', f'/api/events?client={client}').status == 405


def test_project_events_carry_changed_and_by(server, client):
    ev = server.events(client)
    ev.wait('jobs')
    made = create(server, client)
    pid, sid = made['pid'], made['result']['sid']
    e = ev.wait(lambda e: e['type'] == 'project' and e['pid'] == pid)
    assert (e['rev'], e['changed'], e['by']) == (1, [sid], client) and 'job' not in e
    ev.wait(lambda e: e['type'] == 'projects' and any(p['id'] == pid for p in e['list']))
    jid = server.ok('POST', '/api/jobs', {'client': client, 'kind': 'analyse', 'pid': pid, 'sid': sid,
                                          'eng': 'quick'})['job']['id']
    e = ev.wait(lambda e: e['type'] == 'project' and e.get('job') == jid)
    assert (e['rev'], e['changed'], e['jobKind']) == (2, [sid], 'analyse') and 'by' not in e
    ev.wait(lambda e: e['type'] == 'jobEnded' and e['job']['id'] == jid)
    r = server.request('DELETE', f'/api/projects/{pid}?client={client}')
    assert r.status == 200
    e = ev.wait(lambda e: e['type'] == 'project' and e['pid'] == pid and e.get('deleted'))
    assert e['by'] == client
    ev.close()


def test_a_ping_after_a_quiet_spell(mocks, make_server):
    srv = make_server(None, {'CBM_TEST_PING_S': '1'})
    ev = srv.events(new_client())
    ev.wait('jobs')
    t0 = time.monotonic()
    ping = ev.wait('ping', 5)
    assert 0.5 < time.monotonic() - t0 < 4 and isinstance(ping['now'], int)
    ev.close()


def test_a_second_stream_of_the_same_client_ends_the_first(server, client):
    first = server.events(client)
    first.wait('jobs')
    second = server.events(client)
    second.wait('jobs')
    assert first.ended.wait(3)
    assert not second.ended.is_set()
    marker = create(server, client)['pid']
    second.wait(lambda e: e['type'] == 'project' and e['pid'] == marker)
    second.close()
    first.close()


def test_streams_that_connect_while_jobs_run_miss_nothing(server, mocks, client):
    _, ollama = mocks
    made = create(server, client)
    pid = made['pid']
    for _ in range(4):
        server.ok('POST', f'/api/projects/{pid}/ops/add_fanfic', {'client': client, 'title': 'F', 'text': STORY})
    ref = server.events(client)
    ref.wait('jobs')
    ollama.set_delay(5)                     # each job streams for a while, so progress events flow
    bulk = server.ok('POST', '/api/jobs/bulk', {'client': client, 'pid': pid, 'which': 'unanalysed', 'eng': 'ollama'})
    assert bulk['n'] == 5
    ref.wait(lambda e: e['type'] == 'progress')
    streams = []

    def connect() -> None:
        streams.append(server.events(new_client()))
    threads = [threading.Thread(target=connect) for _ in range(10)]
    for t in threads:
        t.start()
        time.sleep(0.02)
    for t in threads:
        t.join()
    for jid in bulk['ids']:
        ref.wait(lambda e, jid=jid: e['type'] == 'jobEnded' and e['job']['id'] == jid, 60)
    ollama.set_delay(0)
    marker = server.ok('POST', f'/api/projects/{pid}/ops/rename', {'client': client, 'name': 'Marker'})['rev']

    def is_marker(e: dict) -> bool:
        return e['type'] == 'project' and e['pid'] == pid and e['rev'] == marker
    ref.wait(is_marker)
    for s in streams:
        s.wait(is_marker)
    published = [e for e in ref.lines[4:] if e['type'] != 'ping']
    for s in streams:
        assert [e['type'] for e in s.lines[:4]] == ['hello', 'config', 'projects', 'jobs']
        later = [e for e in s.lines[4:] if e['type'] != 'ping']
        end = next(i for i, e in enumerate(later) if is_marker(e))
        later = later[:end + 1]
        start = published.index(later[0])
        assert later == published[start:published.index(later[-1]) + 1]      # nothing lost, nothing reordered
        seqs = [e['seq'] for e in later if e['type'] in ('jobs', 'progress')]
        assert len(seqs) > 3
        assert seqs == sorted(set(seqs))      # strictly increasing: lines older than the snapshot come first
        s.close()
    ref.close()


@needs_sdk
def test_shutdown_with_a_stalled_claude_job_and_an_open_stream(mocks, make_server):
    claude, ollama = mocks
    env = f'ANTHROPIC_BASE_URL={claude.url}\nANTHROPIC_API_KEY=test-key\nOLLAMA_HOST={ollama.url}\n'
    srv = make_server(env)
    client = new_client()
    claude.set_stall(1, 30)
    try:
        made = create(srv, client)
        before = claude.requests()
        jid = srv.ok('POST', '/api/jobs', {'client': client, 'kind': 'analyse', 'pid': made['pid'],
                                           'sid': made['result']['sid'], 'eng': 'api'})['job']['id']
        wait_for(lambda: claude.requests() > before, 10, 'the Claude request')
        ev = srv.events(client)
        ev.wait('jobs')
        t0 = time.monotonic()
        assert srv.stop() == 0
        assert time.monotonic() - t0 < 3
        assert ev.ended.wait(2)
        wait_for(lambda: claude.last()['aborted'], 5, 'the mock to see the request end')
        srv.start()
        j = next(j for j in srv.ok('GET', '/api/jobs')['jobs'] if j['id'] == jid)
        assert j['attempts'] <= 1
    finally:
        claude.set_stall(0, 0)
        srv.ok('POST', '/api/queue', {'client': client, 'paused': True})
