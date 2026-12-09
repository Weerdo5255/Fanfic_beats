"""Smoke tests of the page against the program (design 11.5, WP7): boot, edits, undo, two tabs, delete, the start
message, the review fixes P20-P22 (8.9), the dialog pid checks (8.3), answers that arrive out of order (8.3-8.4),
exports, the event stream dropping, and the one-time migration from the browser version (8.7)."""
from __future__ import annotations

import json
import socket
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.api.conftest import STORY, Server, new_client, wait_for

pytestmark = pytest.mark.browser

WEB = Path(__file__).resolve().parents[2] / 'canon_beat_mapper' / 'web'
FIC = ('Juliet meets Romeo at a feast. Romeo falls for Juliet at once. Tybalt swears revenge on Romeo. Romeo and '
       'Juliet marry in secret. Tybalt kills Mercutio. Romeo is banished. Juliet fakes her death with a potion. '
       'Romeo drinks poison. Juliet wakes and lives on.')
GONE_TOAST = 'That project or text was closed or removed while the dialog was open, so nothing was saved.'


def url(server: Server) -> str:
    return f'http://127.0.0.1:{server.port}/'


def stored_project(server: Server, name: str, fics: int = 1) -> tuple[str, list[str]]:
    """A project made through the API: the original and `fics` fanfics, all analysed with the quick engine.
    Returns (pid, fanfic ids)."""
    client = new_client()
    made = server.ok('POST', '/api/projects', {'client': client, 'name': name, 'title': 'Romeo and Juliet',
                                               'author': 'Shakespeare', 'text': STORY, 'analyse': {'eng': 'quick'}})
    pid = made['pid']
    sids = [server.ok('POST', f'/api/projects/{pid}/ops/add_fanfic',
                      {'client': client, 'title': f'Fic {i + 1}', 'author': 'A', 'text': FIC,
                       'analyse': {'eng': 'quick'}})['result']['sid'] for i in range(fics)]

    def analysed() -> bool:
        p = server.ok('GET', f'/api/projects/{pid}?client={client}')['project']
        return all(p['stories'][s].get('an') for s in [p['originalId'], *sids]) and \
            all(p['stories'][s].get('al') for s in sids)
    wait_for(analysed, 20, 'the quick analyses')
    return pid, sids


def show(page: Any, pid: str) -> None:
    """Opens a project in the page as the project list does."""
    page.evaluate('pid => openProject(pid)', pid)
    page.wait_for_function('pid => P.id === pid && statusState !== "loading"', arg=pid)


def example(server: Server, pages: Any, **kw: Any) -> Any:
    """A page showing the example (at start the page opens the newest stored project, if there is one)."""
    page = pages.open(url(server), **kw)
    page.wait_for_function('() => !firstProjects')
    show(page, 'example')
    return page


def toasts(page: Any) -> list[str]:
    return page.evaluate('() => window.__toasts')


def wait_toast(page: Any, text: str) -> None:
    page.wait_for_function('t => window.__toasts.includes(t)', arg=text)


# ---------------------------------------------------------------- boot, edits, two tabs

def test_example_renders(server: Server, pages: Any) -> None:
    page = example(server, pages)
    assert page.evaluate('() => [P.id, P.sample, P.rev, exAlias, undoAvail]') == ['example', True, 0, None, False]
    assert page.inner_text('#status') == 'Example project. Your edits become a new project saved on this computer.'
    assert page.locator('#map g.st').count() > 20
    assert page.is_disabled('#bUndo')
    assert page.is_hidden('#startMsg') and page.is_hidden('#migBanner')


