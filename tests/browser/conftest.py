"""Browser tests (design 11.5): the page in Chromium against the program, run as in the API tests (a subprocess with
the mock Claude API and mock Ollama, on free ports).

Every test in this folder is skipped when the `playwright` package cannot be imported or Playwright has no Chromium.
Pages run offline: requests to other hosts (the web fonts) are refused.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.api.conftest import Server, env_text
from tests.mocks.mock_anthropic import start_mock_anthropic
from tests.mocks.mock_ollama import start_mock_ollama

try:
    from playwright.sync_api import Browser, Page, sync_playwright
except ImportError:
    sync_playwright = None

HERE = Path(__file__).resolve().parent
READY = '() => typeof P !== "undefined" && !!P && SRV.on'
# every toast the page shows from then on goes into window.__toasts (a later toast replaces the text on screen)
RECORD_TOASTS = '() => { window.__toasts = []; const t = toast; toast = (m, err) => { __toasts.push(m); t(m, err); }; }'


def _why_skip() -> str | None:
    if sync_playwright is None:
        return 'the playwright package is not installed'
    with sync_playwright() as pw:
        exe = Path(pw.chromium.executable_path)
    return None if exe.is_file() else f'Playwright has no Chromium ({exe})'


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    mine = [item for item in items if HERE in Path(item.path).parents]
    why = _why_skip() if mine else None
    for item in mine if why else []:
        item.add_marker(pytest.mark.skip(reason=why))


@pytest.fixture(scope='module')
def make_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Callable[[], Server]]:
    """make_server() -> a started program with its own data folder and the mock engines in its `.env`. Stopped at
    the end of the module; none may have broken a lock rule."""
    claude, ollama = start_mock_anthropic(0), start_mock_ollama(0)
    started: list[Server] = []

    def make() -> Server:
        workdir = tmp_path_factory.mktemp('page')
        env_file = workdir / '.env'
        env_file.write_text(env_text(claude.url, ollama.url), 'utf-8')
        started.append(Server(workdir, env_file, workdir / 'data').start())
        return started[-1]

    yield make
    for srv in started:
        srv.stop()
        srv.check_locks()
    claude.close()
    ollama.close()


@pytest.fixture(scope='module')
def server(make_server: Callable[[], Server]) -> Server:
    """One program for the module."""
    return make_server()


@pytest.fixture(scope='module')
def browser() -> Iterator[Browser]:
    """Chromium for the module (one Playwright driver runs at a time, so it stops with the module)."""
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        yield b
        b.close()


class Pages:
    """Opens pages (each in a context of its own unless given one) and collects their uncaught script errors."""

    def __init__(self, browser: Browser) -> None:
        self.browser = browser
        self.contexts: list[Any] = []
        self.errors: list[str] = []

    def context(self, **kw: Any) -> Any:
        ctx = self.browser.new_context(locale='en-US', timezone_id='UTC', **{'viewport': {'width': 1280,
                                                                                          'height': 900}, **kw})
        ctx.route(re.compile(r'^https?://(?!127\.0\.0\.1[:/])'), lambda route: route.abort())
        self.contexts.append(ctx)
        return ctx

    def open(self, url: str | None = None, *, ctx: Any = None, ready: str | None = READY, **kw: Any) -> Page:
        """A page at url (None: blank), waiting for `ready` (default: a project shown and the event stream on; the
        page's toasts are then recorded)."""
        page = (ctx or self.context(**kw)).new_page()
        page.set_default_timeout(15000)
        page.on('pageerror', lambda e: self.errors.append(f'{page.url}: {e}'))
        if url:
            page.goto(url)
            if ready:
                page.wait_for_function(ready)
            if ready == READY:
                page.evaluate(RECORD_TOASTS)
        return page

    def reload(self, page: Page) -> None:
        """Loads the page again (a new page load, with a new client id), waiting as open() does."""
        page.reload()
        page.wait_for_function(READY)
        page.evaluate(RECORD_TOASTS)

    def close(self) -> None:
        for ctx in self.contexts:
            ctx.close()


@pytest.fixture
def pages(browser: Browser) -> Iterator[Pages]:
    """Pages for one test; the test fails if any of them threw an uncaught error."""
    p = Pages(browser)
    yield p
    p.close()
    assert not p.errors, p.errors
