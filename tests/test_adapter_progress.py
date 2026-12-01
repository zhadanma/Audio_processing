"""进度解析（纯函数，不需要 GPU）。"""
from __future__ import annotations

import pytest

from app.separation.adapters.roformer6 import parse_progress


@pytest.mark.parametrize("line,expected", [
    ("Processing audio chunks:  42%|####      | 42/100", 42),
    ("Processing audio chunks: 100%|##########| 100/100", 100),
    ("  0%|", 0),
    ("BigShifts passes...: 100%|##########| 1/1", 100),
])
def test_parse_progress_extracts_percentage(line, expected):
    assert parse_progress(line) == expected


@pytest.mark.parametrize("line", [
    "", "Elapsed time: 27.3 seconds.", "no percentage here", "300%",
])
def test_parse_progress_returns_none_when_absent(line):
    assert parse_progress(line) is None