def test_add_edit_undo_second_tab_delete(server: Server, pages: Any) -> None:
    ctx = pages.context()
    page = pages.open(url(server), ctx=ctx)
    # add a fanfic to the example with the quick engine: the example becomes a project of this tab
    page.click('#bAddFic')
    page.wait_for_selector('#dlgStory[open]')
    page.fill('#dsStoryTitle', 'Lark Song')
    page.fill('#dsText', FIC)
    page.select_option('#dsEngSel', 'quick')
    page.click('#dsGo')
    page.wait_for_function('() => !P.sample')
    pid, sid = page.evaluate('() => [P.id, P.ficIds[P.ficIds.length - 1]]')
    assert page.evaluate('() => [exAlias, lsGet("cbm:last"), undoAvail]') == [pid, pid, True]
    assert page.inner_text('#status') == 'Saved on this computer'
    page.wait_for_function('sid => !!P.stories[sid].al', arg=sid, timeout=20000)
    assert page.locator(f'#map [data-k^="f|{sid}|"]').count() > 0      # its lane
    # edit one of its beats
    k = page.get_attribute(f'#map [data-k^="f|{sid}|"]', 'data-k')
    eid = k.split('|')[2]
    page.click(f'#map [data-k="{k}"]')
    page.click('#detail [data-act="editbeat"]')
    page.wait_for_selector('#dlgBeat[open]')
    before = page.evaluate('([s, e]) => P.stories[s].an.events.find(x => x.id === e).title', [sid, eid])
    page.fill('#dbLabel', 'Renamed in the dialog')
    page.press('#dbLabel', 'Enter')            # Enter in a beat field saves (D25)
    title = '([s, e]) => P.stories[s].an.events.find(x => x.id === e).title'
    page.wait_for_function(f'a => ({title})(a) === "Renamed in the dialog"', arg=[sid, eid])
    assert not page.evaluate('() => $("#dlgBeat").open')
    # undo it
    page.click('#bUndo')
    page.wait_for_function(f'a => ({title})(a) === {json.dumps(before)}', arg=[sid, eid])
    wait_toast(page, 'Undone.')
    # a second tab opens the project used last and sees a rename arrive
    page2 = pages.open(url(server), ctx=ctx)
    page2.wait_for_function('pid => P.id === pid', arg=pid)
    page.fill('#pname', 'Renamed project')
    page.press('#pname', 'Enter')
    page2.wait_for_function('() => P.name === "Renamed project" && $("#pname").value === "Renamed project"')
    assert any(p['name'] == 'Renamed project' for p in page2.evaluate('() => projList'))
    # delete it in the first tab: the second one leaves it
    page.evaluate('() => { deleteProject(); }')        # it waits for the confirmation
    page.wait_for_selector('#dlgConfirm[open]')
    assert 'will be removed from this computer' in page.inner_text('#dcMsg')
    page.click('#dcYes')
    page.wait_for_function('pid => P.id !== pid', arg=pid)
    wait_toast(page, 'Project deleted.')
    page2.wait_for_function('pid => P.id !== pid', arg=pid)
    wait_toast(page2, 'This project was deleted in another tab.')
    assert server.get(f'/api/projects/{pid}?client={new_client()}').status == 410


def test_undo_nothing_and_ctrl_z(server: Server, pages: Any) -> None:
    pid, _ = stored_project(server, 'Undo test')
    page = pages.open(url(server))
    show(page, pid)
    assert page.is_disabled('#bUndo')
    page.fill('#pname', 'Undo test renamed')
    page.press('#pname', 'Enter')
    page.wait_for_function('() => P.name === "Undo test renamed" && undoAvail')
    page.click('#map')                          # focus out of the name field
    page.keyboard.press('Control+z')
    page.wait_for_function('() => P.name === "Undo test"')
    wait_toast(page, 'Undone.')
    assert page.is_disabled('#bUndo')


def test_undo_removes_a_copied_fanfic_after_its_comparison(server: Server, pages: Any) -> None:
    stored_project(server, 'Copy source')                      # its fanfic is analysed with the quick engine
    pid, _ = stored_project(server, 'Copy target', fics=0)
    page = pages.open(url(server))
    show(page, pid)
    page.click('#bAddFic')
    page.wait_for_selector('#dlgStory[open]')
    page.click('#dsTabs [data-dt="other"]')
    page.locator('#dsOtherList label', has_text='Copy source').locator('[data-copy]').click()
    wait_toast(page, 'Added “Fic 1”.')
    sid = page.evaluate('() => P.ficIds[0]')
    page.wait_for_function('sid => !!P.stories[sid].al', arg=sid, timeout=20000)     # its quick comparison landed
    wait_toast(page, 'Compared “Fic 1”.')
    page.click('#bUndo')
    page.wait_for_function('sid => !P.stories[sid] && !P.ficIds.length', arg=sid)
    wait_toast(page, 'Undone.')
    assert page.locator(f'#map [data-k^="f|{sid}|"]').count() == 0
    assert page.is_disabled('#bUndo')


