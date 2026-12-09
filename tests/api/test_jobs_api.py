"""The job queue through HTTP (design 11.2): enqueue refusals, dedup, bulk, commands, pause and concurrency, jobs end
to end with their events, cancelling a running model request, and recovery after a restart."""
from __future__ import annotations

import json

import pytest

from .conftest import STORY, new_client, wait_for

LONG = ' '.join(f'Romeo walks to Verona square number {i} and Juliet waits by the old well.' for i in range(180))


@pytest.fixture(autouse=True)
def queue_reset(server, mocks):
    yield
    for m in mocks:
        m.set_delay(0)
    server.ok('POST', '/api/queue', {'client': new_client(), 'paused': False, 'conc': 1})


def create(server, client: str, text: str = STORY, **kw) -> dict:
    return server.ok('POST', '/api/projects', {'client': client, 'title': 'Romeo', 'text': text, **kw})


def add_fic(server, pid: str, client: str, text: str = 'Romeo stays home. Juliet visits Romeo.', **kw) -> str:
    return server.ok('POST', f'/api/projects/{pid}/ops/add_fanfic',
                     {'client': client, 'title': 'Fic', 'text': text, **kw})['result']['sid']


def enqueue(server, client: str, pid: str, sid: str, kind: str = 'analyse', **kw):
    return server.post('/api/jobs', {'client': client, 'kind': kind, 'pid': pid, 'sid': sid, **kw})


def job(server, jid: str) -> dict | None:
    return next((j for j in server.ok('GET', '/api/jobs')['jobs'] if j['id'] == jid), None)


def wait_status(server, jid: str, *status: str, timeout: float = 20) -> dict:
    return wait_for(lambda: (j := job(server, jid)) and j['status'] in status and j, timeout,
                    f'job {jid} to be {"/".join(status)}')


def test_enqueue_refusals_and_answers(server, client):
    made = create(server, client)
    pid, osid = made['pid'], made['result']['sid']
    fsid = add_fic(server, pid, client)
    empty = add_fic(server, pid, client, text=' ')
    cases = [
        ({'client': 'bad id', 'kind': 'analyse', 'pid': pid, 'sid': osid}, 400, 'invalid', 'Missing client id.'),
        ({'client': client, 'kind': 'frob', 'pid': pid, 'sid': osid}, 400, 'invalid', 'Unknown job kind.'),
        ({'client': client, 'kind': 'analyse', 'pid': 'pnope', 'sid': osid}, 410, 'gone', 'That project was deleted.'),
        ({'client': client, 'kind': 'analyse', 'pid': 'a/b', 'sid': osid}, 410, 'gone', 'That project was deleted.'),
        ({'client': client, 'kind': 'analyse', 'pid': pid, 'sid': osid, 'eng': 'claude'}, 400, 'bad_engine',
         'That engine is not available here. Choose another engine.'),
        ({'client': client, 'kind': 'analyse', 'pid': pid, 'sid': 'snope'}, 410, 'gone',
         'That text is no longer in this project.'),
        ({'client': client, 'kind': 'analyse', 'pid': pid, 'sid': empty, 'eng': 'quick'}, 409, 'notext',
         'Add the text of “Fic” first.'),
        ({'client': client, 'kind': 'compare', 'pid': pid, 'sid': osid}, 400, 'invalid',
         'The original cannot be compared with itself.'),
        ({'client': client, 'kind': 'compare', 'pid': pid, 'sid': fsid}, 409, 'noorig', 'Analyse the original first.'),
    ]
    for body, status, code, message in cases:
        r = server.post('/api/jobs', body)
        assert (r.status, r.code, r.message) == (status, code, message), body
    server.ok('POST', '/api/queue', {'client': client, 'paused': True})
    r = enqueue(server, client, pid, osid, eng='ollama', model='mock-llm:8b', deep=True)
    assert r.status == 200
    a = r.json
    assert (a['pid'], a['dup'], a['ahead']) == (pid, False, 0)
    j = a['job']
    assert (j['kind'], j['sid'], j['stitle'], j['role'], j['eng'], j['model'], j['deep'], j['status']) == \
        ('analyse', osid, 'Romeo', 'original', 'ollama', 'mock-llm:8b', True, 'queued')
    assert 'cp' not in j and j['resumable'] is False
    dup = enqueue(server, client, pid, osid, eng='ollama', model='mock-llm:8b', deep=True).json
    assert dup['dup'] is True and dup['job']['id'] == j['id']
    other = enqueue(server, client, pid, fsid, eng='quick', deep=True).json
    assert other['dup'] is False and other['ahead'] == 1 and other['job']['deep'] is False
    assert other['job']['model'] == ''
    # the fanfic waits for nothing; a comparison of it would wait for its analysis
    assert other['job']['blockedBy'] is None
    for jid in (j['id'], other['job']['id']):
        assert server.ok('POST', f'/api/jobs/{jid}/cancel', {'client': client}) == {'applied': True}


