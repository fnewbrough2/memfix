"""CLI modes, including the per-bot mark regression and the compatibility wrapper."""

import json
import subprocess
import sys
from pathlib import Path

from memfix import __version__
from memfix.cli import main
from memfix.captures import load_captures

ROOT = Path(__file__).resolve().parents[1]
FACT = "Bot Alpha and Bot Beta share this synthetic fact about a blue widget on shelf three."


def test_version_and_usage(capsys):
    assert main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == __version__
    assert main([]) == 2
    assert "usage" in capsys.readouterr().err.lower() or "memfix" in capsys.readouterr().err
    assert main(["--mark-rewritten", "abc"]) == 2
    err = capsys.readouterr().err
    assert "--bot" in err
    assert main(["--mark-resolved", "abc", "--bot", "bot-alpha"]) == 2
    assert "--reason" in capsys.readouterr().err
    assert main(["--audit", "--capture", "-"]) == 2


def test_cli_mark_beta_leaves_alpha_file_bytes(tmp_path, capsys):
    fact = tmp_path / "fact.txt"
    fact.write_text(FACT + "\n", encoding="utf-8")
    state = tmp_path / "state"
    assert main(["--capture", str(fact), "--bot", "bot-alpha", "--state", str(state)]) == 0
    assert main(["--capture", str(fact), "--bot", "bot-beta", "--state", str(state)]) == 0
    capsys.readouterr()
    alpha = state / "captures" / "bot-alpha.jsonl"
    before = alpha.read_bytes()
    digest = json.loads(before.decode().splitlines()[0])["sha256"]
    assert main(["--mark-rewritten", digest, "--bot", "bot-beta", "--state", str(state)]) == 0
    assert alpha.read_bytes() == before
    event = json.loads((state / "captures" / "bot-beta.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert event == {
        "event": "status",
        "bot": "bot-beta",
        "sha256": digest,
        "status": "rewritten",
        "at_et": event["at_et"],
    }
    folded = load_captures(state / "captures")
    assert folded[("bot-alpha", digest)]["status"] == "open"
    assert folded[("bot-beta", digest)]["status"] == "rewritten"
    pack = main(["--rewrite-pack", "bot-alpha", "--state", str(state)])
    assert pack == 0
    output = capsys.readouterr().out
    assert f"--mark-rewritten {digest} --bot bot-alpha" in output


def test_cli_prefix_ambiguity_writes_nothing(tmp_path, capsys):
    directory = tmp_path / "state" / "captures"
    directory.mkdir(parents=True)
    rows = [
        {"bot": "bot-alpha", "sha256": "abc111111111", "status": "open", "full_text": "one synthetic fact for prefix."},
        {"bot": "bot-alpha", "sha256": "abc222222222", "status": "open", "full_text": "two synthetic fact for prefix."},
    ]
    path = directory / "bot-alpha.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    before = path.read_bytes()
    code = main(["--mark-rewritten", "abc", "--bot", "bot-alpha", "--state", str(tmp_path / "state")])
    err = capsys.readouterr().err
    assert code == 2
    assert "matches 2" in err
    assert path.read_bytes() == before
    missing = main(["--mark-rewritten", "fff", "--bot", "bot-alpha", "--state", str(tmp_path / "state")])
    assert missing == 2
    assert "no capture for bot bot-alpha" in capsys.readouterr().err
    assert path.read_bytes() == before


def test_repair_misfiled_is_read_only(tmp_path, capsys):
    directory = tmp_path / "state" / "captures"
    directory.mkdir(parents=True)
    digest = "d" * 64
    (directory / "bot-beta.jsonl").write_text(
        json.dumps({"bot": "bot-beta", "sha256": digest, "status": "open", "full_text": FACT}) + "\n",
        encoding="utf-8",
    )
    (directory / "bot-alpha.jsonl").write_text(
        json.dumps(
            {"event": "status", "sha256": digest, "status": "rewritten", "at_et": "2026-12-17 00:00 UTC"}
        )
        + "\n",
        encoding="utf-8",
    )
    before = {path.name: path.read_bytes() for path in sorted(directory.glob("*.jsonl"))}
    code = main(["--repair-misfiled", "--state", str(tmp_path / "state")])
    output = capsys.readouterr().out
    assert code == 1
    assert "MISFILED" in output
    assert "bot-alpha.jsonl" in output
    assert "bot-beta.jsonl" in output
    assert {path.name: path.read_bytes() for path in sorted(directory.glob("*.jsonl"))} == before
    clean = tmp_path / "empty-state"
    assert main(["--repair-misfiled", "--state", str(clean)]) == 0
    assert "no misfiled" in capsys.readouterr().out
    assert not clean.exists()


def test_env_state_dir(monkeypatch, tmp_path, capsys):
    fact = tmp_path / "fact.txt"
    fact.write_text(FACT + "\n", encoding="utf-8")
    state = tmp_path / "env-state"
    monkeypatch.setenv("MEMFIX_STATE", str(state))
    assert main(["--capture", str(fact), "--bot", "bot-alpha"]) == 0
    assert (state / "captures" / "bot-alpha.jsonl").is_file()
    capsys.readouterr()


def test_compatibility_wrapper_help():
    proc = subprocess.run(
        [sys.executable, str(ROOT / "memory_lint.py"), "--help"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "--mark-rewritten" in proc.stdout
    assert "--bot" in proc.stdout
    assert "--repair-misfiled" in proc.stdout
    module = subprocess.run(
        [sys.executable, "-m", "memfix", "--version"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        env={**dict(**{k: v for k, v in __import__("os").environ.items()}), "PYTHONPATH": str(ROOT)},
    )
    assert module.returncode == 0
    assert module.stdout.strip() == __version__


def test_version_matches_pyproject():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert f'version = "{__version__}"' in text
