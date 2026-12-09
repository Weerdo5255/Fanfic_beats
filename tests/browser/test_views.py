"""Browser tests of the page's views (design 11.5, WP8): the browser version's tab and detail-strip renderings
(golden-tabs.json) drawn by the live page from the same data, and the P19 fix of 8.9.

Needs Python Playwright and an installed Chromium; skipped otherwise."""
from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from tests.api.conftest import Server

pytestmark = pytest.mark.browser

GOLDEN = Path(__file__).resolve().parents[1] / 'golden' / 'tabs' / 'golden-tabs.json'
DROPPED = {'example-claude-ready-legacy': 'the claude.ai engine is gone (D14)'}
WLBL = ('major', 'minor', 'detail')

# Wording changes of design 10.1 that the golden (recorded from the browser version) predates.
W1 = ('(Claude, the Claude API or a local Ollama model)', '(the Claude API or a local Ollama model)')
W2 = ('Only quick offline analysis is available here. To read stories with a model, run the local server for the '
      'Claude API or Ollama, or open this page on claude.ai.',
      'Only quick offline analysis is available right now. To read stories with a model, add a Claude API key or start '
      'Ollama.')

# Puts a golden scenario into the page as the program would send it (design 7, 8.2) and returns what the view code
# draws from it, as golden.mjs recorded it from the browser version.
RUN_SCENARIO = """({ sc, cfg }) => {
  const p = JSON.parse(JSON.stringify(sc.project));
  for (const s of Object.values(p.stories)) {
    const t = String(s.text || '');
    Object.assign(s, { words: wordCount(t), chars: t.length, hasText: t.trim() !== '', anFp: '', alFp: '' });
    delete s.text;
  }
  Object.assign(p, { rev: 1, scores: sc.scores, verdicts: sc.verdicts });
  P = p; SC = p.scores; VD = p.verdicts;
  const jobs = sc.jobs.map(j => ({ ...j, resumable: !!(j.cp || j.phase), blockedBy: null })).sort(jobCmp);
  JQ = { paused: false, conc: 1, jobs, now: 0, seq: 0 };
  SRV.cfg = cfg;
  const norm = h => { const t = document.createElement('template'); t.innerHTML = h; return t.innerHTML; };
  const tabState = () => ({ labelledby: $('#tabBody').getAttribute('aria-labelledby'), selected: $$('#tabs .tab').map(t => t.getAttribute('aria-selected')) });
  const fs = fics(), first = (fs[0] || {}).id || null;
  const out = { characters: {}, detail: [], pickDefault: {} };
  ui.fic = first;
  out.tabs = { scores: tabScores(), matrix: tabMatrix(), analysis: tabAnalysis(), sources: tabSources() };
  for (const fid of [null, ...fs.map(f => f.id)]) { ui.fic = fid; out.characters[String(fid)] = tabChars(); }
  ui.fic = first;
  ui.tab = 'matrix'; renderTab(); out.renderTab = { body: $('#tabBody').innerHTML === norm(out.tabs.matrix), ...tabState() };
  ui.tab = 'bogus'; renderTab(); out.renderTabUnknown = { sameAsScores: $('#tabBody').innerHTML === norm(out.tabs.scores), ...tabState() };
  for (const z of [0.5, 1, 1.5, 2, 4]) { ui.zoom = z; out.pickDefault[z] = pickDefault(); }
  ui.zoom = 1;
  for (const d of sc.detail) {
    ui.sel = d.sel ? { ...d.sel } : null; $('#detail').innerHTML = ''; $('#detail').hidden = false;
    renderDetail();
    out.detail.push({ selAfter: ui.sel, hidden: $('#detail').hidden, html: $('#detail').innerHTML, want: norm(d.html) });
  }
  out.engineLabel = Object.fromEntries(Object.values(P.stories).map(s => [s.id, engineLabel(s)]));
  out.storyJobText = Object.fromEntries(Object.keys(P.stories).map(id => [id, storyJobText(id)]));
  return out;
}"""


@cache
def scenarios() -> dict[str, dict]:
    return {sc['name']: sc for sc in json.loads(GOLDEN.read_text('utf-8'))['scenarios']}


def esc(s: str) -> str:
    """The page's esc()."""
    return ''.join({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}.get(c, c) for c in s)


def trunc(s: str, n: int) -> str:
    """The page's trunc() for the BMP-only titles of the scenarios."""
    return s if len(s) <= n else s[:n - 1].rstrip() + '…'


