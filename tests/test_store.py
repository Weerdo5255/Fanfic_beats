"""store: atomic writes, the data folder and its lock, project files (create, get, update, delete, list) and prefs."""
import errno
import logging
import os
import subprocess
import sys
import threading
import time

import pytest

from canon_beat_mapper import store as store_mod
from canon_beat_mapper.errors import ApiError
from canon_beat_mapper.example import make_sample
from canon_beat_mapper.jscompat import js_json, parse_json
from canon_beat_mapper.normalize import hydrate, serialize
from canon_beat_mapper.store import (DataDir, DataDirBusy, Gone, IdTaken, Prefs, ProjectStore, atomic_write,
                                     save_err)


@pytest.fixture
def data(tmp_data):
    return DataDir(str(tmp_data))


@pytest.fixture
def events():
    return []


@pytest.fixture
def store(data, events):
    return ProjectStore(data, events.append)


def _project(pid='pone', name='One', updated='2026-01-01T00:00:00.000Z'):
    return {'id': pid, 'name': name, 'created': '2026-01-01T00:00:00.000Z', 'updated': updated, 'originalId': 'o',
            'ficIds': ['f'], 'hidden': [],
            'stories': {'o': {'id': 'o', 'role': 'original', 'title': 'O', 'author': '', 'text': 'x',
                              'engine': None, 'analyzedAt': None, 'an': None, 'al': None},
                        'f': {'id': 'f', 'role': 'fanfic', 'title': 'F', 'author': '', 'text': 'y',
                              'engine': None, 'analyzedAt': None, 'an': None, 'al': None}}}


def _temps(d):
    return [n for n in os.listdir(d) if n.endswith('.tmp')]


# ---------------------------------------------------------------- atomic writes

def test_atomic_write_replaces_and_leaves_no_temp_file(tmp_path):
    path = tmp_path / 'f.json'
    atomic_write(str(path), b'one')
    atomic_write(str(path), b'two')
    assert path.read_bytes() == b'two' and _temps(tmp_path) == []


def test_a_failed_atomic_write_keeps_the_old_file(tmp_path, monkeypatch):
    path = tmp_path / 'f.json'
    path.write_bytes(b'old')

    def fail(a, b):
        raise OSError(errno.ENOSPC, 'No space left on device')
    monkeypatch.setattr(store_mod.os, 'replace', fail)
    with pytest.raises(OSError):
        atomic_write(str(path), b'new')
    assert path.read_bytes() == b'old' and _temps(tmp_path) == []


def test_save_err():
    assert save_err(OSError(errno.ENOSPC, 'x')) == 'Storage is full. Delete old projects or save a project file.'
    assert save_err(OSError(errno.EACCES, 'Permission denied')) == '[Errno 13] Permission denied'


# ---------------------------------------------------------------- the data folder

def test_data_dir_creates_folders_and_removes_old_temp_files(tmp_data):
    (tmp_data / 'projects').mkdir()
    old = tmp_data / 'projects' / '.pa.json.0000aaaa.tmp'
    new = tmp_data / '.prefs.json.0000bbbb.tmp'
    old.write_text('x')
    new.write_text('y')
    t = time.time() - 2 * 3600
    os.utime(old, (t, t))
    d = DataDir(str(tmp_data))
    assert os.path.isdir(d.projects)
    assert not old.exists() and new.exists()


