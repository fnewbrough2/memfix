"""Transcript search reads only the paths it is given."""

import json

from memfix.transcripts import search_transcripts


def test_search_jsonl_and_text(tmp_path):
    needle = "Bot Alpha counts synthetic blue widgets"
    jsonl = tmp_path / "chat.jsonl"
    jsonl.write_text(
        "\n".join(
            [
                json.dumps({"text": "too short to extend the needle"}),
                json.dumps({"role": "note", "text": needle + " and then logs the demo ledger."}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    text = tmp_path / "notes.txt"
    text.write_text(needle + "\n", encoding="utf-8")
    hits = search_transcripts([str(text), str(jsonl)], needle, min_extra=5)
    assert len(hits) == 1
    assert hits[0].path == str(jsonl)
    assert hits[0].line_no == 2
    assert "demo ledger" in hits[0].text
    assert hits[0].extra_chars >= 5


def test_search_nested_json(tmp_path):
    needle = "synthetic widget tail"
    payload = {"messages": [{"body": "prefix " + needle + " recovered from export"}]}
    path = tmp_path / "export.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    hits = search_transcripts([str(path)], needle, min_extra=1)
    assert len(hits) == 1
    assert hits[0].text.startswith("prefix ")


def test_empty_path_list():
    assert search_transcripts([], "synthetic needle") == []
