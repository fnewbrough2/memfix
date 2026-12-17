"""Settings precedence: defaults, TOML, environment, CLI."""

from pathlib import Path

import pytest

from memfix.config import load_settings


def test_defaults(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MEMFIX_STATE", raising=False)
    monkeypatch.delenv("MEMFIX_SCAN_ROOTS", raising=False)
    monkeypatch.delenv("MEMFIX_CONFIG", raising=False)
    monkeypatch.delenv("MEMFIX_AGENTS_DIR", raising=False)
    settings = load_settings()
    assert settings.state_dir == Path("state")
    assert settings.scan_roots == (".",)
    assert (settings.hard, settings.warn, settings.target) == (500, 480, 450)
    assert settings.max_chars == 499
    assert settings.gate_target == 450
    assert settings.split_limit == 450
    assert settings.agents_dir is None


def test_env_and_cli_override_file(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    config = tmp_path / "memfix.toml"
    config.write_text(
        "\n".join(
            [
                'state_dir = "from-file"',
                'scan_roots = ["from-file-root"]',
                'agents_dir = "from-file-agents"',
                "",
                "[thresholds]",
                "hard = 400",
                "warn = 300",
                "target = 200",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("MEMFIX_STATE", "from-env")
    monkeypatch.setenv("MEMFIX_SCAN_ROOTS", "env-a:env-b")
    settings = load_settings()
    assert settings.state_dir == Path("from-env")
    assert settings.scan_roots == ("env-a", "env-b")
    assert settings.hard == 400
    assert settings.agents_dir == "from-file-agents"
    cli = load_settings(state_dir="from-cli", scan_roots=["cli-root"], agents_dir="")
    assert cli.state_dir == Path("from-cli")
    assert cli.scan_roots == ("cli-root",)
    assert cli.agents_dir is None


def test_invalid_thresholds_fail(tmp_path):
    config = tmp_path / "bad.toml"
    config.write_text("[thresholds]\nhard = 10\nwarn = 50\ntarget = 4\n", encoding="utf-8")
    with pytest.raises(ValueError, match="warn"):
        load_settings(config_path=str(config))
