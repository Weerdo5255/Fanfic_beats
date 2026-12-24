"""Projects through HTTP (design 11.2): create, list, get, text, every op, the example, undo, import, delete,
fanfics and exports."""
from __future__ import annotations

import copy
import io
import json
import os
import re
import zipfile
from urllib.parse import quote

import pytest

from canon_beat_mapper.example import make_sample
from canon_beat_mapper.exports import build_export
from canon_beat_mapper.normalize import hydrate

from .conftest import STORY, new_client, wait_for

DATE = '9 December 2026'
NOW = '2026-12-09T00:00:00.000Z'


def op(server, pid: str, op_name: str, client: str, **args):
    return server.post(f'/api/projects/{pid}/ops/{op_name}', {'client': client, **args})


def ok_op(server, pid: str, op_name: str, client: str, **args) -> dict:
    r = op(server, pid, op_name, client, **args)
    assert r.status == 200, r
    return r.json


def create(server, client: str, **kw) -> dict:
    return server.ok('POST', '/api/projects', {'client': client, 'title': 'Romeo', 'author': 'W', 'text': STORY, **kw})


def project_file(p: dict) -> str:
    return json.dumps({'format': 'canon-beat-mapper', 'version': 1, 'exported': NOW, 'project': p})


def beat_base(view: dict, sid: str, box: bool) -> dict:
    """The base the page sends for a beat dialog opened on this view."""
    st = view['project']['stories']
    o = st[view['project']['originalId']]
    return {'anFp': st[sid]['anFp'], 'origAnFp': o['anFp'], 'alFp': st[sid]['alFp'] if box else ''}


def test_refused_enqueue_on_the_example_leaves_no_project(make_server, mocks):
    srv = make_server()
    client = new_client()
    r = srv.post('/api/jobs', {'client': client, 'kind': 'compare', 'pid': 'example', 'sid': 'o1', 'eng': 'quick'})
    assert (r.status, r.message) == (400, 'The original cannot be compared with itself.')
    r = srv.post('/api/jobs/bulk', {'client': client, 'pid': 'example', 'which': 'unanalysed', 'eng': 'quick'})
    assert r.status == 200 and r.json['n'] == 0 and r.json['pid'] == 'example'
    assert srv.ok('GET', '/api/projects') == {'projects': []}
    assert os.listdir(srv.data / 'projects') == []


def test_create_list_get_and_text(server, client):
    r = server.post('/api/projects', {'client': client, 'title': ' ', 'text': 'x'})
    assert (r.status, r.code) == (400, 'title_required')
    r = server.post('/api/projects', {'client': client, 'title': 'T', 'text': ' ', 'analyse': {'eng': 'quick'}})
    assert (r.status, r.code) == (400, 'text_required')
    r = server.post('/api/projects', {'client': client, 'title': 'T', 'name': 'n' * 91})
    assert (r.status, r.message) == (400, 'The project name can be at most 90 characters.')
    assert server.post('/api/projects', {'title': 'T'}).message == 'Missing client id.'
    made = create(server, client, name='Mine')
    pid, sid = made['pid'], made['result']['sid']
    assert made['rev'] == 1 and made['undo'] == {'available': False}
    assert made['project']['name'] == 'Mine' and made['project']['stories'][sid]['hasText']
    assert {'id': pid, 'name': 'Mine', 'updated': made['project']['updated'], 'nf': 0} in \
        server.ok('GET', '/api/projects')['projects']
    got = server.ok('GET', f'/api/projects/{pid}?client={client}')
    assert got['pid'] == pid and got['rev'] == 1 and got['project'] == made['project']
    assert server.ok('GET', f'/api/projects/{pid}/stories/{sid}/text') == {'pid': pid, 'sid': sid, 'rev': 1,
                                                                          'text': STORY}
    assert server.get(f'/api/projects/{pid}').message == 'Missing client id.'
    assert server.get(f'/api/projects/{pid}?client=bad%20id').code == 'invalid'
    for path in (f'/api/projects/pnope?client={client}', f'/api/projects/{pid}/stories/snope/text',
                 '/api/projects/pnope/stories/s/text', f'/api/projects/a.b?client={client}'):
        assert server.get(path).status == 410, path
    ex = server.ok('GET', f'/api/projects/example?client={client}')
    assert (ex['pid'], ex['rev'], ex['project']['sample']) == ('example', 0, True)
    text = server.ok('GET', '/api/projects/example/stories/o1/text')['text']
    assert text == make_sample()['stories']['o1']['text']
    assert server.get('/api/events?client=' + client, cbm=False).status == 403