def test_undo_removes_an_added_fanfic_after_its_reanalysed_text_edit_was_undone(server: Server, pages: Any) -> None:
    pid, _ = stored_project(server, 'Edit and undo', fics=0)
    page = pages.open(url(server))
    show(page, pid)
    page.fill('#pname', 'Mine')
    page.press('#pname', 'Enter')
    page.wait_for_function('() => P.name === "Mine" && undoAvail')
    page.click('#bAddFic')
    page.wait_for_selector('#dlgStory[open]')
    page.fill('#dsStoryTitle', 'Lark Song')
    page.fill('#dsText', FIC)
    page.select_option('#dsEngSel', 'quick')
    page.click('#dsGo')
    page.wait_for_function('() => P.ficIds.length === 1')
    sid = page.evaluate('() => P.ficIds[0]')
    page.wait_for_function('sid => !!P.stories[sid].al', arg=sid, timeout=20000)
    # its text edited and analysed again (as the story dialog sends it)
    page.evaluate('s => op("edit_story", {sid: s, text: "Juliet runs away to Mantua. Romeo stays in Verona.", '
                  'analyse: {eng: "quick"}})', sid)
    page.wait_for_function('sid => { const s = P.stories[sid]; return s.textEdited && s.analyzedAt > s.textEdited '
                           '&& !!s.al; }', arg=sid, timeout=20000)
    undone = 'n => window.__toasts.filter(t => t === "Undone.").length === n && undoAvail === (n < 3)'
    page.click('#bUndo')                        # the edit: its old text, marked as edited after the analysis
    page.wait_for_function(undone, arg=1)
    assert page.evaluate('sid => P.stories[sid].textEdited > P.stories[sid].analyzedAt', sid)
    page.click('#bUndo')                        # the add
    page.wait_for_function(undone, arg=2)
    assert page.evaluate('sid => [!!P.stories[sid], P.ficIds.length, P.name]', sid) == [False, 0, 'Mine']
    assert page.locator(f'#map [data-k^="f|{sid}|"]').count() == 0
    page.click('#bUndo')                        # the rename
    page.wait_for_function(undone, arg=3)
    assert page.evaluate('() => P.name') == 'Edit and undo'
    assert not any(t.startswith(('Nothing was undone', 'Undone in part')) for t in toasts(page))
    assert page.is_disabled('#bUndo')


def test_offline_answer_and_stream_reconnect(server: Server, pages: Any) -> None:
    pid, _ = stored_project(server, 'Offline test')
    page = pages.open(url(server))
    show(page, pid)
    page.route('**/ops/rename', lambda route: route.abort())
    page.fill('#pname', 'Never saved')
    page.press('#pname', 'Enter')
    wait_toast(page, 'Canon Beat Mapper is not answering, so that change was not saved.')
    assert page.inner_text('#status') == 'Not connected'
    assert page.evaluate('() => [P.name, $("#pname").value]') == ['Offline test', 'Offline test']
    page.unroute('**/ops/rename')
    # the stream drops: offline until it says hello again, then the open project is fetched again
    page.evaluate('() => evCtl.abort()')
    page.wait_for_function('() => !SRV.on && $("#status").textContent === "Not connected"')
    page.wait_for_function('() => SRV.on && $("#status").textContent === "Saved on this computer"', timeout=10000)


def test_status_back_once_a_request_under_way_at_reconnect_is_answered(server: Server, pages: Any) -> None:
    pid, _ = stored_project(server, 'Reconnect status test')
    page = pages.open(url(server))
    show(page, pid)
    gate(page, 'POST', r'/ops/rename$')
    page.evaluate('() => { window.__sent = op("rename", {name: "Renamed across a reconnect"}); }')
    page.wait_for_function('() => window.__waiting === 1')
    page.evaluate('() => evCtl.abort()')
    page.wait_for_function('() => !SRV.on && $("#status").textContent === "Not connected"')
    page.wait_for_function('() => SRV.on', timeout=10000)        # hello again, with the rename still under way
    assert page.evaluate('() => sendN') == 1
    assert page.evaluate('() => { __open(); return window.__sent.then(r => r.ok); }')
    page.wait_for_function('() => $("#status").textContent === "Saved on this computer"', timeout=3000)
    assert page.evaluate('() => P.name') == 'Renamed across a reconnect'


# ---------------------------------------------------------------- the start message

def test_start_message_when_program_not_running(pages: Any) -> None:
    """The page (as a browser cache would keep it) on a port where nothing answers."""
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    scripts = ('base.js', 'net.js', 'view.js', 'dialogs.js', 'main.js')
    files = {'/': 'index.html', '/index.html': 'index.html', **{f'/app/{n}': f'app/{n}' for n in scripts}}
    ctx = pages.context()

    def serve(route: Any) -> None:
        path = '/' + route.request.url.split('/', 3)[3].split('?')[0]
        if path in files:
            route.fulfill(path=str(WEB / files[path]))
        else:
            route.continue_()
    ctx.route(f'http://127.0.0.1:{port}/**', serve)
    page = pages.open(f'http://127.0.0.1:{port}/', ctx=ctx, ready='() => !$("#startMsg").hidden')
    assert page.is_visible('#startRetry')
    assert 'python -m canon_beat_mapper' in page.inner_text('#startMsg')
    assert focus_walk(page) <= {'startRetry', 'BODY'}
    page = pages.open((WEB / 'index.html').as_uri(), ready='() => !$("#startMsg").hidden')
    assert page.is_hidden('#startRetry')
    assert focus_walk(page) == {'BODY'}


