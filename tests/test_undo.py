"""undo: diffs of one write, the steps made from them, applying a step to a project changed since, and the stacks."""
import copy

import pytest

from canon_beat_mapper.jscompat import ms_from_iso
from canon_beat_mapper.model import an_fp
from canon_beat_mapper.undo import (
    Diff,
    JobWrites,
    Step,
    UndoStore,
    apply_undo,
    diff_project,
    step_from_diff,
    text_fp,
)

AT = '2026-12-01T10:00:00.000Z'
LATER = '2026-12-05T00:00:00.000Z'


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
        {'kind': 'story', 'sid': 'b', 'before': _story('b'), 'after': None, 'index': 2, 'origFp': ''},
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


def _analysed(p):
    """p with its original and fanfic b analysed at AT, and b compared."""
    for sid in 'ob':
        p['stories'][sid].update(engine='quick', analyzedAt=AT, an={'events': [{'id': 'e1'}]})
    p['stories']['b']['al'] = {'beats': {'e1': {'o': 'e1', 'rel': 'same'}}}
    return p


def _job_writes(p, sid, jobs, at=LATER, text=None):
    """What an analysis (of `text`, by default the story's text) and then a comparison write into story sid, recorded
    in jobs as jobrun records them."""
    s = p['stories'][sid]
    s.update(engine='quick', model=None, analyzedAt=at, an={'events': [{'id': 'e9'}]}, al=None)
    jobs.analysed(p['id'], s, s['text'] if text is None else text)
    s['al'] = {'beats': {'e9': {'o': None, 'rel': 'new'}}, 'omitted': {'e1': ''}}
    jobs.compared(p['id'], s)


def _add_d(p):
    p['stories']['d'] = _story('d')
    p['ficIds'].append('d')


def test_undo_of_an_add_removes_it_after_jobs_wrote_into_it():
    before = _project()
    step, p = _step(before, _add_d)
    jobs = JobWrites()
    _job_writes(p, 'd', jobs)                      # its analysis and comparison landed: job results are no step
    q = copy.deepcopy(p)
    assert apply_undo(q, step, jobs) == 'all'
    assert 'd' not in q['stories'] and q['ficIds'] == ['a', 'b', 'c']
    # what other writes add to a comparison, and a textEdited that only dates the (unchanged) text, do not keep it
    p['stories']['d']['al'].update(stale=True, omitted={})
    p['stories']['d']['textEdited'] = LATER
    assert apply_undo(p, step, jobs) == 'all' and 'd' not in p['stories']


@pytest.mark.parametrize('key, value', [('title', 'renamed'), ('author', 'someone'), ('text', 'rewritten'),
                                        ('role', 'original')])
def test_undo_of_an_add_keeps_it_once_a_user_field_changed(key, value):
    before = _project()
    step, p = _step(before, _add_d)
    jobs = JobWrites()
    _job_writes(p, 'd', jobs)
    p['stories']['d'][key] = value
    q = copy.deepcopy(p)
    assert apply_undo(p, step, jobs) == 'none' and p == q


@pytest.mark.parametrize('jobs', [JobWrites(), None])
@pytest.mark.parametrize('edit', ['an', 'al'])
def test_undo_of_an_add_keeps_it_after_a_hand_edit_of_its_beats(edit, jobs):
    """A beat or match edited since (in any tab) keeps the added story, as a changed title does. Without a record of
    what jobs wrote (None), every change to an or al counts as a hand edit."""
    before = _project()
    step, p = _step(before, _add_d)
    _job_writes(p, 'd', jobs or JobWrites())
    s = p['stories']['d']
    if edit == 'an':
        s['an']['events'].append({'id': 'e10', 'title': 'by hand'})
    else:
        s['al']['beats']['e9'] = {'o': 'e1', 'rel': 'altered', 'note': 'by hand'}
    q = copy.deepcopy(p)
    assert apply_undo(p, step, jobs) == 'none' and p == q


def test_undo_of_a_removal_marks_the_comparison_stale_after_the_original_was_analysed_again():
    before = _analysed(_project())

    def remove_b(p):
        del p['stories']['b']
        p['ficIds'].remove('b')
    step, p = _step(before, remove_b)
    assert step.entries[0]['origFp'] == an_fp(before['stories']['o'])
    q = copy.deepcopy(p)
    assert apply_undo(q, step) == 'all' and q == before           # the original unchanged: the comparison is current
    p['stories']['o'].update(analyzedAt=LATER, an={'events': [{'id': 'e2'}]})
    assert apply_undo(p, step) == 'all'
    assert p['stories']['b']['al'] == {**before['stories']['b']['al'], 'stale': True}
    assert step.entries[0]['before']['al'].get('stale') is None   # the step keeps its own copy


