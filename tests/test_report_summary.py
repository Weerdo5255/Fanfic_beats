"""Comparison report sentences (REPORT.md 3): Appendix A exactly, and every form 8.1 lists."""
from __future__ import annotations

import copy

import pytest

from canon_beat_mapper.report.data import build_report_data
from canon_beat_mapper.report.summary import (fic_summary, join, overall_summary, pair_summary, plural,
                                              selected_pairs)
from tests.test_report_projects import (example_project, project_mixed, project_no_fics, project_none_compared,
                                        project_one_fic, project_zero_events, rel_project)


def D(p):
    return build_report_data(p)


def lines(p, fid):
    return fic_summary(D(p), fid)['lines']


# ---------------------------------------------------------------- Appendix A

OVERALL = [
    'The original, “Romeo and Juliet”, has 24 beats, 12 of them major. All 3 fanfics are compared with it.',
    '“Wake Before Dawn” is the closest retelling (76% similar) and “Rival Roasters” the loosest (66%).',
    'All 3 fanfics keep 8 canon beats, the same or altered: “Meeting at the feast” (beat 4), “Balcony vows” (beat 6), '
    '“Secret wedding” (beat 8), “Romeo kills Tybalt” (beat 11), “Romeo banished” (beat 12) and 3 more.',
    'All 3 fanfics drop 2 canon beats: “Tybalt swears revenge” (beat 5) and “Romeo refuses to fight” (beat 9).',
    '9 canon beats are kept, the same or altered, by only one fanfic: “Romeo pines for Rosaline” (beat 2, in “Rival '
    'Roasters”), “Paris asks for Juliet” (beat 3, in “The Nurse\'s Tale”), “The Nurse as go-between” (beat 7, in “The '
    'Nurse\'s Tale”), “Wedding night” (beat 13, in “The Nurse\'s Tale”), “The Nurse turns” (beat 15, in “The Nurse\'s '
    'Tale”) and 4 more.',
    'Together the fanfics add 4 beats of their own; the biggest are “Flight from Verona” in “Wake Before Dawn” (major '
    'beat), “Alone in the nursery” in “The Nurse\'s Tale” (major beat) and “Susan\'s death” in “The Nurse\'s Tale” '
    '(minor beat).',
    'The two most alike are “Wake Before Dawn” and “Rival Roasters”, which agree on 78% of the canon; the most '
    'different are “The Nurse\'s Tale” and “Rival Roasters” (58%, the same as 1 other pair).',
]

FA = [
    'Its first change to a major beat comes at “Romeo\'s suicide” (beat 21), which it turns around.',
    'The comparison notes: Departs at the vault, about 60% through: Balthasar\'s delay lets Juliet wake before Romeo '
    'drinks, so neither lover dies.',
    'It keeps 10 of the 12 major beats, the same or altered.',
    'It turns around “Romeo\'s suicide” (beat 21) and drops “Juliet\'s suicide” (beat 22).',
    'It adds 1 beat of its own: “Flight from Verona” (major beat, at 82%).',
    'It tells 1 beat out of canon order: “Romeo kills Paris” (beat 20) now comes after “Romeo\'s suicide” (beat 21).',
    'The canon beats it retells sit on average 20 points away from their place in the original, mostly earlier; the '
    'biggest shift is “Laid in the tomb” at 37% against 76% for “Juliet\'s false death” (beat 17).',
    'The character who moves furthest from the original is Mercutio: traits 70% alike, motives 50%.',
    'The Nurse does not appear.',
    'It adds 1 character: Balthasar.',
    'Themes kept: love, feud and family. Dropped: fate, haste and death. Added: mercy and chance.',
    'Of the other fanfics it is most like “Rival Roasters” (78% agreement) and least like “The Nurse\'s Tale” (58%).',
]

FB = [
    'Its first change to a major beat comes at “Balcony vows” (beat 6), which it alters.',
    'It tells 1 beat out of canon order: “Balcony vows” (beat 6) now comes after “The Nurse as go-between” (beat 7).',
    'The canon beats it retells sit on average 5 points away from their place in the original; the biggest shift is '
    '“Carrying messages” at 19% against 28% for “The Nurse as go-between” (beat 7).',
    'It adds 2 characters: Lady Capulet and Susan.',
    'It agrees with each of the other fanfics on about 58% of the canon.',
]

