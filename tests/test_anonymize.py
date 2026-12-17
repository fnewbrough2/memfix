"""Repository text stays on synthetic fixtures.

The denylist is stored as sha256 digests so the tokens themselves are not
written into the tree. The scan is case-insensitive and uses whole tokens,
including hyphenated tokens.
"""

import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "dist",
    "build",
    "node_modules",
}
TOKEN = re.compile(r"[A-Za-z]+(?:[-'][A-Za-z]+)*")
FORBIDDEN_TOKEN_SHA256 = frozenset(
    {
        "d0cfc2e5319b82cdc71a33873e826c93d7ee11363f8ac91c4fa3a2cfcd2286e5",
        "11becb396444ef85a1a5023d3b6393acb519d6576484e76cf13ea5ee3da07d64",
        "8e195c4a0f8cf5a16588caca74f0fd3b7a055ff060557b4a6a55e4c9fa193ec0",
        "54bada3f8fed5e5bc91ba29478f306df37c2e5d5cf2f239478fd0c7dcbcc4a6d",
        "9caeb25ba8e9ffac919cb1942ac60bda5b5be27499b976f7b49a3b7c9627a164",
        "c5156f39a155dc85b08f47cc4181d75f21af40420e2c54283156c06c1d48e04c",
        "68d85a0a124d90d9eea4b9e3b436db429c8223911d52076d70aef4b78d9686c5",
        "d7ae9de750a5640adf6e724d72643767faa73bca2941781dae9d276ff2d4b4ca",
        "3c5ddd0948295663886511e0fd7a3aa89a86837d620648b702cc698c836f0166",
        "393eb45b79f17427b13a2e15b46520ac96917b7397228ced1276ae78d53315ad",
        "d85135edba8dcf03d17144a635d198b461fb36cb5f34fd689bb5c6738911b20d",
        "68cfd7f293dc540cff3651037665bbc9e828b61f194e27b7e6109f633ed063e5",
        "b7ba3b766933ff1933f2844d1c035cadd073438b5368c09c93c468a12d1fce52",
        "234bf6de9acbfa0d4b64435a9eeca7dc4741e1a80af94ceb2c13d1020c2a070b",
        "83bca153b72013acb15cb637d6e92bca833bea2d496225a364d72181f94ffdb1",
        "f4f4df4551461e5f39a949886585ce74000c4dc64be2f61292c48b229947e11a",
    }
)


def _files():
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS or part.endswith(".egg-info") for part in path.parts):
            continue
        yield path


def test_repository_tokens_are_synthetic():
    hits = []
    for path in _files():
        text = path.read_text(encoding="utf-8", errors="replace")
        for token in TOKEN.findall(text):
            digest = hashlib.sha256(token.lower().encode()).hexdigest()
            if digest in FORBIDDEN_TOKEN_SHA256:
                hits.append(f"{path.relative_to(ROOT)}:{token}")
    assert hits == []


def test_no_builtin_temp_scan_root():
    needle = "/t" + "mp/bm" + "x4"
    marker = "bm" + "x4"
    hits = []
    for path in _files():
        text = path.read_text(encoding="utf-8", errors="replace")
        if needle in text or marker in text:
            hits.append(str(path.relative_to(ROOT)))
    assert hits == []


def test_gitignore_covers_state_and_keeps_fixtures():
    import subprocess

    ignored = subprocess.run(
        [
            "git",
            "check-ignore",
            "-v",
            "state/captures/bot-alpha.jsonl",
            "captures/bot-alpha.jsonl",
            "history.csv",
            "latest.json",
            "archive/note.txt",
            "note.bak-1",
            "outside.jsonl",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ignored.returncode == 0
    blocked = {line.split("\t", 1)[-1].strip() for line in ignored.stdout.splitlines()}
    for path in (
        "state/captures/bot-alpha.jsonl",
        "captures/bot-alpha.jsonl",
        "history.csv",
        "latest.json",
        "archive/note.txt",
        "note.bak-1",
        "outside.jsonl",
    ):
        assert path in blocked
    kept = subprocess.run(
        ["git", "check-ignore", "tests/fixtures/export.jsonl"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert kept.returncode == 1