def test_every_op_through_http_with_events_and_undo(server):
    client, other = new_client(), new_client()
    ev = server.events(client)
    ev.wait('jobs')
    made = create(server, client)
    pid, osid = made['pid'], made['result']['sid']

    def check_rev(answer: dict) -> dict:
        """The op's own project event carries the answer's rev; every earlier event of the project a lower one."""
        mine = ev.wait(lambda e: e['type'] == 'project' and e.get('pid') == pid and e.get('rev') == answer['rev'])
        assert mine['by'] == client and isinstance(mine['changed'], list)
        earlier = ev.lines[:next(i for i, e in enumerate(ev.lines) if e is mine)]
        assert all(e['rev'] < answer['rev'] for e in earlier if e['type'] == 'project' and e.get('pid') == pid)
        return answer

    r = check_rev(ok_op(server, pid, 'rename', client, name=' New\nname '))
    assert r['project']['name'] == 'Newname' and r['result'] == {'name': 'Newname'} and r['undo']['available']
    same = ok_op(server, pid, 'rename', client, name='Newname')
    assert same['rev'] == r['rev'] and 'project' not in same
    assert op(server, pid, 'rename', client, name='x' * 91).code == 'invalid'
    assert op(server, pid, 'frob', client).message == 'Unknown operation.'
    assert op(server, pid, 'rename', 'bad id', name='x').message == 'Missing client id.'
    r = check_rev(ok_op(server, pid, 'add_fanfic', client, title='Fic', author='A', text='Romeo stays.'))
    fsid = r['result']['sid']
    assert r['project']['ficIds'] == [fsid]
    assert op(server, pid, 'add_fanfic', client, title=' ').code == 'title_required'
    assert op(server, pid, 'add_fanfic', client, title='x', text=' ', analyse={}).code == 'text_required'
    r = check_rev(ok_op(server, pid, 'edit_story', client, sid=fsid, text='Romeo stays home.'))
    assert r['result'] == {'sid': fsid, 'textChanged': True}
    assert server.ok('GET', f'/api/projects/{pid}/stories/{fsid}/text')['text'] == 'Romeo stays home.'
    assert op(server, pid, 'edit_story', client, sid='snope', title='x').code == 'gone'
    r = check_rev(ok_op(server, pid, 'toggle_lane', client, sid=fsid))
    assert r['result'] == {'sid': fsid, 'hidden': True} and r['project']['hidden'] == [fsid]
    r = check_rev(ok_op(server, pid, 'copy_fanfic', client, fromPid='example', fromSid='fb'))
    copied = r['result']['sid']
    assert r['result']['title'] == make_sample()['stories']['fb']['title'] and copied in r['project']['ficIds']
    assert op(server, pid, 'copy_fanfic', client, fromPid='example', fromSid='o1').code == 'gone'
    r = check_rev(ok_op(server, pid, 'remove_fanfic', client, sid=copied))
    assert r['result'] == {'sid': copied, 'cancelled': 0} and copied not in r['project']['stories']
    # beats need an analysed story: analyse the original with the quick engine
    job = server.ok('POST', '/api/jobs', {'client': client, 'kind': 'analyse', 'pid': pid, 'sid': osid,
                                          'eng': 'quick'})['job']
    wait_for(lambda: any(j['id'] == job['id'] and j['status'] == 'done' for j in server.ok('GET', '/api/jobs')['jobs']),
             15, 'the quick analysis')
    view = server.ok('GET', f'/api/projects/{pid}?client={client}')
    assert ev.wait(lambda e: e['type'] == 'project' and e.get('job') == job['id'])['jobKind'] == 'analyse'
    base = beat_base(view, osid, False)
    r = check_rev(ok_op(server, pid, 'save_beat', client, sid=osid, eid=None, base=base, title='A new beat',
                        summary='s', weight='major', fn='Setup', pos=50))
    eid = r['result']['eid']
    assert r['result']['matchSkipped'] is False
    assert any(e['id'] == eid for e in r['project']['stories'][osid]['an']['events'])
    bad = op(server, pid, 'save_beat', client, sid=osid, eid=None, base=base, title='x', summary='', weight='huge',
             fn='f', pos=1)
    assert (bad.code, bad.message) == ('invalid', 'Invalid beat.')
    stale = op(server, pid, 'delete_beat', client, sid=osid, eid=eid, base={**base, 'anFp': 'zzz'})
    assert stale.code == 'stale'
    base = beat_base(r, osid, False)
    r = check_rev(ok_op(server, pid, 'delete_beat', client, sid=osid, eid=eid, base=base))
    assert r['result'] == {'eid': eid}
    # undo is per client: the other client has nothing to undo
    assert ok_op(server, pid, 'undo', other)['result'] == {'outcome': 'empty'}
    r = check_rev(ok_op(server, pid, 'undo', client))
    assert r['result'] == {'outcome': 'all'}
    assert any(e['id'] == eid for e in r['project']['stories'][osid]['an']['events'])
    # open=1 forgets this client's undo history
    assert server.ok('GET', f'/api/projects/{pid}?client={client}')['undo']['available'] is True
    assert server.ok('GET', f'/api/projects/{pid}?client={client}&open=1')['undo']['available'] is False
    assert ok_op(server, pid, 'undo', client)['result'] == {'outcome': 'empty'}
    ev.close()


