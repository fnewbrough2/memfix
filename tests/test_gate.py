"""Gate helpers: markers at any length, ending shape past 120, and 450/499/500."""

import pytest

from memfix import check_fact, looks_cut
from memfix.gate import FactCheck


def ended(n: int, end: str = ".") -> str:
    assert n >= len(end)
    return ("w" * (n - len(end))) + end


def test_package_exports_gate_helpers():
    assert looks_cut("Noted [truncated]") == "truncated marker"
    result = check_fact(ended(450))
    assert isinstance(result, FactCheck)
    assert result.level == "ok"


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("Noted [text cut off]", "cut-off marker"),
        ("Noted [text cut off mid-export]", "cut-off marker"),
        ("[Text Cut Off]", "cut-off marker"),
        ("Short [truncated]", "truncated marker"),
        ("Short [truncated at export]", "truncated marker"),
        ("(trimmed)", "trimmed marker"),
        ("Done (Trimmed) now", "trimmed marker"),
        ("Done...", "ellipsis marker"),
        ("Done…", "ellipsis marker"),
    ],
)
def test_markers_flag_at_any_length(text, reason):
    assert looks_cut(text) == reason
    result = check_fact(text)
    assert result.level == "fail"
    assert result.cut == reason
    assert result.passed is False


def test_punctuation_boundary_is_over_120():
    assert looks_cut("w" * 120) is None
    assert check_fact("w" * 120).level == "ok"
    assert looks_cut("w" * 121) == "missing final punctuation"
    assert check_fact("w" * 121).level == "fail"


def test_mid_word_and_missing_punctuation_are_distinct():
    mid = ("w" * 120) + " and"
    assert looks_cut(mid) == "ends mid-word"
    hyphen = ("w" * 120) + "-"
    assert looks_cut(hyphen) == "ends mid-word"
    single = ("w" * 119) + " x"
    assert looks_cut(single) == "ends mid-word"
    missing = "w" * 130
    assert looks_cut(missing) == "missing final punctuation"
    assert looks_cut("short and") is None


def test_terminal_punctuation_is_not_a_cut():
    assert looks_cut(ended(200)) is None
    assert looks_cut(ended(200, end="!")) is None
    assert looks_cut(ended(200, end="?")) is None


def test_length_bands_use_499_and_450():
    assert check_fact(ended(450)).level == "ok"
    warn = check_fact(ended(451))
    assert warn.level == "warn"
    assert warn.passed is True
    assert "450" in warn.reason
    assert check_fact(ended(499)).level == "warn"
    fail = check_fact(ended(500))
    assert fail.level == "fail"
    assert fail.cut is None
    assert "exceeds 499" in fail.reason


def test_cut_and_over_length_are_both_reported():
    text = ended(500) + " [truncated]"
    result = check_fact(text)
    assert result.level == "fail"
    assert result.cut == "truncated marker"
    assert "exceeds 499" in result.reason


def test_custom_limits():
    result = check_fact(ended(80), max_chars=99, target_chars=60)
    assert result.level == "warn"
    with pytest.raises(ValueError):
        check_fact("ok.", max_chars=10, target_chars=11)
    with pytest.raises(TypeError):
        looks_cut(None)
