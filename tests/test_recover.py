"""Recovery stays inside configured roots unless a transcript path is passed."""

import inspect
import json

from memfix.config import Settings
from memfix.gate import looks_cut
from memfix.recover import recover, recovery_corpus, strip_cut
from memfix.split import split_fact


BASE = (
    "Bot Alpha counts synthetic blue widgets every morning before the demo warehouse "
    "opens and then"
)
ROOT_FULL = BASE + " logs the total in the demo ledger."
OUTSIDE_FULL = BASE + " logs the total in the demo ledger plus an outside-only coda."
CUT = BASE + " [text cut off]"


def _write_export(root):
    path = root / "bot-alpha" / "raw" / "memory-raw.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {"text": CUT, "date": "2026-12-17", "memoryType": "world"}
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    return path


def test_recovery_corpus_requires_roots_and_stays_inside_them(tmp_path):
    assert inspect.signature(recovery_corpus).parameters["roots"].default is inspect.Parameter.empty
    root = tmp_path / "root"
    other = tmp_path / "other"
    _write_export(root)
    _write_export(other)
    (root / "transcripts").mkdir(parents=True)
    (root / "transcripts" / "chat.txt").write_text(ROOT_FULL + "\n", encoding="utf-8")
    (other / "transcripts").mkdir(parents=True)
    (other / "transcripts" / "chat.txt").write_text(OUTSIDE_FULL + "\n", encoding="utf-8")
    found = [path for path, _text in recovery_corpus([str(root)])]
    assert found
    assert all(str(path).startswith(str(root)) for path in found)
    assert all(not str(path).startswith(str(other)) for path in found)


def test_recover_ignores_text_outside_the_scan_root(tmp_path):
    root = tmp_path / "root"
    other = tmp_path / "other"
    _write_export(root)
    (root / "transcripts").mkdir(parents=True)
    (root / "transcripts" / "chat.txt").write_text(ROOT_FULL + "\n", encoding="utf-8")
    (other / "transcripts").mkdir(parents=True)
    (other / "transcripts" / "chat.txt").write_text(OUTSIDE_FULL + "\n", encoding="utf-8")
    assert looks_cut(CUT)
    assert not looks_cut(ROOT_FULL)
    assert ROOT_FULL.startswith(strip_cut(CUT))
    settings = Settings(state_dir=tmp_path / "state", scan_roots=(str(root),), agents_dir=None)
    stats = recover(settings)
    assert stats["bot-alpha"]["cut"] == 1
    assert stats["bot-alpha"]["recovered"] == 1
    saved = (settings.captures_dir / "bot-alpha.jsonl").read_text(encoding="utf-8")
    assert "outside-only" not in saved
    assert "demo ledger" in saved
    record = json.loads(saved.splitlines()[0])
    assert record["source"] == "recovered"
    parts, tail, flags = split_fact(record["full_text"])
    assert tail is None
    assert parts
    assert all("source recovery" not in flag for flag in flags)


def test_explicit_transcript_path_is_searched(tmp_path):
    root = tmp_path / "root"
    other = tmp_path / "other"
    _write_export(root)
    transcript = other / "chat.txt"
    transcript.parent.mkdir(parents=True)
    transcript.write_text(OUTSIDE_FULL + "\n", encoding="utf-8")
    settings = Settings(state_dir=tmp_path / "state", scan_roots=(str(root),), agents_dir=None)
    stats = recover(settings, [str(transcript)])
    assert stats["bot-alpha"]["recovered"] == 1
    saved = (settings.captures_dir / "bot-alpha.jsonl").read_text(encoding="utf-8")
    assert "outside-only" in saved