FC = [
    'Its first change to a major beat comes at “Secret wedding” (beat 8), which it alters.',
    'Renamed: Friar Laurence is now Larry, The Nurse is now Nell and Lord Capulet is now Mr Capulet.',
]

PAIR1 = ('“Wake Before Dawn” and “The Nurse\'s Tale” agree on 58% of the canon and treat 8 of its 24 beats the same '
         'way. They differ most on “Mercutio killed” (beat 10), which “Wake Before Dawn” keeps the same and “The '
         'Nurse\'s Tale” drops; “Juliet\'s suicide” (beat 22), which “Wake Before Dawn” drops and “The Nurse\'s Tale” '
         'keeps the same; and “Street brawl” (beat 1), which “Wake Before Dawn” keeps the same and “The Nurse\'s '
         'Tale” drops.')


@pytest.fixture(scope='module')
def ex():
    return D(example_project())


def test_appendix_a_overall(ex):
    assert overall_summary(ex) == OVERALL


def test_appendix_a_fics(ex):
    fa = fic_summary(ex, 'fa')
    assert fa['headline'] == '76% similar.'
    assert fa['verdict'] == example_project()['stories']['fa']['al']['verdict']
    assert fa['lines'] == FA
    fb = fic_summary(ex, 'fb')['lines']
    fc = fic_summary(ex, 'fc')['lines']
    assert all(x in fb for x in FB)
    assert all(x in fc for x in FC)


def test_appendix_a_pairs(ex):
    ps = pair_summary(ex)
    assert len(ps) == 3 and ps[0] == PAIR1


# ---------------------------------------------------------------- helpers

def test_plural():
    assert plural(0, 'beat') == '0 beats' and plural(1, 'beat') == '1 beat' and plural(2, 'other pair') == '2 other pairs'


def test_join():
    xs = list('abcdefg')
    assert join([]) == ''
    assert join(xs[:1]) == 'a'
    assert join(xs[:2]) == 'a and b'
    assert join(xs[:3]) == 'a, b and c'
    assert join(xs[:5]) == 'a, b, c, d and e'
    assert join(xs[:6]) == 'a, b, c, d, e and 1 more'
    assert join(xs) == 'a, b, c, d, e and 2 more'
    assert join(xs, 3) == 'a, b, c and 4 more'
    assert join(xs, 100) == 'a, b, c, d, e, f and g'


# ---------------------------------------------------------------- O1

def o1(p):
    return overall_summary(D(p))[0]


def test_o1_beats():
    assert o1(project_zero_events()).startswith('The original, “Romeo and Juliet”, has no beats.')
    assert o1(rel_project(['major'], [['same']])).startswith('The original, “Orig”, has 1 beat, a major one.')
    assert o1(rel_project(['minor'], [['same']])).startswith('The original, “Orig”, has 1 beat, not a major one.')
    assert ', none of them major.' in o1(rel_project(['minor', 'detail'], [['same', 'same']]))
    assert ', all of them major.' in o1(rel_project(['major', 'major'], [['same', 'same']]))


def test_o1_fanfic_states():
    assert o1(project_no_fics()).endswith(' The project has no fanfics yet.')
    assert o1(project_none_compared()).endswith(
        ' None of its 3 fanfics are compared with it yet: “Wake Before Dawn” is not compared yet; “The Nurse\'s Tale” '
        'needs comparing again; “Rival Roasters” is not analysed yet.')
    p = project_one_fic()
    p['stories']['fa']['al'] = None
    assert o1(p).endswith(' Its one fanfic is not compared with it yet: “Wake Before Dawn” is not compared yet.')
    assert o1(project_one_fic()).endswith(' Its one fanfic is compared with it.')
    assert o1(rel_project(['major'], [['same'], ['altered']])).endswith(' Both fanfics are compared with it.')
    assert o1(example_project()).endswith(' All 3 fanfics are compared with it.')
    p = example_project()
    p['stories']['fb']['al'] = None
    p['stories']['fc']['al']['stale'] = True
    assert o1(p).endswith(' 1 of 3 fanfics is compared with it; “The Nurse\'s Tale” is not compared yet; “Rival '
                          'Roasters” needs comparing again.')
    assert ' 2 of 5 fanfics are compared with it;' in o1(project_mixed())