def test_bulk(server, client):
    made = create(server, client)
    pid = made['pid']
    for _ in range(2):
        add_fic(server, pid, client)
    add_fic(server, pid, client, text=' ')
    assert server.post('/api/jobs/bulk', {'client': client, 'pid': pid, 'which': 'all'}).message == \
        '"which" must be "unanalysed" or "compare-all".'
    r = server.post('/api/jobs/bulk', {'client': client, 'pid': pid, 'which': 'compare-all'})
    assert (r.status, r.code) == (409, 'noorig')
    server.ok('POST', '/api/queue', {'client': client, 'paused': True})
    b = server.ok('POST', '/api/jobs/bulk', {'client': client, 'pid': pid, 'which': 'unanalysed', 'eng': 'quick'})
    assert (b['pid'], b['n'], b['eng'], b['model']) == (pid, 3, 'quick', '') and len(b['ids']) == 3
    again = server.ok('POST', '/api/jobs/bulk', {'client': client, 'pid': pid, 'which': 'unanalysed', 'eng': 'quick'})
    assert again['n'] == 0                                  # every text already has a pending job
    server.ok('POST', '/api/queue', {'client': client, 'paused': False})
    for jid in b['ids']:
        wait_status(server, jid, 'done')
    c = server.ok('POST', '/api/jobs/bulk', {'client': client, 'pid': pid, 'which': 'compare-all', 'eng': 'quick'})
    assert c['n'] == 2
    for jid in c['ids']:
        wait_status(server, jid, 'done')


def test_commands_pause_and_conc(server, client):
    made = create(server, client)
    pid = made['pid']
    sids = [made['result']['sid'], add_fic(server, pid, client), add_fic(server, pid, client)]
    q = server.ok('POST', '/api/queue', {'client': client, 'paused': True, 'conc': 7})
    assert (q['paused'], q['conc']) == (True, 3)
    assert json.loads((server.data / 'prefs.json').read_text('utf-8'))['queue'] == {'paused': True, 'conc': 3}
    assert server.post('/api/queue', {'client': client, 'conc': 'x'}).message == '"conc" must be a number.'
    assert server.post('/api/queue', {'client': client, 'paused': 'yes'}).code == 'invalid'
    assert server.post('/api/queue', {'paused': True}).message == 'Missing client id.'
    a, b, c = (enqueue(server, client, pid, s, eng='quick').json['job']['id'] for s in sids)

    def order() -> list[str]:
        live = [j for j in server.ok('GET', '/api/jobs')['jobs'] if j['pid'] == pid and j['status'] == 'queued']
        return [j['id'] for j in sorted(live, key=lambda j: (j['ord'], j['id']))]

    def cmd(jid: str, name: str, body: dict | None = None):
        return server.post(f'/api/jobs/{jid}/{name}', {'client': client} if body is None else body)

    assert order() == [a, b, c]
    assert cmd(b, 'up').json == {'applied': True} and order() == [b, a, c]
    assert cmd(b, 'up').json == {'applied': False}
    assert cmd(b, 'down').json == {'applied': True} and order() == [a, b, c]
    assert cmd(a, 'now').json == {'applied': False}                     # only waiting jobs
    assert cmd(a, 'remove').json == {'applied': False}                  # only finished jobs
    assert cmd(c, 'retry').json == {'applied': False}                   # only failed or cancelled jobs
    assert cmd(c, 'cancel').json == {'applied': True} and job(server, c)['status'] == 'cancelled'
    assert cmd(c, 'retry').json == {'applied': True} and job(server, c)['status'] == 'queued'
    assert cmd(a, 'frob').message == 'Unknown job command.'
    assert (cmd('jnope', 'cancel').status, cmd('jnope', 'cancel').message) == (404, 'No such job.')
    assert cmd(a, 'cancel', {}).message == 'Missing client id.'
    assert cmd(a, 'cancel').json == {'applied': True}
    assert cmd(a, 'remove').json == {'applied': True} and job(server, a) is None
    server.ok('POST', '/api/queue', {'client': client, 'paused': False})
    for jid in (b, c):
        wait_status(server, jid, 'done')
    removed = server.ok('POST', '/api/jobs/clear', {'client': client})['removed']
    assert removed >= 2 and job(server, b) is None
    assert server.post('/api/jobs/clear', {}).message == 'Missing client id.'


