"""llm: the pipeline against the JavaScript outputs in llm/golden.json and llm/sch.json, plus P15, P17 and P18.

The golden run (llm-harness/golden.mjs) answered every request with `fakeReply(prompt)` behind a stream of
queued (1 ahead), start ('mock'), progress and done (usage 10/5, model 'mock-used'); `_fake_provider` replays that
through the real `call_model`, so the logs compare one for one.
"""
from __future__ import annotations

import pytest

from canon_beat_mapper import llm, providers
from canon_beat_mapper.errors import LlmError
from canon_beat_mapper.example import make_sample
from canon_beat_mapper.jscompat import js_json, parse_json, u16len
from canon_beat_mapper.providers import CancelToken, cancelled
from tests.mocks.fake_llm import fake_reply


class Ctx:
    """The JobCtx surface llm.py uses; logs what the golden harness logged."""

    def __init__(self, eng: str, deep: bool = False, num_ctx: int = 4096) -> None:
        self.eng, self.model, self.deep, self.cp = eng, '', deep, None
        self.cancel = CancelToken()
        self.settings = None
        self.log: list = []
        self._num_ctx = num_ctx

    def num_ctx(self) -> int:
        return self._num_ctx

    def step(self, t: str) -> None:
        self.log.append(['step', t])

    def sub(self, t: str) -> None:
        self.log.append(['sub', t])

    def prog(self, i: int, n: int) -> None:
        self.log.append(['prog', i, n])

    def chars(self, c: int, phase: str | None = None) -> None:
        pass

    def started(self, m: str) -> None:
        self.log.append(['started', m])

    def usage(self, u: dict) -> None:
        self.log.append(['usage', u])

    def save(self) -> None:
        cp = self.cp
        self.log.append(['save', cp and cp['kind'], cp and len(cp['parts'] if 'parts' in cp else cp['done'])])

    def check_cancel(self) -> None:
        if self.cancel.is_set():
            raise cancelled()

    def on_cancel(self, fn):
        return self.cancel.on_cancel(fn)


@pytest.fixture
def calls(monkeypatch) -> list:
    """Every request the pipeline makes, answered by fake_reply as the golden harness did."""
    seen: list = []

    def fake_provider(provider, job, settings, sink):
        seen.append({'path': '/api/llm', 'len': u16len(job['prompt']),
                     'schemaKeys': list(job['schema']['properties']) if job['schema'] else None,
                     'deep': job['deep'], 'model': job['model'] or None, 'provider': provider})   # the page sent null
        text = js_json(fake_reply(job['prompt']))
        sink.queued(1)
        sink.start(provider, 'mock')
        sink.progress(u16len(text), 'writing')
        return {'text': text, 'usage': {'input': 10, 'output': 5}, 'stopReason': 'end_turn', 'model': 'mock-used'}

    monkeypatch.setattr(providers, 'run_provider', fake_provider)
    return seen


def _sent(i: int, names: list[str]) -> str:
    return (f'{names[i % len(names)]} meets {names[(i + 1) % len(names)]} at the market and they argue about '
            f'the feud number {i}.')


def _story(n: int, names: list[str]) -> str:
    return ''.join(_sent(i, names) + ('\n' if i % 5 == 4 else ' ') for i in range(n))


def _same(got, want) -> None:
    assert js_json(got) == js_json(want)


# ---------------------------------------------------------------- pure functions

def test_eng_limits(golden):
    g = golden('llm/golden.json')['engLimits']
    _same(llm.eng_limits('ollama', 'plain text', 4096), g['ollama4096'])
    _same(llm.eng_limits('api', 'plain text', 4096), g['api'])


def test_sch(golden):
    _same(llm.SCH, golden('llm/sch.json'))


def test_split_text(golden):
    parts = llm.split_text(_story(40, ['Romeo', 'Juliet', 'Tybalt']), 1000)
    assert [u16len(p) for p in parts] == golden('llm/golden.json')['splitText']