def test_data_dir_lock_refuses_a_second_process(data):
    data.lock('pid=1 port=9510 started=now')
    code = ('import sys\nfrom canon_beat_mapper.store import DataDir, DataDirBusy\n'
            'try:\n    DataDir(sys.argv[1]).lock("second")\nexcept DataDirBusy as e:\n'
            '    print("busy:" + e.owner_info)\nelse:\n    print("locked")\n')
    out = subprocess.run([sys.executable, '-c', code, data.path], capture_output=True, text=True, timeout=60,
                         cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    assert out.stdout.strip() == 'busy:pid=1 port=9510 started=now', out.stderr
    other = DataDir(data.path)
    assert other.holder() == 'pid=1 port=9510 started=now'
    with pytest.raises(DataDirBusy):
        other.lock('third')
    assert data.holder() is None                 # our own lock
    data.unlock()
    assert other.holder() is None
    other.lock('fourth')
    assert open(data.lock_path, encoding='utf-8').read() == 'fourth'
    other.unlock()


# ---------------------------------------------------------------- projects

def test_create_and_get(store, data, events):
    got = store.create(_project(), by='clientaaaa')
    assert got['rev'] == 1 and got['updated'] != '2026-01-01T00:00:00.000Z'
    with open(os.path.join(data.projects, 'pone.json'), encoding='utf-8') as f:
        text = f.read()
    body = parse_json(text)
    assert list(body) == ['format', 'version', 'exported', 'rev', 'project']
    assert body['format'] == 'canon-beat-mapper' and body['version'] == 1 and body['rev'] == 1
    assert body['exported'] == body['project']['updated'] == got['updated']
    assert text == js_json(body, 1)
    assert store.get('pone') == got
    assert events == [{'pid': 'pone', 'rev': 1, 'updated': got['updated'], 'changed': ['o', 'f'],
                       'by': 'clientaaaa'}]
    with pytest.raises(IdTaken):
        store.create(_project())


def test_get_refusals(store, data):
    for pid in ('nope', 'example', 'a/b', '', None):
        with pytest.raises(Gone) as e:
            store.get(pid)
        assert (e.value.status, e.value.code, e.value.message) == (410, 'gone', 'That project was deleted.')
    path = os.path.join(data.projects, 'pbad.json')

    def read_failed(content):
        with open(path, 'w', encoding='utf-8') as f:
            f.write(content)
        with pytest.raises(ApiError) as e:
            store.get('pbad')
        assert (e.value.status, e.value.code) == (500, 'read_failed')
        return e.value.message
    assert read_failed('{').startswith(f'Could not read {path}: ')
    assert read_failed('{"format": "x"}') == (f'Could not read {path}: it is not a Canon Beat Mapper project '
                                              f'file.')
    good = {'format': 'canon-beat-mapper', 'version': 1, 'rev': 3, 'project': serialize(_project('pother'))}
    assert read_failed(js_json(good)) == f'Could not read {path}: the project inside it is not pbad.'
    good['version'] = 2
    assert read_failed(js_json(good)) == 'That project was saved by a newer version of Canon Beat Mapper.'
    good['version'] = 1
    good['project']['id'] = 'pbad'
    good['rev'] = 'x'
    with open(path, 'w', encoding='utf-8') as f:
        f.write(js_json(good))
    read = store.get('pbad')
    assert read['rev'] == 0 and read['name'] == 'One'


WRONG_SHAPE = (
    {'id': 'pbad', 'stories': {'s1': 'notadict'}, 'ficIds': 'x'},
    {'id': 'pbad', 'originalId': 's1', 'ficIds': ['s1'],
     'stories': {'s1': {'role': 'original', 'text': 5, 'an': 'yes'}}},
    {'id': 'pbad', 'stories': {'s1': {'id': 's2'}}},
    {'id': 'pbad', 'stories': {'s1': {'id': 's1', 'title': 3}}},
    {'id': 'pbad', 'stories': {'s1': {'id': 's1', 'al': []}}},
    {'id': 'pbad', 'stories': {}, 'hidden': 'x'},
    {'id': 'pbad', 'stories': {}, 'originalId': 7},
)


@pytest.mark.parametrize('project', WRONG_SHAPE, ids=range(len(WRONG_SHAPE)))
def test_a_project_file_of_the_wrong_shape_is_read_failed_and_not_listed(store, data, caplog, project):
    """Design 3.2: a file that parses, with the right format, version and id, whose data is not in the shape the
    program writes, is refused by get() and skipped by list(); delete() still removes it."""
    path = os.path.join(data.projects, 'pbad.json')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(js_json({'format': 'canon-beat-mapper', 'version': 1, 'project': project}))
    with pytest.raises(ApiError) as e:
        store.get('pbad')
    assert (e.value.status, e.value.code, e.value.message) == \
        (500, 'read_failed', f'Could not read {path}: its project data is not in the expected shape.')
    with caplog.at_level(logging.WARNING):
        assert store.list() == []
    assert f'Skipped {path}: its project data is not in the expected shape.' in caplog.text
    store.delete('pbad')
    assert not os.path.exists(path)


def test_the_shape_check_accepts_what_the_program_writes(store):
    """Missing and null fields are the shape too: hydrate fills them in."""
    store.create(_project())
    store.create(hydrate(serialize(make_sample() | {'id': 'psample'})))
    for pid in ('pone', 'psample'):
        assert store.get(pid)['id'] == pid
    path = os.path.join(store.data.projects, 'pmin.json')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(js_json({'format': 'canon-beat-mapper', 'version': 1, 'project': {
            'id': 'pmin', 'originalId': None, 'ficIds': None, 'hidden': None,
            'stories': {'s1': {'id': 's1', 'title': None, 'author': None, 'text': None, 'an': None, 'al': None}}}}))
    assert store.get('pmin')['stories']['s1']['text'] == ''
    assert {e['id'] for e in store.list()} == {'pone', 'psample', 'pmin'}


def test_update_writes_a_new_rev_and_sends_the_changed_stories(store, events, data):
    store.create(_project())
    events.clear()

    def fn(p):
        p['stories']['f']['title'] = 'F2'
        return 'done'
    up = store.update('pone', fn, by='clientaaaa', job='j1', job_kind='analyse')
    assert up.result == 'done' and up.rev == 2 and up.project['rev'] == 2
    assert up.project['stories']['f']['title'] == 'F2' and store.get('pone') == up.project
    assert list(up.diff.stories) == ['f']
    assert events == [{'pid': 'pone', 'rev': 2, 'updated': up.project['updated'], 'changed': ['f'],
                       'by': 'clientaaaa', 'job': 'j1', 'jobKind': 'analyse'}]


def test_the_file_holds_the_canonical_form_that_get_returns(store, data):
    store.create(_project())
    up = store.update('pone', lambda p: (p['ficIds'].append('ghost'), p['stories']['f'].update(author=None)))
    assert up.diff.empty()                       # a ficIds entry without a story is not kept, a null author is ''
    up = store.update('pone', lambda p: (p['ficIds'].append('ghost'), p.update(name='Two')))
    body = parse_json(open(os.path.join(data.projects, 'pone.json'), encoding='utf-8').read())
    assert body['project']['ficIds'] == ['f'] and js_json(body['project']) == js_json(serialize(up.project))
    assert store.get('pone') == up.project


def test_an_update_that_changes_nothing_writes_nothing(store, events, data):
    store.create(_project())
    path = os.path.join(data.projects, 'pone.json')
    before = open(path, 'rb').read()
    events.clear()
    up = store.update('pone', lambda p: p['stories']['f'].update(title='F'))
    assert up.diff.empty() and up.rev == 1 and up.project['rev'] == 1
    assert open(path, 'rb').read() == before and events == []


def test_an_update_whose_fn_raises_changes_nothing(store, data):
    store.create(_project())
    before = open(os.path.join(data.projects, 'pone.json'), 'rb').read()

    def fn(p):
        p['name'] = 'half done'
        raise ApiError(400, 'invalid', 'no')
    with pytest.raises(ApiError):
        store.update('pone', fn)
    assert open(os.path.join(data.projects, 'pone.json'), 'rb').read() == before
    with pytest.raises(Gone):
        store.update('pmissing', fn)


def test_a_failed_write_is_write_failed_and_keeps_the_file(store, data, monkeypatch, events):
    store.create(_project())
    before = open(os.path.join(data.projects, 'pone.json'), 'rb').read()
    events.clear()

    def full(path, data):
        raise OSError(errno.ENOSPC, 'No space left on device')
    monkeypatch.setattr(store_mod, 'atomic_write', full)
    with pytest.raises(ApiError) as e:
        store.update('pone', lambda p: p.update(name='Two'))
    assert (e.value.status, e.value.code) == (500, 'write_failed')
    assert e.value.message == 'Storage is full. Delete old projects or save a project file.'
    assert open(os.path.join(data.projects, 'pone.json'), 'rb').read() == before and events == []


def test_a_failing_notify_does_not_fail_the_write(data, caplog):
    def notify(ev):
        raise RuntimeError('hub down')
    store = ProjectStore(data, notify)
    with caplog.at_level(logging.ERROR):
        store.create(_project())
    assert store.get('pone')['rev'] == 1 and 'hub down' in caplog.text


def test_delete(store, events, data):
    store.create(_project())
    events.clear()
    store.delete('pone', by='clientaaaa')
    assert not os.path.exists(os.path.join(data.projects, 'pone.json'))
    assert events == [{'pid': 'pone', 'rev': 1, 'updated': events[0]['updated'], 'changed': [], 'deleted': True,
                       'by': 'clientaaaa'}]
    with pytest.raises(Gone):
        store.delete('pone')
    with open(os.path.join(data.projects, 'pbad.json'), 'w') as f:
        f.write('not json')
    store.delete('pbad')                         # an unreadable file can still be deleted
    assert not store.exists('pbad')


def test_concurrent_updates_lose_nothing(store):
    store.create(_project())

    def bump(p):
        p['name'] = str(int(p['name']) + 1) if p['name'].isdigit() else '1'
    threads = [threading.Thread(target=lambda: [store.update('pone', bump) for _ in range(10)]) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    p = store.get('pone')
    assert p['name'] == '40' and p['rev'] == 41


def test_list_order_and_skipped_files(store, data, caplog):
    for pid, updated in (('pb', '2026-02-01T00:00:00.000Z'), ('pa', '2026-02-01T00:00:00.000Z'),
                         ('pc', '2026-03-01T00:00:00.000Z')):
        store.create(_project(pid))
        body = parse_json(open(os.path.join(data.projects, pid + '.json'), encoding='utf-8').read())
        body['project']['updated'] = updated
        with open(os.path.join(data.projects, pid + '.json'), 'w', encoding='utf-8') as f:
            f.write(js_json(body, 1))
    body['project'].pop('updated')
    body['project']['id'] = 'pz'
    with open(os.path.join(data.projects, 'pz.json'), 'w', encoding='utf-8') as f:
        f.write(js_json(body, 1))
    with open(os.path.join(data.projects, 'pbroken.json'), 'w', encoding='utf-8') as f:
        f.write('{')
    with open(os.path.join(data.projects, 'notes.txt'), 'w', encoding='utf-8') as f:
        f.write('x')
    with caplog.at_level(logging.WARNING):
        got = store.list()
    assert [e['id'] for e in got] == ['pc', 'pa', 'pb', 'pz']
    assert got[0] == {'id': 'pc', 'name': 'One', 'updated': '2026-03-01T00:00:00.000Z', 'nf': 1}
    assert 'pbroken.json' in caplog.text


def test_list_reads_only_changed_files(store, data, monkeypatch):
    store.create(_project('pa'))
    store.create(_project('pb'))
    reads = []
    real = ProjectStore._list_entry
    monkeypatch.setattr(ProjectStore, '_list_entry', lambda self, name, path: reads.append(name) or real(self, name, path))
    store.list()
    assert sorted(reads) == ['pa.json', 'pb.json']
    reads.clear()
    store.list()
    assert reads == []
    store.update('pa', lambda p: p.update(name='Renamed'))
    got = store.list()
    assert reads == ['pa.json'] and got[0]['name'] == 'Renamed'
    store.delete('pb')
    assert [e['id'] for e in store.list()] == ['pa']


def test_new_pid_avoids_existing_files(store, monkeypatch):
    store.create(_project('paaaaaaa0001'))
    draws = iter(['aaaaaaa0001', 'bbbbbbb0001'])
    monkeypatch.setattr('canon_beat_mapper.model.rid', lambda: next(draws))
    assert store.new_pid() == 'pbbbbbbb0001'


def test_the_example_round_trips_through_a_file(store):
    p = hydrate(make_sample())
    p['id'] = 'pex'
    got = store.create(p)
    want = serialize(hydrate(make_sample()))
    got_s = serialize(got)
    assert js_json({**got_s, 'id': 'x', 'updated': 'x'}) == js_json({**want, 'id': 'x', 'updated': 'x'})


# ---------------------------------------------------------------- prefs

def test_prefs_defaults_and_normalising(data):
    prefs = Prefs(data)
    assert prefs.get() == {'engine': '', 'models': {'api': '', 'ollama': ''}, 'queue': {'paused': False, 'conc': 1}}
    with open(os.path.join(data.path, 'prefs.json'), 'w', encoding='utf-8') as f:
        f.write('{"engine": "claude", "models": {"api": 5, "ollama": "llama3"}, "queue": {"paused": 1, "conc": 9},'
                ' "extra": true}')
    assert Prefs(data).get() == {'engine': '', 'models': {'api': '', 'ollama': 'llama3'},
                                 'queue': {'paused': False, 'conc': 3}}
    with open(os.path.join(data.path, 'prefs.json'), 'w', encoding='utf-8') as f:
        f.write('{"queue": {"conc": 1e999}}')      # parses as infinity
    assert Prefs(data).get()['queue']['conc'] == 3
    with open(os.path.join(data.path, 'prefs.json'), 'w', encoding='utf-8') as f:
        f.write('not json')
    assert Prefs(data).get()['engine'] == ''


def test_prefs_update_and_set(data):
    prefs = Prefs(data)
    assert prefs.set(engine='api') is True
    assert prefs.set(engine='api') is False
    assert prefs.update(lambda d: d['queue'].update(conc=2.7)) is True
    assert prefs.get()['queue'] == {'paused': False, 'conc': 2}
    on_disk = parse_json(open(os.path.join(data.path, 'prefs.json'), encoding='utf-8').read())
    assert on_disk == prefs.get() and Prefs(data).get() == prefs.get()
    mine = prefs.get()
    mine['engine'] = 'quick'
    assert prefs.get()['engine'] == 'api'


def test_prefs_update_from_8_threads_loses_no_change(data):
    prefs = Prefs(data)
    barrier = threading.Barrier(8)

    def work(n):
        barrier.wait()
        for _ in range(20):
            prefs.update(lambda d: d['models'].update(api=d['models']['api'] + str(n)))
    threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    got = prefs.get()['models']['api']
    assert sorted(got) == sorted(''.join(str(n) * 20 for n in range(8)))
    assert Prefs(data).get()['models']['api'] == got


def test_a_failed_prefs_write_changes_nothing(data, monkeypatch):
    prefs = Prefs(data)

    def fail(path, b):
        raise OSError(errno.EACCES, 'Permission denied')
    monkeypatch.setattr(store_mod, 'atomic_write', fail)
    with pytest.raises(ApiError) as e:
        prefs.set(engine='api')
    assert e.value.code == 'write_failed' and prefs.get()['engine'] == ''