def test_o8_and_o2b():
    out = overall_summary(D(project_none_compared()))
    assert out[-1] == 'Compare a fanfic in Sources, then export again to see the differences.' and len(out) == 2
    out = overall_summary(D(project_one_fic()))
    assert out == [out[0], '“Wake Before Dawn” is 76% similar to the original.']
    assert overall_summary(D(project_no_fics()))[1:] == []


# ---------------------------------------------------------------- O2-O7 and n == 2

def test_o2_ties():
    p = rel_project(['major', 'minor'], [['same', 'same'], ['same', 'same'], ['altered', None]])
    s = overall_summary(D(p))[1]
    assert s.startswith('“Fic 1” and “Fic 2” are the closest retellings (') and ' similar) and “Fic 3” the loosest (' in s
    p = rel_project(['major'], [['same'], ['same']])
    s = overall_summary(D(p))[1]
    assert s.startswith('“Fic 1” and “Fic 2” are the closest retellings (') and s.endswith(' similar).')
    p = rel_project(['major', 'minor'], [['same', 'same'], ['altered', None], ['altered', None]])
    s = overall_summary(D(p))[1]
    assert s.startswith('“Fic 1” is the closest retelling (') and s.endswith(') and “Fic 2” and “Fic 3” the loosest ('
                                                                             + s.rsplit('(', 1)[1])


def test_two_fanfics():
    p = rel_project(['major', 'minor'], [['same', None], [None, 'altered']])
    out = overall_summary(D(p))
    assert out[1].startswith('“Fic ')
    assert 'No canon beat is kept by both fanfics.' in out
    assert 'Neither fanfic adds beats of its own.' in out
    assert not any(s.startswith('The two most alike') or s.startswith('Every pair') for s in out)
    f1 = lines(p, 'f1')
    assert f1[-1].startswith('It agrees with “Fic 2” on ') and f1[-1].endswith(' of the canon.')
    p = rel_project(['major', 'minor'], [['same', 'same'], ['same', None]])
    assert 'Both fanfics keep 1 canon beat, the same or altered: “Beat 1” (beat 1).' in overall_summary(D(p))


@pytest.mark.parametrize('new,want', [
    ({}, 'None of the fanfics adds beats of its own.'),
    ({1: [('Picnic', 'detail', 50)]}, 'Only “Fic 2” adds a beat of its own: “Picnic” (small detail).'),
    ({0: [('Picnic', 'minor', 50)], 2: [('Duel', 'major', 60)]},
     'Together the fanfics add 2 beats of their own: “Duel” in “Fic 3” (major beat) and “Picnic” in “Fic 1” (minor '
     'beat).'),
    ({0: [('A', 'minor', 5), ('B', 'detail', 6)], 1: [('C', 'major', 7), ('D', 'minor', 8)]},
     'Together the fanfics add 4 beats of their own; the biggest are “C” in “Fic 2” (major beat), “A” in “Fic 1” '
     '(minor beat) and “D” in “Fic 2” (minor beat).'),
])
def test_o6(new, want):
    p = rel_project(['major', 'minor'], [['same', 'same'], ['same', 'same'], ['same', 'same']], new=new)
    assert want in overall_summary(D(p))


def test_o7_all_equal():
    p = rel_project(['major', 'minor'], [['same', 'same'], ['same', 'same'], ['same', 'same']])
    assert 'Every pair of fanfics agrees on about 100% of the canon.' in overall_summary(D(p))