def test_undo_removes_a_copied_fanfic_after_its_comparison_landed(server, client):
    def analysed(pid: str, sid: str, key: str = 'an') -> bool:
        return bool(server.ok('GET', f'/api/projects/{pid}?client={client}')['project']['stories'][sid][key])
    src = create(server, client, analyse={'eng': 'quick'})['pid']
    fic = ok_op(server, src, 'add_fanfic', client, title='Fic', text=STORY, analyse={'eng': 'quick'})['result']['sid']
    made = create(server, client, name='Target', analyse={'eng': 'quick'})
    pid = made['pid']
    wait_for(lambda: analysed(src, fic) and analysed(pid, made['result']['sid']), 15, 'the quick analyses')
    r = ok_op(server, pid, 'copy_fanfic', client, fromPid=src, fromSid=fic)
    sid = r['result']['sid']
    assert r['job']['job']['eng'] == 'quick'
    wait_for(lambda: analysed(pid, sid, 'al'), 15, 'the comparison of the copy')
    r = ok_op(server, pid, 'undo', client)
    assert r['result'] == {'outcome': 'all'} and r['undo'] == {'available': False}
    assert sid not in r['project']['stories'] and r['project']['ficIds'] == []


def test_undo_removes_an_added_fanfic_after_its_reanalysed_text_edit_was_undone(server, client):
    def idle(pid: str) -> bool:
        return not [j for j in server.ok('GET', f'/api/jobs?client={client}')['jobs']
                    if j['pid'] == pid and j['status'] in ('queued', 'running', 'waiting')]
    made = create(server, client, analyse={'eng': 'quick'})
    pid = made['pid']
    wait_for(lambda: idle(pid), 15, 'the analysis of the original')
    ok_op(server, pid, 'rename', client, name='Mine')
    sid = ok_op(server, pid, 'add_fanfic', client, title='Fic', text=STORY, analyse={'eng': 'quick'})['result']['sid']
    wait_for(lambda: idle(pid), 15, 'the analysis of the fanfic')
    ok_op(server, pid, 'edit_story', client, sid=sid, text='Juliet runs away to Mantua. Romeo stays in Verona.',
          analyse={'eng': 'quick'})
    wait_for(lambda: idle(pid), 15, 'the analysis of the edited text')
    r = ok_op(server, pid, 'undo', client)
    s = r['project']['stories'][sid]
    assert r['result'] == {'outcome': 'all'} and s['textEdited'] > s['analyzedAt']
    r = ok_op(server, pid, 'undo', client)                     # the add, although its text was marked edited
    assert r['result'] == {'outcome': 'all'} and sid not in r['project']['stories'] and r['project']['name'] == 'Mine'
    r = ok_op(server, pid, 'undo', client)
    assert r['result'] == {'outcome': 'all'} and r['undo'] == {'available': False} and r['project']['name'] != 'Mine'