def focus_walk(page: Any) -> set[str]:
    """What Tab reaches (ids, or the tag of an element without one) behind the start message; Enter is pressed on
    each, except Try again, which loads the page again."""
    seen: set[str] = set()
    for _ in range(12):
        page.keyboard.press('Tab')
        at = page.evaluate('() => document.activeElement.id || document.activeElement.tagName')
        seen.add(at)
        if at != 'startRetry':
            page.keyboard.press('Enter')
    assert page.evaluate('() => !document.querySelector("dialog[open]") && $("#jobsPanel").hidden')
    return seen


# ---------------------------------------------------------------- P20-P22 (8.9)

def centre_pos(page: Any) -> float:
    """The story position (0-100) at the middle of the map view."""
    return page.evaluate('() => { const w = $("#mapWrap"), g = ui.mapGeo; '
                         'return (w.scrollLeft + w.clientWidth / 2 - g.L) / g.plotW * 100; }')


def centre_on(page: Any, k: str) -> None:
    """Scrolls the map so that beat k is in the middle of the view."""
    page.evaluate('k => { const w = $("#mapWrap"), r = $(`#mapWrap [data-k="${k}"]`).getBoundingClientRect(); '
                  'w.scrollLeft += r.left - w.getBoundingClientRect().left - w.clientWidth / 2; }', k)


def beat_box(page: Any, k: str) -> dict:
    return page.evaluate('k => { const r = $(`#mapWrap [data-k="${k}"]`).getBoundingClientRect(); '
                         'return {left: r.left, right: r.right, x: r.left + r.width / 2}; }', k)


def test_p20_zoom_anchor_only_in_view(server: Server, pages: Any) -> None:
    page = example(server, pages)
    page.evaluate('() => zoomTo(3)')
    page.focus('#mapWrap [data-k="c|e10"]')
    page.evaluate('() => { $("#mapWrap").scrollLeft += 1500; }')
    pos = centre_pos(page)
    page.keyboard.press('=')
    assert page.evaluate('() => ui.zoom') == 4
    assert abs(centre_pos(page) - pos) < .5
    # with the beat in view it stays where it is
    page.evaluate('() => zoomTo(3)')
    centre_on(page, 'c|e10')
    page.focus('#mapWrap [data-k="c|e10"]')
    x = beat_box(page, 'c|e10')['x']
    page.keyboard.press('=')
    assert page.evaluate('() => ui.zoom') == 4
    assert abs(beat_box(page, 'c|e10')['x'] - x) <= 2


def test_p21_focus_ring_on_hidden_beat_notch(server: Server, pages: Any) -> None:
    page = example(server, pages)
    page.evaluate('() => zoomTo(2)')
    page.focus('#mapWrap [data-k="c|d1"]')
    page.keyboard.press('-')
    assert page.evaluate('() => ui.zoom') == 1.5
    assert page.evaluate('() => document.activeElement.matches("g.st.tick")')
    assert page.evaluate('() => getComputedStyle(document.activeElement.querySelector("circle")).strokeWidth') == '3px'


def test_p22_zero_keeps_focused_beat_in_view(server: Server, pages: Any) -> None:
    page = example(server, pages, viewport={'width': 420, 'height': 900})
    page.evaluate('() => zoomTo(2)')
    centre_on(page, 'c|d5')
    page.focus('#mapWrap [data-k="c|d5"]')
    page.keyboard.press('0')
    assert page.evaluate('() => ui.zoom') == 1
    box = beat_box(page, 'c|d5')
    wrap = page.evaluate('() => { const r = $("#mapWrap").getBoundingClientRect(); '
                         'return {left: r.left, right: r.right, sl: $("#mapWrap").scrollLeft, L: ui.mapGeo.L}; }')
    left = wrap['left'] + (wrap['L'] if wrap['sl'] > 4 else 0)
    assert left <= box['left'] and box['right'] <= wrap['right']
    # with no beat focused, 0 goes back to the start
    page.evaluate('() => { zoomTo(2); $("#mapWrap").scrollLeft = 400; document.activeElement.blur(); }')
    page.keyboard.press('0')
    assert page.evaluate('() => [ui.zoom, $("#mapWrap").scrollLeft]') == [1, 0]


# ---------------------------------------------------------------- dialog pid checks (8.3)