def test_a_quick_job_end_to_end_with_its_events(server, client):
    ev = server.events(client)
    ev.wait('jobs')
    made = create(server, client)
    pid, osid = made['pid'], made['result']['sid']
    start = ev.mark()
    jid = enqueue(server, client, pid, osid, eng='quick').json['job']['id']
    ended = ev.wait(lambda e: e['type'] == 'jobEnded' and e['job']['id'] == jid, 15, start)
    assert ended['job']['status'] == 'done'
    write = ev.wait(lambda e: e['type'] == 'project' and e.get('job') == jid, 5, start)
    assert (write['pid'], write['jobKind'], write['changed']) == (pid, 'analyse', [osid])
    ev.wait(lambda e: e['type'] == 'jobs' and any(j['id'] == jid and j['status'] == 'done' for j in e['jobs']), 5,
            start)
    seqs = [e['seq'] for e in ev.lines if e['type'] in ('jobs', 'progress')]
    assert seqs == sorted(seqs)
    view = server.ok('GET', f'/api/projects/{pid}?client={client}')['project']
    assert view['stories'][osid]['an']['events'] and view['stories'][osid]['engine'] == 'quick'
    ev.close()


def test_ollama_jobs_with_fake_llm_replies_and_the_automatic_comparisons(server, client):
    made = create(server, client, analyse={'eng': 'ollama'})
    pid, osid = made['pid'], made['result']['sid']
    j = wait_status(server, made['job']['job']['id'], 'done', 'failed')
    assert j['status'] == 'done' and j['modelUsed'] == 'mock-llm:1b', j
    # a fanfic's analysis compares it in the same job
    fsid = add_fic(server, pid, client, text=STORY.replace('Tybalt', 'Paris'))
    wait_status(server, enqueue(server, client, pid, fsid, eng='ollama').json['job']['id'], 'done')
    view = server.ok('GET', f'/api/projects/{pid}?client={client}')['project']
    f = view['stories'][fsid]
    assert f['an']['events'] and f['al']['beats'] and not f['al'].get('stale') and fsid in view['scores']
    assert view['stories'][osid]['model'] == 'mock-llm:1b'
    # analysing the original again marks the comparison stale and queues a new one
    again = enqueue(server, client, pid, osid, eng='ollama').json['job']['id']
    wait_status(server, again, 'done')
    comp = wait_for(lambda: next((x for x in server.ok('GET', '/api/jobs')['jobs']
                                  if x['pid'] == pid and x['sid'] == fsid and x['kind'] == 'compare'), None), 10,
                    'the automatic comparison')
    wait_status(server, comp['id'], 'done')
    f = server.ok('GET', f'/api/projects/{pid}?client={client}')['project']['stories'][fsid]
    assert f['al']['beats'] and not f['al'].get('stale')


def test_cancelling_a_running_ollama_job_aborts_the_request(server, mocks, client):
    _, ollama = mocks
    ollama.set_delay(200)
    made = create(server, client)
    before = ollama.requests()
    jid = enqueue(server, client, made['pid'], made['result']['sid'], eng='ollama').json['job']['id']
    wait_for(lambda: ollama.requests() > before and not ollama.last()['finished'], 10, 'the model request')
    assert server.ok('POST', f'/api/jobs/{jid}/cancel', {'client': client}) == {'applied': True}
    wait_for(lambda: ollama.last()['aborted'] and not ollama.last()['finished'], 5, 'the mock to see the abort')
    assert wait_status(server, jid, 'cancelled', 'failed')['status'] == 'cancelled'


