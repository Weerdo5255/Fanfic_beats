"""Shared fixtures: frozen JavaScript outputs (`golden`), an empty data folder (`tmp_data`) and a client id.

Importing this module removes the proxy variables from the test process: httpx (used by the anthropic SDK) and
urllib follow HTTP_PROXY/ALL_PROXY and do not skip localhost on their own, and every test talks to local servers.
Test subprocesses inherit the cleaned environment.
"""
from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from canon_beat_mapper.jscompat import parse_json
from canon_beat_mapper.model import rid

GOLDEN_DIR = Path(__file__).parent / 'golden'
PROXY_VARS = ('http_proxy', 'https_proxy', 'all_proxy', 'no_proxy')


def _strip_proxies() -> None:
    for name in PROXY_VARS:
        os.environ.pop(name, None)
        os.environ.pop(name.upper(), None)
    os.environ['NO_PROXY'] = '127.0.0.1,localhost,::1'


_strip_proxies()


@pytest.fixture(scope='session')
def golden() -> Callable[[str], Any]:
    """golden('core/core_example_serialized.json') -> the parsed file from tests/golden/. Each call parses the file
    again, so callers may change what they get. A missing file skips the test (WP1b has not frozen it yet)."""
    def load(name: str) -> Any:
        path = GOLDEN_DIR / name
        if not path.is_file():
            pytest.skip(f'golden not frozen yet: {name}')
        return parse_json(path.read_text(encoding='utf-8'))
    return load


@pytest.fixture
def tmp_data(tmp_path: Path) -> Path:
    """An empty data folder."""
    path = tmp_path / 'data'
    path.mkdir()
    return path


@pytest.fixture
def client_id() -> str:
    """A fresh client id of the form the page sends."""
    return 'client' + rid()