def test_the_example_materializes_once_per_client(server):
    a, b = new_client(), new_client()
    before = {p['id'] for p in server.ok('GET', '/api/projects')['projects']}
    assert ok_op(server, 'example', 'undo', a)['result'] == {'outcome': 'empty'}       # never materializes
    assert {p['id'] for p in server.ok('GET', '/api/projects')['projects']} == before
    r1 = ok_op(server, 'example', 'rename', a, name='Ours')
    r2 = ok_op(server, 'example', 'toggle_lane', a, sid='fa')
    assert r1['pid'] == r2['pid'] != 'example' and r2['project']['name'] == 'Ours'
    r3 = ok_op(server, 'example', 'rename', b, name='Theirs')
    assert r3['pid'] not in (r1['pid'], 'example')
    # enqueue and bulk on the example reuse the client's project
    j = server.ok('POST', '/api/jobs', {'client': a, 'kind': 'compare', 'pid': 'example', 'sid': 'fa', 'eng': 'quick'})
    assert j['pid'] == r1['pid'] and 'project' not in j
    bulk = server.ok('POST', '/api/jobs/bulk', {'client': a, 'pid': 'example', 'which': 'compare-all', 'eng': 'quick'})
    assert bulk['pid'] == r1['pid']
    # a new client's enqueue materializes and answers the project
    c = new_client()
    j = server.ok('POST', '/api/jobs', {'client': c, 'kind': 'compare', 'pid': 'example', 'sid': 'fb', 'eng': 'quick'})
    assert j['pid'] not in ('example', r1['pid'], r3['pid']) and j['project']['id'] == j['pid']
    after = {p['id'] for p in server.ok('GET', '/api/projects')['projects']}
    assert after - before == {r1['pid'], r3['pid'], j['pid']}
    # undo after materialization: the first step undoes in the new project
    assert ok_op(server, r1['pid'], 'undo', a)['project']['name'] == 'Romeo and Juliet: three fics compared'


def test_import(server, client):
    p = make_sample()
    p['id'] = 'pimported1'
    p['name'] = 'Imported one'
    r = server.request('POST', f'/api/import?client={client}', project_file(p))
    assert r.status == 200, r
    assert (r.json['pid'], r.json['rev'], r.json['result']) == ('pimported1', 1,
                                                                {'name': 'Imported one', 'reId': False, 'fixed': 0})
    again = server.ok('POST', f'/api/import?client={client}', project_file(p))
    assert again['pid'] != 'pimported1' and again['result']['name'] == 'Imported one (imported)'
    assert again['result']['reId'] is True
    q = make_sample()
    q.update(id='example', name='n' * 95, created='2020-01-01T00:00:00.000Z')
    r = server.ok('POST', f'/api/import?client={client}', project_file(q))
    assert r['pid'] != 'example' and len(r['result']['name']) == 90 and r['result']['name'].endswith(' (imported)')
    assert r['project']['created'] == '2020-01-01T00:00:00.000Z'
    q.update(id='pblank1', name='  ')
    assert server.ok('POST', f'/api/import?client={client}', project_file(q))['result']['name'] == 'Untitled project'
    for body, message in ((b'\xff\xfe not utf-8', 'That file is not a project file.'),
                          (b'not json', 'That file is not a project file.'),
                          (b'{"format": "other", "project": {}}', 'That file is not a Canon Beat Mapper project.')):
        r = server.request('POST', f'/api/import?client={client}', body)
        assert (r.status, r.message) == (400, message)
    assert server.request('POST', '/api/import', project_file(p)).message == 'Missing client id.'
    # the big-body limit: a 10 MB file imports (other routes stop at 8 MB)
    big = make_sample()
    big.update(id='pbig1', name='Big')
    big['stories']['o1']['text'] = 'word ' * (2 << 20)
    r = server.ok('POST', f'/api/import?client={client}', project_file(big))
    assert r['pid'] == 'pbig1'
    assert len(server.ok('GET', '/api/projects/pbig1/stories/o1/text')['text']) == 10 << 20