def test_with_ollama_concurrency_1_the_second_job_waits_its_turn(server, mocks, client):
    _, ollama = mocks
    ollama.set_delay(100)
    server.ok('POST', '/api/queue', {'client': client, 'conc': 2})
    made = create(server, client)
    pid = made['pid']
    fsid = add_fic(server, pid, client, text=STORY)
    a = enqueue(server, client, pid, made['result']['sid'], eng='ollama').json['job']['id']
    b = enqueue(server, client, pid, fsid, eng='ollama').json['job']['id']
    waiting = wait_for(lambda: next((j for j in (job(server, a), job(server, b))
                                     if j['sub'] == 'Waiting for Ollama: 1 request ahead'), None), 10,
                       'a job waiting for Ollama')
    assert waiting['status'] == 'running'
    ollama.set_delay(0)
    for jid in (a, b):
        wait_status(server, jid, 'done')


def test_a_job_stopped_by_a_restart_resumes_from_its_last_part(mocks, make_server, tmp_path):
    claude, ollama = mocks
    env = (f'ANTHROPIC_BASE_URL={claude.url}\nANTHROPIC_API_KEY=test-key\nOLLAMA_HOST={ollama.url}\n'
           'OLLAMA_MODEL=mock-llm:1b\nOLLAMA_NUM_CTX=2048\n')
    srv = make_server(env)
    client = new_client()
    made = create(srv, client, text=LONG)
    pid, osid = made['pid'], made['result']['sid']
    # a full run first, to count its model calls
    before = ollama.requests()
    ref = enqueue(srv, client, pid, osid, eng='ollama').json['job']['id']
    wait_status(srv, ref, 'done', timeout=60)
    full = ollama.requests() - before
    assert full >= 4                        # three parts or more, then the consolidation
    # the same analysis again, stopped after its first part
    ollama.set_delay(30)
    jid = enqueue(srv, client, pid, osid, eng='ollama').json['job']['id']
    wait_for(lambda: (j := job(srv, jid)) and j['resumable'] and j['status'] == 'running', 60, 'a checkpoint')
    srv.ok('POST', '/api/queue', {'client': client, 'paused': True})
    assert srv.stop() == 0
    j = next(x for x in srv.output().split('\n') if 'shutting down' in x)
    assert j == 'SIGTERM: shutting down.'
    ollama.set_delay(0)
    srv.start()
    j = job(srv, jid)
    assert (j['status'], j['resumable'], j['attempts'], j['step']) == ('queued', True, 0, '')
    before = ollama.requests()
    n_records = len(ollama.records)
    srv.ok('POST', '/api/queue', {'client': client, 'paused': False})
    wait_status(srv, jid, 'done', timeout=60)
    calls = ollama.requests() - before
    assert 0 < calls < full
    prompts = [r['body']['messages'][-1]['content'] for r in ollama.records[n_records:]]
    assert not any('PART 1 of' in p for p in prompts)


def test_remember_and_prefs(server, client):
    made = create(server, client)
    server.ok('POST', '/api/queue', {'client': client, 'paused': True})
    a = enqueue(server, client, made['pid'], made['result']['sid'], eng='ollama', model='mock-llm:8b',
                remember=True).json
    c = server.ok('GET', '/api/config')
    assert c['prefs'] == {'engine': 'ollama', 'models': {'api': '', 'ollama': 'mock-llm:8b'}}
    assert c['defaults'] == {'eng': 'ollama', 'model': 'mock-llm:8b'}
    server.ok('POST', f'/api/jobs/{a["job"]["id"]}/cancel', {'client': client})
    p = server.ok('POST', '/api/prefs', {'client': client, 'engine': 'quick', 'models': {'api': 'claude-x'}})
    assert p['prefs'] == {'engine': 'quick', 'models': {'api': 'claude-x', 'ollama': 'mock-llm:8b'}}
    assert server.post('/api/prefs', {'client': client, 'engine': 'claude'}).code == 'bad_engine'
    assert server.post('/api/prefs', {'client': client, 'models': 'x'}).code == 'invalid'
    assert server.post('/api/prefs', {'client': client, 'engine': ''}).code == 'bad_engine'
    p = server.ok('POST', '/api/prefs', {'client': client, 'models': {'api': '', 'ollama': ''}})
    assert p['prefs'] == {'engine': 'quick', 'models': {'api': '', 'ollama': ''}}
    assert p['defaults'] == {'eng': 'quick', 'model': ''}
