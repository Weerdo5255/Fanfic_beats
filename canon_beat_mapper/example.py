"""The example project: Romeo and Juliet with three fanfics, served at pid 'example' and never stored.

data/example.json holds it in the stored (serialized) form. Any edit or job addressed to the example turns a fresh
copy into a new project (materialize).
"""
from __future__ import annotations

from collections.abc import Container
from functools import cache
from importlib import resources

from .jscompat import now_iso, parse_json
from .model import new_id

EXAMPLE_ID = 'example'
EXAMPLE_PNAME = 'Example project'


@cache
def _example_text() -> str:
    return (resources.files(__package__) / 'data' / 'example.json').read_text(encoding='utf-8')


def make_sample() -> dict:
    """A fresh copy of the example project (stored form, key order kept, no 'sample' key)."""
    return parse_json(_example_text())


def materialize(sample: dict, taken: Container[str]) -> dict:
    """Turns the example into a new project: a new 'p' id not in `taken` and `created` now. Returns `sample`."""
    sample['id'] = new_id('p', taken)
    sample['created'] = now_iso()
    return sample