def test_o7_as_does_and_same_as():
    p = rel_project(['minor'] * 4, [['same'] * 4, ['same'] * 4, ['same', 'same', None, None],
                                    ['same', 'same', None, None]])
    s = next(x for x in overall_summary(D(p)) if x.startswith('The two most alike'))
    assert ', which agree on 100% of the canon (as does 1 other pair);' in s
    assert '(50%, the same as 3 other pairs).' in s


# ---------------------------------------------------------------- per fanfic

def test_f1_forms():
    assert lines(rel_project(['major', 'minor'], [['same', 'same']]), 'f1')[0] == 'It keeps every canon beat the same.'
    assert lines(rel_project(['minor', 'minor'], [['same', 'altered']]), 'f1')[0] == \
        'Its first change comes at “Beat 2” (beat 2), which it alters.'
    assert lines(rel_project(['major', 'minor'], [['same', None]]), 'f1')[0] == \
        'It keeps every major beat the same; its first change comes at “Beat 2” (beat 2), which it drops.'
    assert lines(rel_project(['minor', 'major'], [['altered', 'inverted']]), 'f1')[0] == \
        'Its first change to a major beat comes at “Beat 2” (beat 2), which it turns around.'


def test_f3_forms():
    assert 'It keeps the one major beat, the same or altered.' in lines(rel_project(['major'], [['altered']]), 'f1')
    assert 'It does not keep the one major beat.' in lines(rel_project(['major', 'minor'], [[None, 'same']]), 'f1')
    assert 'It keeps none of the 3 major beats.' in lines(
        rel_project(['major'] * 3, [[None, 'inverted', None]]), 'f1')
    assert 'It keeps all 3 major beats, the same or altered.' in lines(
        rel_project(['major'] * 3, [['same', 'altered', 'same']]), 'f1')
    assert 'It turns around “Beat 2” (beat 2) and drops “Beat 1” (beat 1) and “Beat 3” (beat 3).' in lines(
        rel_project(['major'] * 3, [[None, 'inverted', None]]), 'f1')


def test_f5_and_f6():
    p = rel_project(['minor'] * 3, [[('same', 50), ('same', 10), ('same', 70)]],
                    new={0: [('Coda', 'detail', 95), ('Prologue', 'major', 2)]})
    ls = lines(p, 'f1')
    assert 'It adds 2 beats of its own: “Prologue” (major beat, at 2%) and “Coda” (small detail, at 95%).' in ls
    assert 'It tells 1 beat out of canon order: “Beat 1” (beat 1) now comes after “Beat 2” (beat 2).' in ls
    p = rel_project(['minor'] * 2, [['same', 'same']])
    ls = lines(p, 'f1')
    assert "It keeps the canon's order for every beat it retells." in ls and 'It adds no beats of its own.' in ls


def test_f6_repeat_comes_up_again():
    p = rel_project(['minor'] * 3, [['same', 'same', 'same']])
    f = p['stories']['f1']
    f['an']['events'].append({'id': 'r1', 'pos': 90, 'weight': 'minor', 'fn': 'setup', 'title': 'Again',
                              'summary': '', 'chars': [], 'drivers': [], 'outcome': ''})
    f['al']['beats']['r1'] = {'o': 'e1', 'rel': 'altered', 'sim': .2, 'note': ''}
    assert 'It tells 1 beat out of canon order: “Beat 1” (beat 1) comes up again after “Beat 3” (beat 3).' in \
        lines(p, 'f1')


def test_f6_repeat_that_is_the_stronger_match():
    """The canon beat is told in its place (altered) and again later (the same beat, so the stronger match): the
    later telling is a repeat, not a move."""
    p = rel_project(['minor'] * 3, [['altered', 'same', 'same']])
    f = p['stories']['f1']
    f['an']['events'].append({'id': 'r1', 'pos': 90, 'weight': 'minor', 'fn': 'setup', 'title': 'Again, in full',
                              'summary': '', 'chars': [], 'drivers': [], 'outcome': ''})
    f['al']['beats']['r1'] = {'o': 'e1', 'rel': 'same', 'sim': .9, 'note': ''}
    assert 'It tells 1 beat out of canon order: “Beat 1” (beat 1) comes up again after “Beat 3” (beat 3).' in \
        lines(p, 'f1')