def open_edit_dialog(page: Any, sid: str) -> None:
    page.evaluate('sid => { openStoryDlg("edit", sid); }', sid)
    page.wait_for_function('() => $("#dlgStory").open && $("#dsText").value !== "Loading…" && !$("#dsSave").disabled')


def test_story_dialog_saves_after_a_background_job(server: Server, pages: Any) -> None:
    pid, (s1, s2) = stored_project(server, 'Dialog test', fics=2)
    page = pages.open(url(server))
    show(page, pid)
    open_edit_dialog(page, s1)
    rev = page.evaluate('() => P.rev')
    server.ok('POST', '/api/jobs', {'client': new_client(), 'kind': 'analyse', 'pid': pid, 'sid': s2, 'eng': 'quick'})
    page.wait_for_function('rev => P.rev > rev', arg=rev, timeout=20000)      # the job's result arrived
    page.fill('#dsStoryTitle', 'Fic 1 retitled')
    page.click('#dsSave')
    page.wait_for_function('sid => P.stories[sid].title === "Fic 1 retitled" && !$("#dlgStory").open', arg=s1)
    assert GONE_TOAST not in toasts(page)


def test_story_dialog_refuses_after_the_text_was_removed_elsewhere(server: Server, pages: Any) -> None:
    pid, (s1,) = stored_project(server, 'Removed text test')
    page = pages.open(url(server))
    show(page, pid)
    open_edit_dialog(page, s1)
    server.ok('POST', f'/api/projects/{pid}/ops/remove_fanfic', {'client': new_client(), 'sid': s1})
    page.wait_for_function('sid => !P.stories[sid]', arg=s1)
    assert page.evaluate('() => $("#dlgStory").open')
    page.fill('#dsStoryTitle', 'Too late')
    page.click('#dsSave')
    wait_toast(page, GONE_TOAST)


def test_story_dialog_saves_what_was_typed_while_the_text_loaded(server: Server, pages: Any) -> None:
    pid, (s1,) = stored_project(server, 'Typed while loading test')
    page = pages.open(url(server))
    show(page, pid)
    gate(page, 'GET', r'/stories/[^/]+/text')
    page.evaluate('sid => { openStoryDlg("edit", sid); }', s1)
    page.wait_for_function('() => window.__waiting === 1 && $("#dsText").value === "Loading…"')
    page.fill('#dsStoryTitle', 'Fic 1 (revised)')
    page.fill('#dsAuthor', 'B')
    page.evaluate('() => __open()')
    page.wait_for_function('() => !$("#dsSave").disabled')
    page.click('#dsSave')
    page.wait_for_function('sid => !$("#dlgStory").open && P.stories[sid].title === "Fic 1 (revised)"', arg=s1)
    stored = server.ok('GET', f'/api/projects/{pid}?client={new_client()}')['project']['stories'][s1]
    assert (stored['title'], stored['author']) == ('Fic 1 (revised)', 'B')


def test_project_deleted_elsewhere_closes_its_dialogs(server: Server, pages: Any) -> None:
    pid, (s1,) = stored_project(server, 'Deleted elsewhere test')
    page = pages.open(url(server))
    show(page, pid)
    open_edit_dialog(page, s1)
    assert server.request('DELETE', f'/api/projects/{pid}?client={new_client()}').status == 200
    page.wait_for_function('pid => P.id !== pid', arg=pid)
    wait_toast(page, 'This project was deleted in another tab.')
    assert not page.evaluate('() => $("#dlgStory").open')


# ---------------------------------------------------------------- answers out of order (8.3-8.4)

# The page's fetch, wrapped: the next answer whose request matches is handed to the page `ms` late. The request goes
# out at once, so the late answer carries the program's state of that moment. Every view the page draws is recorded.
HOLD = """() => {
  window.__held = 0; window.__released = 0; window.__hold = null; window.__shown = [];
  const real = window.fetch.bind(window);
  window.fetch = async (u, o) => {
    const res = await real(u, o), h = window.__hold, m = (o && o.method) || 'GET';
    if (h && m === h.method && h.re.test(String(u))) {
      window.__hold = null; window.__held++;
      await new Promise(r => setTimeout(r, h.ms)); window.__released++;
    }
    return res;
  };
  const draw = render;
  render = function () { window.__shown.push([P.rev, P.name]); return draw.apply(this, arguments); };
}"""