def test_import_repairs_bad_data_and_its_view_and_exports_answer(server, client):
    p = make_sample()
    p.update(id='pbad1', name='Bad')
    st = p['stories']
    st['a|b'] = dict(st.pop('o1'), id='a|b')
    st['x/y'] = dict(st.pop('fa'), id='x/y')
    p.update(originalId='a|b', ficIds=['x/y', 'fb', 'fc'], hidden=['x/y'])
    st['a|b']['an']['events'][0]['id'] = 'e 1'
    al = st['x/y']['al']
    al['chars'][0].update(status='weird', kept='str', traitSim='0.5')
    al['charMap'] = {'c1': 3}
    st['a|b']['an']['chars'][0]['traits'] = None
    r = server.ok('POST', f'/api/import?client={client}', project_file(p))
    assert r['result']['fixed'] > 0
    view = r['project']
    assert all(re.fullmatch(r'[A-Za-z0-9_-]+', sid) for sid in view['stories'])
    for kind in ('csv', 'md', 'html', 'svg', 'json', 'report', 'reportzip'):
        assert server.get(f'/api/projects/pbad1/export/{kind}').status == 200, kind


def test_delete(server, mocks):
    _, ollama = mocks
    client = new_client()
    ollama.set_delay(300)
    try:
        made = create(server, client, analyse={'eng': 'ollama', 'model': 'mock-llm:1b'})
        pid, jid = made['pid'], made['job']['job']['id']
        wait_for(lambda: any(j['id'] == jid and j['status'] == 'running'
                             for j in server.ok('GET', '/api/jobs')['jobs']), 10, 'the job to run')
        assert server.request('DELETE', f'/api/projects/{pid}').message == 'Missing client id.'
        assert server.request('DELETE', f'/api/projects/example?client={client}').message == \
            'The example cannot be deleted.'
        r = server.request('DELETE', f'/api/projects/{pid}?client={client}')
        assert r.status == 200 and r.json == {'pid': pid, 'deleted': True, 'cancelled': 1}
        job = wait_for(lambda: next((j for j in server.ok('GET', '/api/jobs')['jobs']
                                     if j['id'] == jid and j['status'] in ('cancelled', 'failed')), None), 10)
        assert job['status'] == 'cancelled' or job['errCode'] == 'gone'
        assert server.request('DELETE', f'/api/projects/{pid}?client={client}').status == 410
        assert server.get(f'/api/projects/{pid}?client={client}').code == 'gone'
        assert op(server, pid, 'rename', client, name='x').code == 'gone'
        r = server.post('/api/jobs', {'client': client, 'kind': 'analyse', 'pid': pid, 'sid': made['result']['sid']})
        assert (r.status, r.message) == (410, 'That project was deleted.')
        assert not (server.data / 'projects' / f'{pid}.json').exists()
    finally:
        ollama.set_delay(0)


def test_fanfics_list(server, client):
    made = create(server, client)
    pid = made['pid']
    ok_op(server, pid, 'add_fanfic', client, title='Only fic', author='Me', text='Romeo runs.')
    fics = server.ok('GET', '/api/fanfics')['fanfics']
    mine = [f for f in fics if f['pid'] == pid]
    assert [(f['pname'], f['title'], f['author'], f['analysed']) for f in mine] == \
        [(made['project']['name'], 'Only fic', 'Me', False)]
    ex = [f for f in fics if f['pid'] == 'example']
    assert [f['sid'] for f in ex] == ['fa', 'fb', 'fc'] and all(f['pname'] == 'Example project' for f in ex)
    assert fics[-3:] == ex
    assert not [f for f in server.ok('GET', f'/api/fanfics?exclude={pid}')['fanfics'] if f['pid'] == pid]
    assert not [f for f in server.ok('GET', '/api/fanfics?exclude=example')['fanfics'] if f['pid'] == 'example']


@pytest.mark.parametrize('kind', ['svg', 'html', 'md', 'csv', 'json'])
def test_exports_equal_build_export(server, kind):
    p = hydrate(make_sample())
    r = server.get(f'/api/projects/example/export/{kind}?zoom=2&fic=fb&date={quote(DATE)}')
    assert r.status == 200
    want, ctype, name = build_export(p, kind, zoom=2, fic='fb', date_text=DATE, now_iso=NOW)
    assert r.headers['content-type'] == ctype
    assert r.headers['content-disposition'] == f'attachment; filename="{name}"'
    assert r.headers['cache-control'] == 'no-store' and r.headers['x-content-type-options'] == 'nosniff'
    if kind == 'json':
        got, exp = json.loads(r.body), json.loads(want)
        assert got.pop('exported') and exp.pop('exported') and got == exp
    else:
        assert r.body == want