def test_f6_more_than_three():
    p = rel_project(['minor'] * 6, [[('same', 90), ('same', 80), ('same', 70), ('same', 60), ('same', 50),
                                     ('same', 40)]])
    s = next(x for x in lines(p, 'f1') if x.startswith('It tells'))
    assert s.startswith('It tells 5 beats out of canon order: ') and s.endswith('; and 2 more.')


def f7(shifts):
    rel = [('same', 10 + 20 * i + x) for i, x in enumerate(shifts)]
    return next(x for x in lines(rel_project(['minor'] * len(shifts), [rel]), 'f1') if x.startswith('The canon beats'))


def test_f7_edges():
    # two retold beats with the same shift each (one retold beat has its own wording, test_f7_one_beat)
    assert f7([4.4999, 4.4999]).endswith('as in the original (on average 4 points away).')
    assert f7([4.5, 4.5]).startswith('The canon beats it retells sit on average 5 points away from their place in the '
                                     'original; the biggest')       # mean shift 4.5: no direction
    assert f7([0, 0]).endswith('(on average 0 points away).')
    assert f7([0.6, 0.6]).endswith('(on average 1 point away).')
    assert ', mostly earlier;' in f7([-5, -5])
    assert ', mostly later;' in f7([5, 5])
    assert 'original; the biggest' in f7([-4.9, -4.9, -4.9, 10])    # mean > -5: no direction


def test_f7_majority_rule():
    assert 'original; the biggest shift is “X 1” at -50% against 10%' in f7([-60, 5, 5, 5, 5, 5])
    assert ', mostly earlier;' in f7([-8, -8, 1])


def test_f7_names_an_outlier_even_when_the_mean_is_small():
    """A mean under 5 points does not hide one beat told far from its place: the 10-point edge is graph 4's
    direct-label threshold, so the sentence and the graph agree."""
    s = f7([0] * 14 + [-64])                                         # drift 4.27
    assert s == ('The canon beats it retells sit on average 4 points away from their place in the original; the '
                 'biggest shift is “X 15” at 226% against 290% for “Beat 15” (beat 15).')
    assert f7([9, 0, 0]).endswith('as in the original (on average 3 points away).')
    assert f7([10, 0, 0]) == ('The canon beats it retells sit on average 3 points away from their place in the '
                              'original; the biggest shift is “X 1” at 20% against 10% for “Beat 1” (beat 1).')
    assert f7([-10, 0, 0]).startswith('The canon beats it retells sit on average 3 points away')


def f7_one(pos):
    """F7 of a fanfic that retells only canon beat 2 (at 30%), at fanfic position pos (whichever form it takes)."""
    return next(x for x in lines(rel_project(['minor'] * 3, [[None, ('same', pos), None]]), 'f1')
                if x.startswith(('The one canon beat', 'The canon beats')))


def test_f7_one_beat():
    assert f7_one(32) == ('The one canon beat it retells, “Beat 2” (beat 2), falls at about the same point of the '
                          'story as in the original (2 points away).')
    assert f7_one(30.4) == ('The one canon beat it retells, “Beat 2” (beat 2), falls at about the same point of the '
                            'story as in the original (0 points away).')
    assert f7_one(1) == ('The one canon beat it retells, “Beat 2” (beat 2), comes at 1% against 30% in the original '
                         '(29 points earlier).')
    assert f7_one(45) == ('The one canon beat it retells, “Beat 2” (beat 2), comes at 45% against 30% in the original '
                          '(15 points later).')
    p = rel_project(['minor'] * 3, [[None, ('same', 1), None]])
    assert not any(x.startswith('The canon beats') for x in lines(p, 'f1'))


def test_f7_huge_positions_are_capped():
    from tests.test_report_projects import project_big_positions
    s = next(x for x in lines(project_big_positions(), 'fa') if x.startswith('The canon beats'))
    assert s.startswith('The canon beats it retells sit on average over 999999 points away')
    assert ' at over 999999% against ' in s and 'Infinity' not in s and 'e+' not in s