# The page's fetch, wrapped: the answer to a request that matches window.__gate = {method, re} waits until the test
# calls window.__open() (the request goes out at once). window.__waiting counts the answers held so far, and
# window.__ended records the job id of every jobEnded event the page receives.
GATE = """() => {
  window.__gate = null; window.__waiting = 0; window.__ended = [];
  let opened = null, done = new Promise(r => { opened = r; });
  window.__open = () => { window.__gate = null; opened(); };
  const real = window.fetch.bind(window);
  window.fetch = async (u, o) => {
    const res = await real(u, o), g = window.__gate, m = (o && o.method) || 'GET';
    if (g && m === g.method && g.re.test(String(u))) { window.__waiting++; await done; }
    return res;
  };
  const on = onEvent;
  onEvent = d => { if (d.type === 'jobEnded') window.__ended.push(d.job.id); return on(d); };
}"""


def gate(page: Any, method: str, pattern: str) -> None:
    """Holds the page's next answers to `method` requests whose URL matches the regex `pattern` (see GATE)."""
    page.evaluate(GATE)
    page.evaluate('([m, p]) => { window.__gate = {method: m, re: new RegExp(p)}; }', [method, pattern])


def shown_revs_never_fall(page: Any) -> None:
    revs = [r for r, _ in page.evaluate('() => window.__shown')]
    assert revs == sorted(revs), page.evaluate('() => window.__shown')


def test_late_project_read_does_not_replace_a_newer_answer(server: Server, pages: Any) -> None:
    pid, _ = stored_project(server, 'Order test A')
    page = pages.open(url(server))
    show(page, pid)
    page.evaluate(HOLD)
    page.evaluate('pid => { window.__hold = {method: "GET", re: new RegExp(`/api/projects/${pid}\\\\?client=[^&]*$`), '
                  'ms: 1000}; }', pid)
    # another tab renames: the page reads the project, and that answer is held
    server.ok('POST', f'/api/projects/{pid}/ops/rename', {'client': new_client(), 'name': 'From elsewhere'})
    page.wait_for_function('() => window.__held === 1')
    answer = page.evaluate('() => op("rename", {name: "From this tab"}).then(r => r.data)')
    page.wait_for_function('() => window.__released === 1')
    page.wait_for_timeout(200)
    assert page.evaluate('() => [P.name, P.rev, $("#pname").value]') == \
        ['From this tab', answer['rev'], 'From this tab']
    assert page.is_enabled('#bUndo')
    shown_revs_never_fall(page)


def test_late_op_answer_after_the_event_read(server: Server, pages: Any) -> None:
    pid, _ = stored_project(server, 'Order test B')
    page = pages.open(url(server))
    show(page, pid)
    page.evaluate(HOLD)
    page.evaluate('() => { window.__hold = {method: "POST", re: /\\/ops\\/rename$/, ms: 1000}; }')
    answer = page.evaluate('() => op("rename", {name: "Held answer"}).then(r => r.data)')
    assert page.evaluate('() => window.__held') == 1
    page.wait_for_timeout(200)
    assert page.evaluate('() => [P.name, P.rev, $("#pname").value]') == \
        ['Held answer', answer['rev'], 'Held answer']
    assert page.is_enabled('#bUndo')
    # the project read the event caused had installed this rev before the held answer came
    assert [answer['rev'], 'Held answer'] in page.evaluate('() => window.__shown')
    shown_revs_never_fall(page)


def test_new_project_catches_up_with_events_before_its_answer(server: Server, pages: Any) -> None:
    """The quick analysis of a new project is written (and announced) before the page has the project's answer:
    once the answer is in, the page fetches the newer rev the events announced, and announces the job's end once."""
    page = example(server, pages)
    page.evaluate(HOLD)
    page.evaluate('() => { window.__hold = {method: "POST", re: /\\/api\\/projects$/, ms: 1000}; }')
    page.click('#bNew')
    page.wait_for_selector('#dlgStory[open]')
    page.fill('#dsName', 'Caught up')
    page.fill('#dsStoryTitle', 'Romeo and Juliet')
    page.fill('#dsText', STORY)
    page.select_option('#dsEngSel', 'quick')
    page.click('#dsGo')
    page.wait_for_function('() => window.__held === 1')
    pid = wait_for(lambda: next((p['id'] for p in server.ok('GET', '/api/projects')['projects']
                                 if p['name'] == 'Caught up'), None), 10, 'the new project')
    wait_for(lambda: server.ok('GET', f'/api/projects/{pid}?client={new_client()}')['rev'] >= 2, 10, 'its analysis')
    page.wait_for_function('pid => P.id === pid && !!orig().an', arg=pid)
    shown_revs_never_fall(page)
    wait_toast(page, 'Analysed “Romeo and Juliet”.')
    page.wait_for_timeout(200)
    assert [t for t in toasts(page) if t.startswith('Analysed')] == ['Analysed “Romeo and Juliet”.']