def test_extract_prompts(golden):
    g = golden('llm/golden.json')
    assert llm.extract_prompt('T', 'Some text.', None, False) == g['extractPromptSingle']
    assert llm.extract_prompt('T', 'Some text.', None, True) == g['extractPromptDeep']
    part = {'i': 1, 'n': 3, 'a': 33.333, 'b': 66.5, 'per': 12}
    assert llm.extract_prompt('T', 'Some text.', part, False) == g['extractPromptPart']


def test_parse_loose(golden):
    texts = ['<think>x</think> ```json\n{"a":1}\n``` trailing', 'noise {"b": [1,2]} noise']
    _same([llm.parse_loose(t) for t in texts], golden('llm/golden.json')['parseLoose'])


@pytest.mark.parametrize('text', ['', 'no braces here', '{"a": 1', '{not json}', '<think>{"a":1}</think>'])
def test_parse_loose_rejects(text):
    with pytest.raises(LlmError) as e:
        llm.parse_loose(text)
    assert e.value.code == 'invalid_json'


def test_clean_edges(golden, calls):
    g = golden('llm/golden.json')
    raw = parse_json('{"characters": [{"id": "x", "name": " Ann ", "aliases": ["Annie", ""], "motivations": "str"}, 5,'
                     ' {"name": ""}], "events": [{"title": "A", "pos": null, "chars": ["x", "annie", "nobody"],'
                     ' "drivers": [{"c": "Ann", "why": "w"}, {"c": "zz", "why": "w"}]}, {"summary": "only summary '
                     'here that is long enough to be cut somewhere past forty chars", "pos": "55.55"},'
                     ' {"title": "B"}, {"title": "C", "pos": "x"}], "themes": ["Love", " ", 7]}')
    _same(llm.clean_an(raw, {'a': 10, 'b': 20}), g['cleanAnEdge'])
    raw = parse_json('{"beats": [{"fic": "F1", "canon": "O2", "rel": "SAME", "sim": "0.5"}, {"fic": "f1", "canon": "O1"},'
                     ' {"fic": "F2", "canon": "O0", "rel": "same"}, {"fic": "F3", "canon": "O1", "rel": "weird",'
                     ' "sim": 3}], "omitted": [{"canon": "O2", "note": "used"}, {"canon": "O3", "note": "a"},'
                     ' {"canon": "O3", "note": "b"}], "characters": [{"canon": "OC1", "fic": "FC1", "status": "x",'
                     ' "traitSim": 2}, {"canon": "OC1", "fic": "FC2"}, {"canon": null, "fic": "FC1"}, {"canon": "OC2",'
                     ' "fic": "FC1", "status": "faithful"}], "charMap": [{"canon": "OC2", "fic": "FC2"}],'
                     ' "themes": ["x"]}')
    # the golden run's fic analysis is not stored; it is the extraction the harness made before aligning
    fa = llm.llm_extract({'title': 'Fic', 'text': _story(60, ['Romeo', 'Juliet', 'Rosie'])}, Ctx('ollama'))
    _same(llm.clean_al(raw, g['extractMulti']['an'], fa), g['cleanAlEdge'])


# ---------------------------------------------------------------- the pipeline against the golden run