def ported(sc: dict, html: str) -> str:
    """A golden rendering as the port draws it: the 10.1 wordings W1 and W2, and the escaping fixes B1 (a fic title in
    the character cards), B2 (a model name in the engine label) and B3 (an unknown beat weight)."""
    html = html.replace(*W1).replace(*W2)
    for s in sc['project']['stories'].values():
        if s['role'] == 'fanfic':
            t = trunc(s['title'], 30)
            html = html.replace(f'<div class="role">In “{t}”</div>', f'<div class="role">In “{esc(t)}”</div>')
        if s.get('model') and s.get('engine') in ('api', 'ollama'):
            html = html.replace(f' ({s["model"]})', f' ({esc(s["model"])})')
        for e in (s.get('an') or {}).get('events', []):
            if e['weight'] not in WLBL:
                html = html.replace(e['weight'], esc(e['weight']))
    return html


def page_cfg(sc: dict) -> dict | None:
    """The config payload (5.6) that gives the page the engine state the scenario recorded; None while unknown."""
    opts, eng = sc['opts'], sc['engine']
    if opts.get('aiState') == 'checking':
        return None
    ls = opts.get('ls', {})
    return {**opts.get('srv', {}).get('cfg', {}),
            'engines': {e: eng['states'][e] for e in ('api', 'ollama', 'quick')},
            'defaults': {'eng': eng['defEng'], 'model': eng['defModel']},
            'prefs': {'engine': ls.get('cbm:engine', ''),
                      'models': {e: ls.get('cbm:model:' + e, '') for e in ('api', 'ollama')}}}


@pytest.fixture
def golden_page(server: Server, pages: Any) -> Any:
    """The example in a page that never hears from the program after it has loaded, so what a test puts into it
    stays."""
    ctx = pages.context()
    ctx.route('**/api/events*', lambda route: route.abort())
    return pages.open(f'http://127.0.0.1:{server.port}/', ctx=ctx, ready='() => !!$("#map g.st")')


@pytest.mark.parametrize('name', [pytest.param(n, marks=pytest.mark.skip(reason=DROPPED[n])) if n in DROPPED else n
                                  for n in scenarios()])
def test_golden_tabs(golden_page: Any, name: str) -> None:
    sc = scenarios()[name]
    data = {k: sc[k] for k in ('project', 'jobs', 'scores', 'verdicts')}
    data['detail'] = [{'sel': d['sel'], 'html': ported(sc, d['html'])} for d in sc['detail']]
    got = golden_page.evaluate(RUN_SCENARIO, {'sc': data, 'cfg': page_cfg(sc)})
    for tab, html in sc['tabs'].items():
        assert got['tabs'][tab] == ported(sc, html), tab
    for fid, html in sc['characters'].items():
        assert got['characters'][fid] == ported(sc, html), f'characters, ui.fic {fid}'
    for want, d in zip(sc['detail'], got['detail'], strict=True):
        assert (d['selAfter'], d['hidden'], d['html']) == (want['selAfter'], want['hidden'], d['want']), want['sel']
    assert got['pickDefault'] == sc['pickDefault']
    assert got['renderTab'] == sc['renderTab']
    assert got['renderTabUnknown'] == sc['renderTabUnknown']
    assert got['engineLabel'] == {k: ported(sc, v) for k, v in sc['engineLabel'].items()}
    assert got['storyJobText'] == sc['storyJobText']


def test_p19_hidden_lane_selection(server: Server, pages: Any) -> None:
    """A selected fic beat whose lane is hidden neither dims the map nor makes a save raise the zoom (design 8.9)."""
    page = pages.open(f'http://127.0.0.1:{server.port}/')
    beat = "P.stories.fa.an.events.find(e => e.id === 'e14')"
    assert page.evaluate(f'[{beat}.title, {beat}.weight, ui.zoom]') == ['Flight from Verona', 'major', 1]
    stations = "$$('#map g.st:not(.tick)').map(g => g.getAttribute('opacity'))"
    page.click('[data-k="f|fa|e14"]')
    assert set(page.evaluate(stations)) != {'1'}          # selected in a shown lane: the rest is dimmed
    page.click('[data-lane-toggle="fa"]')
    page.wait_for_function("() => !P.sample && P.hidden.includes('fa')")
    assert set(page.evaluate(stations)) == {'1'}
    assert page.text_content('#detail h3') == 'Flight from Verona'
    page.click('#detail [data-act="editbeat"]')
    page.select_option('#dbWeight', 'detail')
    page.click('#dbOk')
    page.wait_for_function(f"() => !$('#dlgBeat').open && {beat}.weight === 'detail'")
    assert page.evaluate('[ui.zoom, ui.sel]') == [1, {'t': 'f', 'fid': 'fa', 'id': 'e14'}]
    assert set(page.evaluate(stations)) == {'1'}