@pytest.mark.parametrize('zoom', ['0.5', '1', '12'])
def test_svg_export_size_headers(server, zoom):
    r = server.get(f'/api/projects/example/export/svg?zoom={zoom}')
    m = re.match(r'<svg [^>]*?width="([^"]+)" height="([^"]+)"', r.text)
    assert (r.headers['x-cbm-width'], r.headers['x-cbm-height']) == (m[1], m[2])


def test_export_refusals(server, client):
    pid = create(server, client)['pid']
    for kind in ('svg', 'html', 'md', 'csv', 'report', 'reportzip'):
        r = server.get(f'/api/projects/{pid}/export/{kind}')
        assert (r.status, r.code, r.message) == (409, 'not_analysed', 'Analyse the original first.')
    assert server.get(f'/api/projects/{pid}/export/json').status == 200
    assert server.get(f'/api/projects/{pid}/export/pdf').message == 'Unknown export kind.'
    assert server.get('/api/projects/pnope/export/md').status == 410
    p = copy.deepcopy(hydrate(make_sample()))
    a = server.get('/api/projects/example/export/md?date=' + quote('x' * 150))
    assert ('Beat comparison exported ' + 'x' * 100 + ' from').encode() in a.body
    assert b'x' * 101 not in a.body
    assert build_export(p, 'md', date_text='x' * 100, now_iso=NOW)[0] == a.body


# ---------------------------------------------------------------- the comparison report (REPORT.md 6.2)

REPORT_DATE = '24 December 2026'
EXAMPLE_REPORT = 'romeo-and-juliet-three-fics-compared-comparison-report'


def _check_report_answer(r, kind: str, base: str) -> None:
    """The answer headers of a comparison report export: type, file name, the common headers and no map size."""
    assert r.status == 200, r
    ext, ctype = ('html', 'text/html; charset=utf-8') if kind == 'report' else ('zip', 'application/zip')
    assert r.headers['content-type'] == ctype
    assert r.headers['content-disposition'] == f'attachment; filename="{base}.{ext}"'
    assert r.headers['cache-control'] == 'no-store' and r.headers['x-content-type-options'] == 'nosniff'
    assert r.headers['content-length'] == str(len(r.body)) and r.body
    assert 'x-cbm-width' not in r.headers and 'x-cbm-height' not in r.headers


def _zip_texts(body: bytes) -> dict[str, str]:
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        assert z.testzip() is None
        return {n: z.read(n).decode('utf-8') for n in z.namelist() if not n.endswith('.svg')}


@pytest.mark.parametrize('kind', ['report', 'reportzip'])
def test_report_exports_of_the_example(server, kind):
    p = hydrate(make_sample())
    r = server.get(f'/api/projects/example/export/{kind}?date={quote(REPORT_DATE)}')
    _check_report_answer(r, kind, EXAMPLE_REPORT)
    want, ctype, name = build_export(p, kind, date_text=REPORT_DATE, now_iso=NOW)
    assert r.body == want and r.headers['content-type'] == ctype
    assert name == EXAMPLE_REPORT + ('.html' if kind == 'report' else '.zip')
    if kind == 'report':
        assert r.body.startswith(b'<!DOCTYPE html>') and b'<script' not in r.body
        assert f'Comparison report, exported {REPORT_DATE} from Canon Beat Mapper.'.encode() in r.body
    else:
        texts = _zip_texts(r.body)
        assert list(texts)[:3] == [f'{EXAMPLE_REPORT}/{n}' for n in ('README.txt', 'report.html', 'summary.md')]
        assert f'Exported {REPORT_DATE}.' in texts[f'{EXAMPLE_REPORT}/README.txt']
        assert texts[f'{EXAMPLE_REPORT}/report.html'].encode('utf-8') == \
            server.get(f'/api/projects/example/export/report?date={quote(REPORT_DATE)}').body
    # zoom and fic do not change the report
    assert server.get(f'/api/projects/example/export/{kind}?zoom=4&fic=fc&date={quote(REPORT_DATE)}').body == r.body