def test_pipeline_matches_javascript(golden, calls):
    g = golden('llm/golden.json')

    ctx = Ctx('api')
    an = llm.llm_extract({'title': 'Short', 'text': _story(8, ['Romeo', 'Juliet', 'Tybalt'])}, ctx)
    _same({'an': an, 'log': ctx.log}, g['extractSingle'])

    ctx = Ctx('ollama')
    text = _story(110, ['Romeo', 'Juliet', 'Tybalt', 'Mercutio', 'Benvolio'])
    an = llm.llm_extract({'title': 'Long', 'text': text}, ctx)
    _same({'textLen': u16len(text), 'an': an, 'log': ctx.log, 'cpKey': ctx.cp['key']}, g['extractMulti'])
    assert 'gaps' not in ctx.cp
    o = {'title': 'Long', 'an': an}

    ctx = Ctx('ollama')
    f = {'title': 'Fic', 'an': llm.llm_extract({'title': 'Fic', 'text': _story(60, ['Romeo', 'Juliet', 'Rosie'])}, ctx)}

    ctx = Ctx('api')
    assert llm.align_prompt(o, f, None) == g['alignPromptFull']
    _same({'al': llm.llm_align(o, f, ctx), 'log': ctx.log}, g['alignSingle'])

    ctx = Ctx('ollama')
    assert llm.align_prompt(o, f, {'compact': True, 'from': 0, 'to': 5}) == g['alignPromptWin0']
    assert llm.align_prompt(o, f, {'compact': True, 'from': 5, 'to': 9, 'beatsOnly': True}) == g['alignPromptWin1']
    _same({'al': llm.llm_align(o, f, ctx), 'log': ctx.log, 'cpKey': ctx.cp['key']}, g['alignWindowed'])

    _same(calls, g['calls'])


def test_listings_match_javascript(golden):
    g = golden('llm/listing.json')
    p = make_sample()
    ans = {sid: s['an'] for sid, s in p['stories'].items()} | {'edge': g['edgeAn']}
    for r in g['evListLine']:
        an = ans[r['story']]
        assert llm.ev_list_line(an, an['events'][r['i']], r['i'], r['ep'], r['compact']) == r['out'], r
    for r in g['listing']:
        assert llm.listing(ans[r['story']], r['ep'], r['cp'], r['compact'], r['from'], r['to']) == r['out'], r
    for r in g['extractPrompt']:
        assert llm.extract_prompt(r['title'], r['text'], r['part'], r['deep']) == r['out'], r


# ---------------------------------------------------------------- review-fix cases replayed from the golden run

@pytest.fixture
def replay(monkeypatch):
    """Runs fn(ctx) answering each request with the next recorded reply of a golden case; returns its record."""
    queue: list = []
    seen: list = []

    def fake_provider(provider, job, settings, sink):
        rec = queue.pop(0)
        seen.append({'path': '/api/llm', 'len': u16len(job['prompt']),
                     'schemaKeys': list(job['schema']['properties']) if job['schema'] else None,
                     'deep': job['deep'], 'model': job['model'] or None, 'provider': provider, 'reply': rec['reply']})
        sink.queued(1)
        sink.start(provider, 'mock')
        sink.progress(u16len(rec['reply']), 'writing')
        return {'text': rec['reply'], 'usage': {'input': 10, 'output': 5}, 'stopReason': 'end_turn',
                'model': 'mock-used'}

    monkeypatch.setattr(providers, 'run_provider', fake_provider)

    def run(case: dict, fn, ctx: Ctx | None = None) -> tuple[dict, Ctx]:
        queue[:] = list(case['calls'])
        seen.clear()
        ctx = ctx or Ctx(case['eng'], num_ctx=case['numCtx'])
        r: dict = {'eng': case['eng'], 'numCtx': case['numCtx']}
        try:
            r['result'] = fn(ctx)
        except LlmError as e:
            r['error'] = {'code': e.code, 'message': e.message or None}
        r.update(log=ctx.log, cpKey=ctx.cp['key'] if ctx.cp else None, calls=list(seen))
        return r, ctx

    return run


def _same_keys(got: dict, want: dict) -> None:
    """The replayed record equals the golden one on every key both have (the golden's other keys are its inputs);
    both ended the same way, with a result or with an error."""
    assert ('error' in got, 'result' in got) == ('error' in want, 'result' in want), got.get('error')
    for k, v in want.items():
        if k in got:
            assert js_json(got[k]) == js_json(v), k