def test_a_comparison_put_back_by_a_field_entry_is_marked_stale_too():
    before = _analysed(_project())
    step, p = _step(before, lambda p: p['stories']['b']['al']['beats'].update(e1={'o': None, 'rel': 'new'}))
    assert step.entries[0]['origFp'] == an_fp(before['stories']['o'])
    p['stories']['o']['analyzedAt'] = LATER
    assert apply_undo(p, step) == 'all' and p['stories']['b']['al']['stale'] is True


EDITED_BEFORE = '2026-11-01T00:00:00.000Z'
EDITED = '2026-12-02T00:00:00.000Z'


def _text_edit():
    """Fanfic b analysed at AT, its text edited at EDITED: the step and the project after it."""
    before = _analysed(_project())
    before['stories']['b']['textEdited'] = EDITED_BEFORE
    step, p = _step(before, lambda p: p['stories']['b'].update(text='new text', textEdited=EDITED))
    return before, step, p


def test_a_text_entry_carries_its_textedited():
    _, step, _ = _text_edit()
    assert step.entries == [{'kind': 'sfield', 'sid': 'b', 'key': 'text', 'before': 'text of b', 'after': 'new text',
                             'at': AT, 'edited': [EDITED_BEFORE, EDITED]}]


def test_undo_of_a_text_edit_not_analysed_since_puts_textedited_back():
    before, step, p = _text_edit()
    p['stories']['b']['textEdited'] = '2026-12-03T00:00:00.000Z'  # edited again since, back to the same text
    assert apply_undo(p, step) == 'all' and p == before


@pytest.mark.parametrize('made_from, hint', [('new text', True), ('text of b', False)])
def test_undo_of_a_text_edit_after_a_new_analysis(made_from, hint):
    """The text put back counts as edited after the analysis stored since unless that analysis was made from it."""
    _, step, p = _text_edit()
    jobs = JobWrites()
    _job_writes(p, 'b', jobs, text=made_from)
    assert apply_undo(p, step, jobs) == 'all'
    s = p['stories']['b']
    assert s['text'] == 'text of b' and s['an'] == {'events': [{'id': 'e9'}]} and s['analyzedAt'] == LATER
    if hint:
        assert s['textEdited'] > s['analyzedAt']                   # the page shows "edited after the last analysis"
        assert ms_from_iso(s['textEdited']) is not None
    else:
        assert s['textEdited'] == EDITED_BEFORE


@pytest.mark.parametrize('at, hint', [('2026-12-01T12:00:00.000Z', False), (EDITED, True), (LATER, True)])
def test_undo_of_a_text_edit_judges_an_unknown_analysis_by_time(at, hint):
    """An analysis JobWrites does not know: one that read the text before the edit was made from the text put back."""
    _, step, p = _text_edit()
    _job_writes(p, 'b', JobWrites(), at=at)
    assert apply_undo(p, step) == 'all'
    s = p['stories']['b']
    assert (s['textEdited'] > s['analyzedAt']) is hint and (hint or s['textEdited'] == EDITED_BEFORE)


def test_job_writes():
    jobs = JobWrites()
    s = {'id': 'b', 'analyzedAt': AT, 'engine': 'quick', 'an': {'events': []}, 'al': {'beats': {}, 'stale': True}}
    assert jobs.text_of('p', s) is None and not jobs.made('p', s, 'an') and not jobs.made('p', s, 'al')
    assert jobs.made('p', {'id': 'b', 'an': None}, 'an')
    jobs.analysed('p', s, 'the text \ud800')                     # a lone surrogate is a text like any other
    jobs.compared('p', {**s, 'al': {'beats': {}, 'omitted': {'e1': 'gone'}}})
    assert jobs.text_of('p', s) == text_fp('the text \ud800') and jobs.made('p', s, 'an') and jobs.made('p', s, 'al')
    assert jobs.text_of('p', {**s, 'engine': 'ollama'}) is None and not jobs.made('q', s, 'an')
    jobs.LIMIT = 2
    jobs.compared('p', {'id': 'c', 'al': {'beats': {'x': {}}}})
    assert not jobs.made('p', s, 'an') and jobs.made('p', s, 'al')    # the oldest entry went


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
