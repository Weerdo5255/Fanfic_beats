"""scoring: scoreFic, canonNum and verdictFor against the JavaScript outputs (quickscore and core goldens)."""
from canon_beat_mapper import scoring
from canon_beat_mapper.example import make_sample
from canon_beat_mapper.jscompat import js_json
from canon_beat_mapper.model import fics, orig


def _case_project(c: dict) -> dict:
    """A project holding one score case's original and fanfic, for canon_num."""
    return {'originalId': 'o', 'ficIds': ['f'], 'stories': {'o': dict(c['o'] or {}, id='o'), 'f': dict(c['f'], id='f')}}


def test_score_cases_match_javascript(golden):
    g = golden('quickscore/golden_seed1.json')
    bad = []
    for i, (c, want) in enumerate(zip(g['scoreCases'], g['scores'], strict=True)):
        s = scoring.score_fic(c['o'], c['f'])
        verdict = scoring.verdict_for(c['f'], s)
        if s is None:
            got = {'none': True, 'verdict': verdict}
        else:
            div_num = scoring.canon_num(_case_project(c), s['div']['id']) if s['div'] else None
            got = {**scoring.score_view(s), 'divNum': div_num, 'verdict': verdict}
        if js_json(got) != js_json(want):
            bad.append(f'case {i}: py={js_json(got)[:200]} js={js_json(want)[:200]}')
    assert bad == []


def test_example_scores_match_javascript(golden):
    want = golden('core/core_example_scores.json')
    p = make_sample()
    got = {f['id']: scoring.score_view(scoring.score_fic(orig(p), f)) for f in fics(p)}
    assert js_json(got, 1) == js_json(want, 1)
    assert js_json({k: scoring.score_view(s) for k, s in scoring.compute_all(p).items()}) == js_json(want)


def test_internal_scores_keep_the_event():
    p = make_sample()
    s = scoring.compute_all(p)['fa']
    div = s['div']
    assert div is next(e for e in orig(p)['an']['events'] if e['id'] == div['id'])
    view = scoring.score_view(s)
    assert view['div'] == div['id'] and s['div'] is div          # the view is a copy
    assert scoring.score_view(None) is None


def test_canon_num():
    p = make_sample()
    events = orig(p)['an']['events']
    assert scoring.canon_num(p, events[0]['id']) == 1
    assert scoring.canon_num(p, events[-1]['id']) == len(events)
    assert scoring.canon_num(p, 'missing') == 0
    assert scoring.canon_num({'originalId': None, 'ficIds': [], 'stories': {}}, 'e1') == 0


def test_verdicts():
    p = make_sample()
    sc = scoring.compute_all(p)
    v = scoring.verdicts(p, sc)
    assert list(v) == ['fa', 'fb', 'fc']
    assert v['fa'] == p['stories']['fa']['al']['verdict']           # a stored verdict wins
    assert scoring.verdict_for(p['stories']['fa'], None) == v['fa']
    f = dict(p['stories']['fa'], al=dict(p['stories']['fa']['al'], verdict=''))
    assert scoring.verdict_for(f, sc['fa']).startswith('Reads as a close retelling: it keeps 11 canon beats intact')
    assert scoring.verdict_for(f, None) == ''


def test_unanalysed_fanfic_has_no_score():
    p = make_sample()
    f = dict(p['stories']['fa'], an=None, al=None)
    assert scoring.score_fic(orig(p), f) is None
    assert scoring.score_fic(None, p['stories']['fa']) is None