def test_job_that_fails_at_once_is_announced_after_its_queued_toast(server: Server, pages: Any) -> None:
    """A job can end before the answer that queued it arrives: its end is announced after the queued toast, and
    the error stays on screen."""
    pid, (sid,) = stored_project(server, 'Fast failure test')
    page = pages.open(url(server))
    show(page, pid)
    gate(page, 'POST', r'/api/jobs$')
    page.evaluate('sid => { window.__sent = sendJob("analyse", sid, {eng: "ollama", model: "missing-model"}); }', sid)
    page.wait_for_function('() => window.__waiting === 1 && window.__ended.length === 1')    # it failed first
    page.evaluate('() => { __open(); return window.__sent; }')
    page.wait_for_function('() => __toasts.some(t => t.startsWith("Could not analyse"))')
    got = [t for t in toasts(page) if t.startswith(('Analysis of', 'Could not analyse'))]
    assert len(got) == 2 and got[0] == 'Analysis of “Fic 1” queued with Ollama · missing-model.'
    assert got[1].startswith('Could not analyse “Fic 1”: That model is not installed in Ollama.')
    page.wait_for_timeout(1000)
    assert page.evaluate('() => [$("#toast").hidden, $("#toast").className, $("#toast").textContent]') == \
        [False, 'toast err', got[1]]


def test_end_of_another_tabs_job_waits_for_a_request_under_way(server: Server, pages: Any) -> None:
    """While a request of this tab is under way, the end of a job of the open project that this tab did not queue
    waits (that request might be the one that queued it), and is announced once the request is answered."""
    pid, (sid,) = stored_project(server, 'Held end test')
    page = pages.open(url(server))
    show(page, pid)
    gate(page, 'POST', r'/ops/rename$')
    page.evaluate('() => { window.__sent = op("rename", {name: "Held end test renamed"}); }')
    page.wait_for_function('() => window.__waiting === 1')
    server.ok('POST', '/api/jobs', {'client': new_client(), 'kind': 'analyse', 'pid': pid, 'sid': sid,
                                    'eng': 'ollama', 'model': 'missing-model'})
    page.wait_for_function('() => window.__ended.length === 1')
    page.wait_for_timeout(100)
    assert not [t for t in toasts(page) if t.startswith('Could not analyse')]
    page.evaluate('() => { __open(); return window.__sent; }')
    page.wait_for_function('() => __toasts.some(t => t.startsWith("Could not analyse"))')
    page.wait_for_timeout(200)
    assert len([t for t in toasts(page) if t.startswith('Could not analyse')]) == 1


# ---------------------------------------------------------------- exports

def test_export_files(server: Server, pages: Any) -> None:
    page = example(server, pages)
    got = page.evaluate("""async () => {
      const j = await exportFile('json'), p = await exportFile('png');
      return {jname: j.name, json: JSON.parse(await j.blob.text()), pname: p.name, w: p.w, h: p.h,
              svg: (await p.blob.text()).slice(0, 4)};
    }""")
    assert got['jname'].endswith('.json') and got['json']['format'] == 'canon-beat-mapper'
    assert got['pname'].endswith('-beat-map.png') and got['svg'] == '<svg'
    assert got['w'] > 0 and got['h'] > 0


# ---------------------------------------------------------------- migration from the browser version (8.7)

def test_preferences_move_to_the_program(make_server: Callable[[], Server], pages: Any) -> None:
    server = make_server()
    ctx = pages.context()
    ctx.add_init_script("""if (!sessionStorage.getItem('seeded')) {
      sessionStorage.setItem('seeded', '1');
      localStorage.setItem('cbm:engine', 'quick'); localStorage.setItem('cbm:model:ollama', 'mock-other');
      localStorage.setItem('cbm:model:api', ''); localStorage.setItem('cbm:qpaused', '1');
      localStorage.setItem('cbm:qconc', '2');
    }""")
    page = pages.open(url(server), ctx=ctx)
    keys = ['cbm:engine', 'cbm:model:ollama', 'cbm:model:api', 'cbm:qpaused', 'cbm:qconc']
    page.wait_for_function('ks => ks.every(k => localStorage.getItem(k) === null)', arg=keys)
    cfg = server.ok('GET', '/api/config')
    assert cfg['prefs'] == {'engine': 'quick', 'models': {'api': '', 'ollama': 'mock-other'}}
    jobs = server.ok('GET', '/api/jobs')
    assert (jobs['paused'], jobs['conc']) == (True, 2)
    page.wait_for_function('() => JQ.paused && JQ.conc === 2 && SRV.cfg.prefs.engine === "quick"')
    # a second load sends nothing (the keys are gone), so choices made since stay
    server.ok('POST', '/api/queue', {'client': new_client(), 'paused': False})
    pages.reload(page)
    page.wait_for_timeout(300)
    assert server.ok('GET', '/api/jobs')['paused'] is False