def test_cjk_matches_javascript(golden, replay):
    c = golden('llm/golden.json')['cjk']
    texts = c['texts']
    for k, t in texts.items():
        assert llm.chars_per_token(t) == c['charsPerToken'][k], k
    for row in c['engLimits']:
        assert llm.eng_limits(row['eng'], texts[row['text']], row['numCtx']) == row['lim'], row
    st = c['splitText']
    assert llm.eng_limits('ollama', texts['story'], st['numCtx'])['part'] == st['part']
    assert [u16len(x) for x in llm.split_text(texts['story'].strip(), st['part'])] == st['lens']
    r, _ = replay(c['extract'], lambda ctx: llm.llm_extract({'title': c['extract']['title'], 'text': texts['story']},
                                                            ctx))
    _same_keys(r, c['extract'])
    oj = {'title': c['extract']['title'], 'an': c['extract']['result']}
    full = llm.align_prompt(oj, c['align']['fic'], None)
    assert u16len(full) == c['align']['fullLen']
    assert llm.chars_per_token(full) == c['align']['fullCharsPerToken']
    assert llm.eng_limits('ollama', full, 8192) == c['align']['lim']
    r, _ = replay(c['align'], lambda ctx: llm.llm_align(oj, c['align']['fic'], ctx))
    _same_keys(r, c['align'])


def test_gaps_match_javascript(golden, replay):
    g = golden('llm/golden.json')
    text = _story(110, ['Romeo', 'Juliet', 'Tybalt', 'Mercutio', 'Benvolio'])

    def extract(ctx: Ctx) -> dict:
        return llm.llm_extract({'title': 'Long', 'text': text}, ctx)

    r, ctx = replay(g['gap'], extract)
    r['gaps'] = ctx.cp.get('gaps')
    r['partEvents'] = [len(a['events']) for a in ctx.cp['parts']]
    _same_keys(r, g['gap'])
    again, ctx = replay({**g['gap'], 'calls': []}, extract, ctx)          # resume: nothing is asked again
    assert again['calls'] == [] and ctx.cp['gaps'] == g['gap']['resume']['gaps']
    assert js_json(again['result']) == js_json(r['result'])
    r, ctx = replay(g['gapAll'], extract)
    r['gaps'] = ctx.cp.get('gaps')
    _same_keys(r, g['gapAll'])


@pytest.mark.parametrize('case', ['alignPartialThenFull', 'alignPartialKept', 'alignSingleNoneThenOne',
                                  'alignSingleEmpty', 'alignWindowEmpty'])
def test_align_reasks_match_javascript(golden, replay, case):
    g = golden('llm/golden.json')
    o, f = g['alignInputs']['o'], g['alignInputs']['f']
    r, _ = replay(g[case], lambda ctx: llm.llm_align(o, f, ctx))
    _same_keys(r, g[case])


def test_checkpoint_skips_finished_parts(calls):
    text = _story(110, ['Romeo', 'Juliet', 'Tybalt', 'Mercutio', 'Benvolio'])
    ctx = Ctx('ollama')
    first = llm.llm_extract({'title': 'Long', 'text': text}, ctx)
    n = len(calls)
    ctx.cp['parts'][1] = None
    ctx.cp['syn'] = None
    again = llm.llm_extract({'title': 'Long', 'text': text}, ctx)
    assert len(calls) == n + 2                 # part 2 and the consolidation only
    _same(again, first)


def test_deep_changes_the_checkpoint_key(calls):
    text = _story(110, ['Romeo', 'Juliet', 'Tybalt', 'Mercutio', 'Benvolio'])
    ctx = Ctx('ollama', deep=True)
    llm.llm_extract({'title': 'Long', 'text': text}, ctx)
    assert ctx.cp['key'].endswith('|4000|d')
    assert all(c['deep'] for c in calls)


# ---------------------------------------------------------------- P15: CJK-aware sizes

def test_chars_per_token():
    assert llm.chars_per_token('') == 3.2
    assert llm.chars_per_token('plain text only') == 3.2
    assert llm.chars_per_token('漢字' * 10) == pytest.approx(1.1)
    mixed = 'ab' * 10 + '字' * 10           # 20 others, 10 CJK
    assert llm.chars_per_token(mixed) == pytest.approx(30 / (10 / 1.1 + 20 / 3.2))


