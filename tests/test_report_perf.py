"""Comparison report speed and size (REPORT.md 7): the big project of 8.1 within the hard limits."""
from __future__ import annotations

import time

from canon_beat_mapper.report import build_report_html, build_report_zip
from tests.test_report_projects import example_project, make_big_project

HARD_LIMIT_S = 20          # the targets are 4 s (report) and 6 s (bundle) on the development container
MAX_BYTES = 8 * 1024 * 1024


def test_example_is_quick():
    t = time.perf_counter()
    build_report_html(example_project(), '24 December 2026')
    assert time.perf_counter() - t < HARD_LIMIT_S


def test_big_project_report_and_bundle():
    p = make_big_project()
    t = time.perf_counter()
    html = build_report_html(p, '24 December 2026')
    t_html = time.perf_counter() - t
    t = time.perf_counter()
    data = build_report_zip(p, '24 December 2026')
    t_zip = time.perf_counter() - t
    assert t_html < HARD_LIMIT_S and t_zip < HARD_LIMIT_S
    assert len(html.encode('utf-8')) < MAX_BYTES
    assert len(data) < MAX_BYTES