def old_projects(server: Server, *names: str) -> list[dict]:
    """Records as the browser version kept them: projects made in the program, exported and deleted again."""
    records = []
    for name in names:
        pid, _ = stored_project(server, name)
        records.append(json.loads(server.get(f'/api/projects/{pid}/export/json?client={new_client()}').body)['project'])
        server.request('DELETE', f'/api/projects/{pid}?client={new_client()}')
    return records


def seed_old_projects(page: Any, records: list[dict]) -> None:
    """Puts the records in the browser version's database of the page's browser context."""
    page.evaluate("""recs => new Promise((res, rej) => {
      const q = indexedDB.open('canon-beat-mapper', 1);
      q.onupgradeneeded = () => q.result.createObjectStore('projects', { keyPath: 'id' });
      q.onsuccess = () => { const tx = q.result.transaction('projects', 'readwrite');
        for (const rec of recs) tx.objectStore('projects').put(rec);
        tx.oncomplete = () => { q.result.close(); res(); }; tx.onerror = rej; };
      q.onerror = rej;
    })""", records)


def project_names(server: Server) -> list[str]:
    return sorted(p['name'] for p in server.ok('GET', '/api/projects')['projects'])


def test_browser_version_projects_import(make_server: Callable[[], Server], pages: Any) -> None:
    server = make_server()
    records = old_projects(server, 'From the old version')
    page = pages.open(url(server))
    seed_old_projects(page, records)
    pages.reload(page)
    page.wait_for_function('() => !$("#migBanner").hidden')
    assert page.inner_text('#migText') == '1 project from the browser version is stored in this browser.'
    page.click('#migGo')
    wait_toast(page, 'Imported 1 project.')
    assert page.is_hidden('#migBanner')
    page.wait_for_function('() => projList.some(p => p.name === "From the old version")')
    assert page.evaluate('() => lsGet("cbm:migrated")') == '1'
    pages.reload(page)
    page.wait_for_timeout(300)
    assert page.is_hidden('#migBanner')


def test_import_in_one_tab_ends_the_offer_in_the_others(make_server: Callable[[], Server], pages: Any) -> None:
    server = make_server()
    records = old_projects(server, 'Old project 1', 'Old project 2')
    ctx = pages.context()
    a = pages.open(url(server), ctx=ctx)
    seed_old_projects(a, records)
    pages.reload(a)
    b, c = pages.open(url(server), ctx=ctx), pages.open(url(server), ctx=ctx)
    for page in (a, b, c):
        page.wait_for_function('() => !$("#migBanner").hidden')
    # Import is clicked in two tabs before either has finished
    gate(a, 'POST', r'/api/import\?')
    a.click('#migGo')
    a.wait_for_function('() => window.__waiting === 1')
    b.click('#migGo')
    b.wait_for_timeout(200)
    a.evaluate('() => __open()')
    wait_toast(a, 'Imported 2 projects.')
    for page in (a, b, c):
        page.wait_for_function('() => $("#migBanner").hidden')
    b.wait_for_function('() => !$("#migGo").disabled')
    assert project_names(server) == ['Old project 1', 'Old project 2']
    # a tab whose banner is still up imports nothing once another tab has
    c.evaluate('() => { $("#migBanner").hidden = false; return runMigration(); }')
    assert c.is_hidden('#migBanner')
    assert project_names(server) == ['Old project 1', 'Old project 2']
    assert not [t for p in (b, c) for t in toasts(p) if t.startswith('Imported')]


def test_import_again_after_an_interruption_skips_what_arrived(make_server: Callable[[], Server],
                                                              pages: Any) -> None:
    server = make_server()
    records = old_projects(server, 'Old project 1', 'Old project 2', 'Old project 3')
    page = pages.open(url(server))
    seed_old_projects(page, records)
    pages.reload(page)
    page.wait_for_function('() => !$("#migBanner").hidden')
    calls = []

    def second_fails(route: Any) -> None:
        calls.append(1)
        if len(calls) == 2:
            route.abort('connectionreset')
        else:
            route.continue_()
    page.route('**/api/import?*', second_fails)
    page.click('#migGo')
    wait_toast(page, 'Canon Beat Mapper is not answering, so that change was not saved.')
    assert page.is_visible('#migBanner')
    assert len(project_names(server)) == 1
    page.unroute('**/api/import?*')
    page.click('#migGo')
    wait_toast(page, 'Imported 3 projects.')
    assert page.is_hidden('#migBanner')
    assert project_names(server) == ['Old project 1', 'Old project 2', 'Old project 3']