def test_eng_limits_cjk():
    # room = 16384 - 6553 tokens; CJK text counts 1.1 characters per token instead of 3.2
    assert llm.eng_limits('ollama', '字' * 100, 16384) == {'max': 9164, 'part': 9164, 'align': 10264}
    assert llm.eng_limits('ollama', 'abc', 16384) == {'max': 26659, 'part': 26659, 'align': 29859}
    assert llm.eng_limits('ollama', 'abc', 0) == llm.eng_limits('ollama', 'abc', 16384)   # 0: the default context
    assert llm.eng_limits('ollama', '字' * 100, 2048) == {'max': 4000, 'part': 4000, 'align': 6000}
    assert llm.eng_limits('api', '字' * 100, 16384) == {'max': 140000, 'part': 110000, 'align': 600000}


def test_cjk_story_is_split_smaller(monkeypatch):
    # 9009 characters would fit one request at 3.2 characters per token (10931 with a 8192 context), not at about 1.1
    text = ('城の中で二人は出会い、古い争いについて語り合った。' * 40 + '\n') * 9
    seen = _replies(monkeypatch, lambda p, n: {'events': [{'title': 'Meeting', 'pos': 50}]})
    ctx = Ctx('ollama', num_ctx=8192)
    llm.llm_extract({'title': '物語', 'text': text}, ctx)
    assert llm.eng_limits('ollama', 'abc', 8192)['max'] > u16len(text)
    part = llm.eng_limits('ollama', text, 8192)['part']
    assert ctx.cp['key'].endswith(f'|{part}|')
    assert len(seen) == len(llm.split_text(text, part)) + 1 > 2


# ---------------------------------------------------------------- P18: an empty part is a gap, not a failure

def _replies(monkeypatch, answer) -> list:
    seen: list = []

    def fake_provider(provider, job, settings, sink):
        seen.append(job['prompt'])
        reply = answer(job['prompt'], len(seen))
        return {'text': reply if isinstance(reply, str) else js_json(reply), 'usage': {'input': 1, 'output': 1},
                'model': ''}

    monkeypatch.setattr(providers, 'run_provider', fake_provider)
    return seen


def test_empty_part_is_recorded_as_gap(monkeypatch):
    text = _story(110, ['Romeo', 'Juliet', 'Tybalt', 'Mercutio', 'Benvolio'])

    def answer(prompt, n):
        if 'PART 2 of 3' in prompt:
            return {'summary': '', 'events': []}
        return fake_reply(prompt)

    seen = _replies(monkeypatch, answer)
    ctx = Ctx('ollama')
    an = llm.llm_extract({'title': 'Long', 'text': text}, ctx)
    assert ctx.cp['gaps'] == [2]
    assert ctx.cp['parts'][1]['events'] == []
    assert sum('PART 2 of 3' in p for p in seen) == 2
    assert ['sub', 'No beats came back for this part; asking again…'] in ctx.log
    assert [x for x in ctx.log if x[0] == 'save'] == [['save', 'extract', i] for i in (1, 2, 3, 3)]
    assert an['events']


def test_short_empty_part_is_not_asked_again(monkeypatch):
    # the last part is under 1500 characters: an empty reply there is a quiet stretch, not a gap
    text = _story(110, ['Romeo', 'Juliet', 'Tybalt', 'Mercutio', 'Benvolio'])
    assert u16len(llm.split_text(text, 4000)[2]) < 1500
    seen = _replies(monkeypatch, lambda p, n: {'events': []} if 'PART 3 of 3' in p else fake_reply(p))
    ctx = Ctx('ollama')
    llm.llm_extract({'title': 'Long', 'text': text}, ctx)
    assert sum('PART 3 of 3' in p for p in seen) == 1
    assert 'gaps' not in ctx.cp


