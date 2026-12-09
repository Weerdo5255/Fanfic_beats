"""undo: diffs of one write, the steps made from them, applying a step to a project changed since, and the stacks."""
import copy

from canon_beat_mapper.undo import Diff, Step, UndoStore, apply_undo, diff_project, step_from_diff


def _story(sid, role='fanfic', title=None):
    return {'id': sid, 'role': role, 'title': title or sid.upper(), 'author': '', 'engine': None, 'model': None,
            'analyzedAt': None, 'textEdited': None, 'an': None, 'al': None, 'text': 'text of ' + sid}


def _project():
    return {'id': 'p', 'name': 'P', 'created': 'c', 'updated': 'u', 'originalId': 'o', 'ficIds': ['a', 'b', 'c'],
            'hidden': [], 'stories': {s: _story(s, 'original' if s == 'o' else 'fanfic') for s in 'oabc'}}


def _step(before, change):
    """The step of one change, and the project after it as a fresh read (the step shares its records)."""
    after = copy.deepcopy(before)
    change(after)
    return step_from_diff(diff_project(before, after)), copy.deepcopy(after)


def test_diff_project():
    before = _project()
    after = copy.deepcopy(before)
    assert diff_project(before, after).empty()
    after['updated'] = 'later'                    # not an undoable field
    assert diff_project(before, after).empty()
    after['name'] = 'Q'
    after['stories']['a']['title'] = 'A2'
    del after['stories']['b']
    after['ficIds'].remove('b')
    after['stories']['d'] = _story('d')
    after['ficIds'].append('d')
    d = diff_project(before, after)
    assert d.fields == {'name': ('P', 'Q')}
    assert d.fic_ids == (['a', 'b', 'c'], ['a', 'c', 'd'])
    assert d.changed_sids() == ['a', 'd', 'b']
    assert d.stories['d'][0] is None and d.stories['b'][1] is None


def test_step_entries():
    before = _project()

    def change(p):
        p['name'] = 'Q'
        p['stories']['a']['title'] = 'A2'
        p['stories']['a']['textEdited'] = 'now'
        del p['stories']['b']
        p['ficIds'].remove('b')
        p['stories']['d'] = _story('d')
        p['ficIds'].append('d')
    step, _ = _step(before, change)
    assert step.entries == [
        {'kind': 'field', 'key': 'name', 'before': 'P', 'after': 'Q'},
        {'kind': 'sfield', 'sid': 'a', 'key': 'title', 'before': 'A', 'after': 'A2'},
        {'kind': 'sfield', 'sid': 'a', 'key': 'textEdited', 'before': None, 'after': 'now'},
        {'kind': 'story', 'sid': 'd', 'before': None, 'after': _story('d')},
        {'kind': 'story', 'sid': 'b', 'before': _story('b'), 'after': None, 'index': 2},
        {'kind': 'ficIds', 'removed': [{'id': 'b', 'index': 1}], 'added': ['d']}]


def test_undo_all():
    before = _project()

    def change(p):
        p['name'] = 'Q'
        p['stories']['a']['title'] = 'A2'
        del p['stories']['b']
        p['ficIds'].remove('b')
        p['stories']['d'] = _story('d')
        p['ficIds'].append('d')
    step, p = _step(before, change)
    assert apply_undo(p, step) == 'all'
    assert p == before
    assert list(p['stories']) == list(before['stories'])          # b comes back where it was
    assert p['ficIds'] == ['a', 'b', 'c']


def test_undo_in_part_keeps_changes_made_since():
    before = _project()
    step, p = _step(before, lambda p: (p.update(name='Q'), p['stories']['a'].update(title='A2')))
    p['stories']['a']['title'] = 'other tab'       # changed since: kept
    p['stories']['c']['title'] = 'job'             # not in the step: kept
    assert apply_undo(p, step) == 'part'
    assert p['name'] == 'P' and p['stories']['a']['title'] == 'other tab' and p['stories']['c']['title'] == 'job'