def _f8(p, fid='fa'):
    return next(x for x in lines(p, fid) if 'stay close' in x or 'stays close' in x or 'moves furthest' in x
                or 'moves away' in x)


def _chars(p, keep, sims=(0.9, 0.9), absent=(), unlisted=()):
    """fa's character entries: the canon characters in `keep` present with `sims`, those in `absent` absent, those
    in `unlisted` without an entry; the others as in the example."""
    f = p['stories']['fa']
    out = []
    for a in f['al']['chars']:
        o = a.get('o')
        if o in unlisted:
            continue
        if o in keep:
            a.update(f=a.get('f') or o, status='faithful', traitSim=sims[0], motiveSim=sims[1])
        elif o in absent:
            a.update(f=None, status='absent', traitSim=0, motiveSim=0)
        out.append(a)
    f['al']['chars'] = out
    return p


CANON_CHARS = [f'c{i}' for i in range(1, 9)]


def test_f8_edge():
    p = example_project()
    for a in p['stories']['fa']['al']['chars']:
        if a.get('f') and a.get('status') != 'absent':
            a['traitSim'], a['motiveSim'] = 0.8, 0.8
    # The Nurse is absent in the example's fa, so the sentence speaks of the characters who appear
    assert _f8(p) == ('The characters who appear stay close to the original; the least close is Romeo: traits 80% '
                      'alike, motives 80%.')
    p['stories']['fa']['al']['chars'][1]['motiveSim'] = 0.7999
    assert _f8(p).startswith('The character who moves furthest from the original is ')


def test_f8_forms():
    """F8 never says the characters stay close while canon characters are missing from the fanfic."""
    every = _chars(example_project(), CANON_CHARS)                  # The Nurse present too: all 8 appear
    assert _f8(every) == ('The characters stay close to the original; the least close is Romeo: traits 90% alike, '
                          'motives 90%.')
    absent = _chars(example_project(), ['c1', 'c2'], absent=CANON_CHARS[2:])
    assert _f8(absent) == ('The characters who appear stay close to the original; the least close is Romeo: traits '
                           '90% alike, motives 90%.')
    unlisted = _chars(example_project(), ['c1', 'c2'], unlisted=CANON_CHARS[2:])
    assert _f8(unlisted).startswith('The characters who appear stay close to the original; the least close is ')
    one = _chars(example_project(), ['c1'], absent=CANON_CHARS[1:])
    assert _f8(one) == ('Romeo, the only canon character who appears, stays close to the original: traits 90% alike, '
                        'motives 90%.')
    one = _chars(example_project(), ['c1'], sims=(0.5, 0.4), absent=CANON_CHARS[1:])
    assert _f8(one) == ('Romeo, the only canon character who appears, moves away from the original: traits 50% '
                        'alike, motives 40%.')
    alone = example_project()
    alone['stories']['o1']['an']['chars'] = alone['stories']['o1']['an']['chars'][:1]
    _chars(alone, ['c1'])
    assert _f8(alone) == 'Romeo stays close to the original: traits 90% alike, motives 90%.'


def _with_new_chars(named, unnamed):
    p = example_project()
    f = p['stories']['fa']
    f['al']['chars'] = [a for a in f['al']['chars'] if a.get('o') is not None]
    for k, name in enumerate(named):
        f['an']['chars'].append({'id': f'nn{k}', 'name': name, 'role': 'minor', 'traits': [], 'motives': [],
                                 'arc': '', 'aliases': []})
        f['al']['chars'].append({'o': None, 'f': f'nn{k}', 'status': 'new', 'traitSim': 0, 'motiveSim': 0,
                                 'kept': [], 'lost': [], 'added': [], 'note': ''})
    for k in range(unnamed):
        f['al']['chars'].append({'o': None, 'f': f'ghost{k}', 'status': 'new', 'traitSim': 0, 'motiveSim': 0,
                                 'kept': [], 'lost': [], 'added': [], 'note': ''})
    return next(x for x in lines(p, 'fa') if x.startswith('It adds') and 'character' in x)