def test_all_parts_empty_still_fails(monkeypatch):
    text = _story(110, ['Romeo', 'Juliet', 'Tybalt', 'Mercutio', 'Benvolio'])
    _replies(monkeypatch, lambda p, n: {'events': []})
    ctx = Ctx('ollama')
    with pytest.raises(LlmError) as e:
        llm.llm_extract({'title': 'Long', 'text': text}, ctx)
    assert e.value.code == 'empty'
    assert ctx.cp['gaps'] == [1, 2]            # part 3 is short


# ---------------------------------------------------------------- P17: the better of two replies is kept

def _pair(monkeypatch) -> tuple[dict, dict]:
    _replies(monkeypatch, lambda p, n: fake_reply(p))
    o = {'title': 'Orig', 'an': llm.llm_extract({'title': 'Orig', 'text': _story(8, ['Romeo', 'Juliet'])}, Ctx('api'))}
    f = {'title': 'Fic', 'an': llm.llm_extract({'title': 'Fic', 'text': _story(8, ['Romeo', 'Rosie'])}, Ctx('api'))}
    assert len(f['an']['events']) >= 4
    return o, f


def test_align_reasks_and_keeps_the_better_reply(monkeypatch):
    o, f = _pair(monkeypatch)
    replies = [{'beats': [{'fic': 'F1', 'canon': 'O1', 'rel': 'same', 'sim': 0.9, 'note': 'first'}]},
               {'beats': []}]
    seen = _replies(monkeypatch, lambda p, n: replies[n - 1])
    ctx = Ctx('api')
    al = llm.llm_align(o, f, ctx)
    assert len(seen) == 2
    assert ['sub', 'Beat matches came back for only some events; asking again…'] in ctx.log
    first = f['an']['events'][0]['id']
    assert al['beats'][first]['note'] == 'first'
    assert all(b['rel'] == 'new' for k, b in al['beats'].items() if k != first)


def test_align_second_reply_wins_when_better(monkeypatch):
    o, f = _pair(monkeypatch)
    n_f = len(f['an']['events'])
    whole = [{'fic': f'F{i}', 'canon': 'O1', 'rel': 'altered', 'sim': 0.5, 'note': 'second'} for i in range(1, n_f + 1)]
    replies = [{'beats': [{'fic': 'F99', 'canon': 'O1'}, 'junk']}, {'beats': whole}]
    seen = _replies(monkeypatch, lambda p, n: replies[n - 1])
    ctx = Ctx('api')
    al = llm.llm_align(o, f, ctx)
    assert len(seen) == 2
    assert ['sub', 'No usable beat matches came back; asking again…'] in ctx.log
    assert {b['note'] for b in al['beats'].values()} == {'second'}


def test_align_without_matches_twice_fails(monkeypatch):
    o, f = _pair(monkeypatch)
    _replies(monkeypatch, lambda p, n: {'beats': [{'fic': 'O1'}]})
    with pytest.raises(LlmError) as e:
        llm.llm_align(o, f, Ctx('api'))
    assert (e.value.code, e.value.message) == ('empty_completion', 'No beat matches came back.')


