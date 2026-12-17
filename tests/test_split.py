"""split_fact is propose-only and treats 450 as an inclusive limit."""

import inspect

from memfix import split_fact
from memfix.gate import looks_cut


def test_default_limit_is_450_not_one_below():
    assert inspect.signature(split_fact).parameters["limit"].default == 450
    text = ("w" * 449) + "."
    assert len(text) == 450
    parts, tail, flags = split_fact(text)
    assert parts == [text]
    assert tail is None
    assert not any("over the limit" in flag for flag in flags)


def test_cut_tail_is_not_trimmed_or_closed():
    text = (
        "Bot Alpha counts synthetic blue widgets every morning before the demo warehouse opens. "
        "Stock then moves toward the back room and the"
    )
    assert looks_cut(text)
    parts, tail, flags = split_fact(text)
    assert parts == [
        "Bot Alpha counts synthetic blue widgets every morning before the demo warehouse opens."
    ]
    assert tail is not None
    assert tail.startswith("Stock then moves")
    assert tail.endswith("and the")
    assert not tail.endswith(".")
    assert all("the." not in part for part in parts)
    assert any("source recovery" in flag for flag in flags)
    assert all("closed with a period" not in flag for flag in flags)


def test_cut_marker_stays_in_the_tail():
    text = (
        "Bot Alpha counts synthetic blue widgets every morning before the demo warehouse opens. "
        "The rest was [text cut off]"
    )
    parts, tail, flags = split_fact(text)
    assert parts == [
        "Bot Alpha counts synthetic blue widgets every morning before the demo warehouse opens."
    ]
    assert tail is not None and "[text cut off]" in tail
    assert all("[text cut off]" not in part for part in parts)
    assert any("source recovery" in flag for flag in flags)
    assert all("no complete sentence" not in flag for flag in flags)


def test_marker_only_fact_has_no_proposed_part():
    text = "Bot Alpha note [truncated]"
    parts, tail, flags = split_fact(text)
    assert parts == []
    assert tail == text
    assert any("no complete sentence" in flag for flag in flags)


def test_over_limit_sentence_is_flagged_not_trimmed():
    text = ("W" * 500) + "."
    parts, tail, flags = split_fact(text)
    assert parts == [text]
    assert tail is None
    assert any("over the limit" in flag for flag in flags)
    assert len(parts[0]) == len(text)


def test_sentence_split_preserves_words():
    first = "Bot Alpha counts synthetic blue widgets in the demo warehouse."
    second = "Bot Beta logs the same synthetic count in a second demo ledger."
    text = f"{first} {second}"
    parts, tail, flags = split_fact(text, limit=max(len(first), len(second)))
    assert tail is None
    assert parts == [first, second]
    assert " ".join(parts) == text
    assert not flags


def test_rule_label_is_repeated_on_later_parts():
    first = "Alpha counts widgets in the demo bin."
    second = "Beta logs the count in the demo ledger."
    text = f"Rule 2024: {first} {second}"
    limit = len("Rule 2024: ") + max(len(first), len(second))
    parts, tail, flags = split_fact(text, limit=limit)
    assert tail is None
    assert parts[0] == f"Rule 2024: {first}"
    assert parts[1] == f"Rule 2024: {second}"
    assert not any("comma" in flag for flag in flags)


def test_comma_split_does_not_invent_a_period():
    text = "Alpha, beta, gamma, delta, epsilon, and zeta are synthetic demo labels for this split check."
    parts, tail, flags = split_fact(text, limit=40)
    assert tail is None
    assert any("comma" in flag for flag in flags)
    assert " ".join(parts) == text
    assert text.count(".") == sum(part.count(".") for part in parts)


def test_unbalanced_quote_is_flagged():
    text = "Bot Alpha stores a synthetic note (the blue widget is on shelf three."
    parts, tail, flags = split_fact(text)
    assert parts == [text]
    assert tail is None
    assert any("unbalanced" in flag for flag in flags)


def test_empty_fact():
    assert split_fact("  ")[2] == ["empty fact"]