def test_report_exports_of_a_stored_project(server, client):
    p = make_sample()
    p.update(id='preport1', name='Report test: two compared')
    p['stories']['fc']['al'] = None             # one fanfic not compared: listed, but not in graphs 2-9
    assert server.ok('POST', f'/api/import?client={client}', project_file(p))['pid'] == 'preport1'
    stored = hydrate(copy.deepcopy(p))
    base = 'report-test-two-compared-comparison-report'
    for kind in ('report', 'reportzip'):
        r = server.get(f'/api/projects/preport1/export/{kind}?date={quote(REPORT_DATE)}')
        _check_report_answer(r, kind, base)
        assert r.body == build_export(stored, kind, date_text=REPORT_DATE, now_iso=NOW)[0], kind
    html = server.get('/api/projects/preport1/export/report?date=' + quote(REPORT_DATE)).text
    assert '<h1>Report test: two compared</h1>' in html and 'Not compared yet' in html
    texts = _zip_texts(server.get('/api/projects/preport1/export/reportzip?date=' + quote(REPORT_DATE)).body)
    assert texts[f'{base}/README.txt'].startswith(
        f'Canon Beat Mapper comparison report\nProject: Report test: two compared\nExported {REPORT_DATE}.\n')
    assert f'{base}/data/01-scores.csv' in texts and f'{base}/summary.md' in texts
    # an edit shows in the next export
    ok_op(server, 'preport1', 'rename', client, name='Renamed report')
    r = server.get('/api/projects/preport1/export/report')
    _check_report_answer(r, 'report', 'renamed-report-comparison-report')
    assert b'<h1>Renamed report</h1>' in r.body


def test_report_exports_without_compared_fanfics_and_long_dates(server, client):
    pid = create(server, client, analyse={'eng': 'quick'})['pid']

    def analysed() -> bool:
        p = server.ok('GET', f'/api/projects/{pid}?client={client}')['project']
        return bool(p['stories'][p['originalId']].get('an'))
    wait_for(analysed, 20, 'the quick analysis')
    r = server.get(f'/api/projects/{pid}/export/report')
    assert r.status == 200 and b'There are no fanfics in this project yet.' in r.body
    r = server.get(f'/api/projects/{pid}/export/reportzip?date=' + quote('y' * 150))
    assert r.status == 200
    readme = next(t for n, t in _zip_texts(r.body).items() if n.endswith('/README.txt'))
    assert f'Exported {"y" * 100}.' in readme and 'y' * 101 not in readme


# project files that parse, with the right format, version and id, whose data is not in the shape the program writes
WRONG_SHAPE = {
    'pshape1': {'id': 'pshape1', 'stories': {'s1': 'notadict'}, 'ficIds': 'x'},
    'pshape2': {'id': 'pshape2', 'originalId': 's1', 'ficIds': ['s1'],
                'stories': {'s1': {'role': 'original', 'text': 5, 'an': 'yes'}}},
}


def test_a_project_file_of_the_wrong_shape_answers_read_failed(server, client):
    paths = {pid: server.data / 'projects' / f'{pid}.json' for pid in WRONG_SHAPE}
    try:
        for pid, project in WRONG_SHAPE.items():
            paths[pid].write_text(json.dumps({'format': 'canon-beat-mapper', 'version': 1, 'project': project}),
                                  'utf-8')
        for pid, path in paths.items():
            for url in (f'/api/projects/{pid}?client={client}', f'/api/projects/{pid}/stories/s1/text',
                        *(f'/api/projects/{pid}/export/{kind}' for kind in ('md', 'json'))):
                r = server.get(url)
                assert (r.status, r.code) == (500, 'read_failed'), (url, r)
                assert r.message.startswith(f'Could not read {path}: ') and r.message.endswith('.'), (url, r)
        listed = {p['id'] for p in server.ok('GET', '/api/projects')['projects']}
        assert not listed & set(WRONG_SHAPE)
    finally:
        for path in paths.values():
            path.unlink(missing_ok=True)