def test_undo_none_leaves_the_project_unchanged():
    before = _project()
    step, p = _step(before, lambda p: p.update(name='Q'))
    p['name'] = 'R'
    p['ficIds'] = ['a', 'b']                       # a ficIds change alone is not written back with 'none'
    p['stories']['z'] = _story('z')
    p['ficIds'].append('zz')
    snapshot = copy.deepcopy(p)
    assert apply_undo(p, step) == 'none'
    assert p == snapshot


def test_undo_of_a_removal_reinserts_at_the_old_index_keeping_other_changes():
    before = _project()

    def remove_b(p):
        del p['stories']['b']
        p['ficIds'].remove('b')
    step, p = _step(before, remove_b)
    p['stories']['e'] = _story('e')                # another tab added a fanfic
    p['ficIds'].insert(0, 'e')
    del p['stories']['c']                          # and removed one
    p['ficIds'].remove('c')
    assert apply_undo(p, step) == 'all'
    assert p['ficIds'] == ['e', 'b', 'a']           # min(index 1, len) in the list as it is now
    assert list(p['stories']) == ['o', 'a', 'b', 'e']


def test_undo_of_an_add_drops_the_id_only_when_its_story_goes():
    before = _project()

    def add_d(p):
        p['stories']['d'] = _story('d')
        p['ficIds'].append('d')
    step, p = _step(before, add_d)
    assert apply_undo(copy.deepcopy(p), step) == 'all'
    p['stories']['d']['title'] = 'edited since'    # the story differs: it stays, and so does its id
    q = copy.deepcopy(p)
    assert apply_undo(q, step) == 'none' and q['ficIds'] == ['a', 'b', 'c', 'd']


def test_ficids_only_step_and_dangling_ids():
    before = _project()
    step, p = _step(before, lambda p: p.update(ficIds=['c', 'a', 'b']))
    assert [e['kind'] for e in step.entries] == ['ficIds']
    assert step.entries[0] == {'kind': 'ficIds', 'removed': [], 'added': []}
    p['ficIds'].append('ghost')
    assert apply_undo(p, step) == 'all' and p['ficIds'] == ['c', 'a', 'b']


def test_restored_values_are_copies():
    before = _project()
    before['stories']['a']['an'] = {'events': [{'id': 'e1'}]}
    step, p = _step(before, lambda p: p['stories']['a'].update(an=None))
    apply_undo(p, step)
    p['stories']['a']['an']['events'].clear()
    q = copy.deepcopy(before)
    q['stories']['a']['an'] = None
    apply_undo(q, step)
    assert q['stories']['a']['an'] == {'events': [{'id': 'e1'}]}


def test_undo_store_stacks():
    u = UndoStore()
    assert u.pop('c1', 'p') is None and not u.available('c1', 'p')
    steps = [Step([{'kind': 'field', 'key': 'name', 'before': str(n), 'after': str(n + 1)}]) for n in range(25)]
    for s in steps:
        u.push('c1', 'p', s)
    u.push('c2', 'p', Diff(fields={'name': ('a', 'b')}))
    u.push('c1', 'q', steps[0])
    assert u.available('c1', 'p')
    popped = []
    while (s := u.pop('c1', 'p')) is not None:
        popped.append(s)
    assert popped == steps[:4:-1]                  # 20 newest, newest first
    assert u.pop('c2', 'p').entries == [{'kind': 'field', 'key': 'name', 'before': 'a', 'after': 'b'}]
    u.push('c1', 'p', steps[0])
    u.push('c2', 'p', steps[0])
    u.drop_client('c1')
    assert not u.available('c1', 'p') and not u.available('c1', 'q') and u.available('c2', 'p')
    u.push('c1', 'q', steps[0])
    u.drop_project('p')
    assert not u.available('c2', 'p') and u.available('c1', 'q')
    assert UndoStore(depth=2).depth == 2