def test_f11_forms():
    assert _with_new_chars(['Ann'], 1) == 'It adds 2 characters: Ann and an unnamed character.'
    assert _with_new_chars(['Ann'], 2) == 'It adds 3 characters: Ann and 2 unnamed characters.'
    assert _with_new_chars([], 1) == 'It adds an unnamed character.'
    assert _with_new_chars([], 2) == 'It adds 2 unnamed characters.'
    assert _with_new_chars(list('ABCDEF'), 2) == 'It adds 8 characters: A, B, C, D, E and 3 more.'


def test_f9_f10_f13():
    p = example_project()
    f = p['stories']['fa']
    f['al']['chars'] = [a for a in f['al']['chars'] if a.get('o') != 'c1']
    f['al']['themes'] = {'shared': [], 'dropped': [], 'added': []}
    ls = lines(p, 'fa')
    assert 'The comparison does not mention Romeo.' in ls
    assert 'Themes kept: none. Dropped: none. Added: none.' in ls


def test_not_compared_lines():
    d = D(project_mixed())
    assert fic_summary(d, 'fb') == {'headline': '', 'verdict': '', 'lines': [
        'Needs comparing again: the original or this fanfic changed since the last comparison.']}
    assert fic_summary(d, 'fd')['lines'] == ['Not compared with the original yet.']
    assert fic_summary(d, 'fe')['lines'] == ['Not analysed yet.']


def test_f14b_unequal(ex):
    assert fic_summary(ex, 'fa')['lines'][-1].startswith('Of the other fanfics it is most like')
    assert fic_summary(ex, 'fb')['lines'][-1] == 'It agrees with each of the other fanfics on about 58% of the canon.'


# ---------------------------------------------------------------- pairs and the 0-event original

def test_pair_selection_for_seven():
    rows = [['same'] * 6 for _ in range(7)]
    for k in range(7):
        for i in range(k % 6):
            rows[k][i] = 'altered' if (i + k) % 2 else None
    d = D(rel_project(['minor'] * 6, rows))
    sel = selected_pairs(d)
    from canon_beat_mapper.report.summary import best_pair, worst_pair
    assert sel[0] is best_pair(d) and sel[1] is worst_pair(d)
    assert len(sel) == len({id(x) for x in sel}) <= 2 + 7
    for fid in d['compared']:
        mine = [pr for pr in d['pairs'] if fid in (pr['a'], pr['b'])]
        assert min(mine, key=lambda pr: pr['an']) in sel
    assert len(pair_summary(d)) == len(sel)


def test_pair_with_no_difference():
    d = D(rel_project(['minor'], [['same'], ['same']]))
    assert pair_summary(d) == ['“Fic 1” and “Fic 2” agree on 100% of the canon and treat 1 of its 1 beat the same way. '
                               'They treat every canon beat the same way.']


def test_pair_two_items():
    d = D(rel_project(['minor', 'minor'], [['same', 'same'], [None, 'altered']]))
    assert pair_summary(d)[0].endswith(' They differ most on “Beat 1” (beat 1), which “Fic 1” keeps the same and '
                                       '“Fic 2” drops; and “Beat 2” (beat 2), which “Fic 1” keeps the same and “Fic 2” '
                                       'alters.')


def test_zero_event_original():
    d = D(project_zero_events())
    out = overall_summary(d)
    assert out[0].startswith('The original, “Romeo and Juliet”, has no beats. All 3 fanfics')
    assert not any(s.startswith(('All 3 fanfics keep', 'No canon beat', 'All 3 fanfics drop', 'The two most',
                                 'Every pair')) or 'by only one fanfic' in s for s in out)
    assert pair_summary(d) == []
    for fid in d['compared']:
        ls = fic_summary(d, fid)['lines']
        assert not any(s.startswith(('It agrees', 'Of the other fanfics', 'Its first change', 'It keeps every'))
                       for s in ls)


def test_sentences_are_plain_text():
    p = example_project()
    p['stories']['fa']['title'] = 'A <b>&amp;</b> | *x*'
    d = D(copy.deepcopy(p))
    assert any('“A <b>&amp;</b> | *x*”' in s for s in overall_summary(d))