def test_align_half_covered_is_not_asked_again(monkeypatch):
    o, f = _pair(monkeypatch)
    n_f = len(f['an']['events'])
    half = [{'fic': f'f{i} ', 'canon': None, 'rel': 'new'} for i in range(1, (n_f + 1) // 2 + 1)]
    seen = _replies(monkeypatch, lambda p, n: {'beats': half})
    al = llm.llm_align(o, f, Ctx('api'))
    assert len(seen) == 1
    assert al['engine'] == 'api'


# ---------------------------------------------------------------- reading replies

def test_invalid_reply_is_asked_once_more(monkeypatch):
    seen = _replies(monkeypatch, lambda p, n: 'not data' if n == 1 else '{"x": 1}')
    ctx = Ctx('api')
    assert llm.llm_json('p', ctx, None) == {'x': 1}
    assert len(seen) == 2
    assert ctx.log == [['usage', {'input': 1, 'output': 1}], ['sub', 'The reply was not valid data; asking again…'],
                       ['usage', {'input': 1, 'output': 1}]]


def test_invalid_reply_twice_fails(monkeypatch):
    _replies(monkeypatch, lambda p, n: 'not data')
    with pytest.raises(LlmError) as e:
        llm.llm_json('p', Ctx('api'), None)
    assert e.value.code == 'invalid_json'


def test_cancelled_before_a_request(monkeypatch):
    seen = _replies(monkeypatch, lambda p, n: '{}')
    ctx = Ctx('api')
    ctx.cancel.cancel()
    with pytest.raises(LlmError) as e:
        llm.llm_json('p', ctx, None)
    assert e.value.code == 'cancelled' and seen == []


def test_call_model_reports_context_full(monkeypatch):
    monkeypatch.setattr(providers, 'run_provider', lambda p, job, s, sink: {
        'text': '{}', 'usage': {'input': 1, 'output': 2}, 'model': 'm', 'warning': 'The prompt was cut.'})
    ctx = Ctx('ollama')
    with pytest.raises(LlmError) as e:
        providers.call_model('p', ctx, None)
    assert (e.value.code, e.value.message) == ('context_full', 'The prompt was cut.')
    assert ctx.log == [['usage', {'input': 1, 'output': 2}], ['started', 'm']]


def test_call_model_rejects_an_empty_prompt():
    with pytest.raises(LlmError) as e:
        providers.call_model('  ', Ctx('api'), None)
    assert (e.value.code, e.value.status) == ('bad_request', 400)


# ---------------------------------------------------------------- the fake model of the mocks (server test 3)

FAKE_STORY = ('Romeo meets Juliet at a feast. Juliet falls for Romeo at once. Tybalt sees Romeo and swears revenge. '
              'Romeo and Juliet marry in secret. Tybalt kills Mercutio in a fight. Romeo kills Tybalt and is banished. '
              'Juliet takes a potion to fake her death. Romeo finds Juliet and drinks poison. Juliet wakes and stabs '
              'herself.')


def test_fake_reply():
    part = fake_reply('This is PART 2 of 3 of one long story. It covers roughly 33% to 66% of the whole text.\n'
                      f'STORY TEXT:\n<<<\n{FAKE_STORY}\n>>>')
    assert len(part['events']) == 9
    assert all(33 <= e['pos'] <= 66 for e in part['events'])
    assert [e['weight'] for e in part['events'][:4]] == ['minor', 'minor', 'detail', 'major']
    assert {'Romeo', 'Juliet'} <= {c['name'] for c in part['characters']}
    cons = fake_reply('Consolidate them into one view of the whole story.\nEVENTS:\ne1 | 5% | a\ne2 | 9% | b\n'
                      'e3 | 20% | c\ne4 | 30% | d')
    assert cons['major'] == ['e3']
    listing = ('CANON: "x"\nOC1 Romeo, protagonist\nOC2 Juliet, love interest\nO1 | 5% | major | setup | a\n'
               'O2 | 50% | minor | climax | b\n\nFANFIC: "y"\nFC1 Rome, protagonist\nF1 | 5% | major | setup | a\n'
               'F2 | 40% | minor | climax | b\nF3 | 90% | minor | resolution | c\n')
    al = fake_reply(listing)
    assert al['charMap'] == [{'canon': 'OC1', 'fic': 'FC1'}]
    assert [[b['fic'], b['canon'], b['rel']] for b in al['beats']] == [['F1', 'O1', 'same'], ['F2', 'O2', 'altered'],
                                                                      ['F3', None, 'new']]
    assert al['omitted'] == []
    assert list(fake_reply(listing + 'Reply with ONLY the beats array.')) == ['beats']
    assert fake_reply('hello') == {'ok': True}
