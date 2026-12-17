"""Runtime settings from defaults, a TOML file, the environment, and the CLI.

Precedence is CLI flags, then environment variables, then the config file,
then built-in defaults. ``MEMFIX_STATE`` selects the state directory.
``MEMFIX_SCAN_ROOTS`` is an ``os.pathsep``-separated list of scan roots.
There is no built-in temporary-directory scan root.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import tomllib


@dataclass(frozen=True)
class Settings:
    state_dir: Path
    scan_roots: tuple[str, ...]
    agents_dir: str | None
    hard: int = 500
    warn: int = 480
    target: int = 450
    rule_date: str = "2026-12-16"

    @property
    def captures_dir(self) -> Path:
        return self.state_dir / "captures"

    @property
    def history_path(self) -> Path:
        return self.state_dir / "history.csv"

    @property
    def latest_path(self) -> Path:
        return self.state_dir / "latest.json"

    @property
    def max_chars(self) -> int:
        """Greatest legal fact length. Hard-fail begins at ``hard``."""

        return self.hard - 1

    @property
    def gate_target(self) -> int:
        """Warn threshold passed to ``check_fact`` (never above ``max_chars``)."""

        return min(self.target, self.max_chars)

    @property
    def split_limit(self) -> int:
        """Inclusive proposal limit. Parts stay within the legal length."""

        return min(self.target, self.max_chars)


def load_settings(
    *,
    config_path: str | None = None,
    state_dir: str | None = None,
    scan_roots: list[str] | None = None,
    agents_dir: str | None = None,
) -> Settings:
    """Load settings. Explicit arguments are the CLI values and win."""

    file_path = _resolve_config_path(config_path)
    data: dict = {}
    if file_path is not None:
        with file_path.open("rb") as handle:
            loaded = tomllib.load(handle)
        if not isinstance(loaded, dict):
            raise ValueError(f"config {file_path} must be a TOML table")
        data = loaded
    thresholds = data.get("thresholds") or {}
    if not isinstance(thresholds, dict):
        raise ValueError("config thresholds must be a table")

    if state_dir is not None:
        chosen_state = state_dir
    elif os.environ.get("MEMFIX_STATE"):
        chosen_state = os.environ["MEMFIX_STATE"]
    else:
        chosen_state = str(data.get("state_dir") or "state")

    if scan_roots is not None:
        chosen_roots = tuple(scan_roots)
    elif os.environ.get("MEMFIX_SCAN_ROOTS"):
        chosen_roots = tuple(
            part for part in os.environ["MEMFIX_SCAN_ROOTS"].split(os.pathsep) if part
        )
    else:
        raw_roots = data.get("scan_roots") or ["."]
        if isinstance(raw_roots, str):
            raw_roots = [raw_roots]
        chosen_roots = tuple(str(item) for item in raw_roots)

    if agents_dir is not None:
        chosen_agents = agents_dir or None
    elif os.environ.get("MEMFIX_AGENTS_DIR"):
        chosen_agents = os.environ["MEMFIX_AGENTS_DIR"] or None
    else:
        raw_agents = data.get("agents_dir")
        chosen_agents = str(raw_agents) if raw_agents else None

    hard = int(thresholds.get("hard", 500))
    warn = int(thresholds.get("warn", 480))
    target = int(thresholds.get("target", 450))
    _validate_thresholds(hard, warn, target)
    if not chosen_roots:
        raise ValueError("scan_roots must name at least one directory")
    return Settings(
        state_dir=Path(chosen_state),
        scan_roots=chosen_roots,
        agents_dir=chosen_agents,
        hard=hard,
        warn=warn,
        target=target,
    )


def _resolve_config_path(config_path: str | None) -> Path | None:
    if config_path:
        path = Path(config_path)
        if not path.is_file():
            raise ValueError(f"config file not found: {path}")
        return path
    env = os.environ.get("MEMFIX_CONFIG")
    if env:
        path = Path(env)
        if not path.is_file():
            raise ValueError(f"config file not found: {path}")
        return path
    local = Path("memfix.toml")
    if local.is_file():
        return local
    return None


def _validate_thresholds(hard: int, warn: int, target: int) -> None:
    if hard < 2:
        raise ValueError("thresholds.hard must be >= 2")
    if not (0 < target <= hard):
        raise ValueError("thresholds.target must satisfy 0 < target <= hard")
    if not (0 < warn < hard):
        raise ValueError("thresholds.warn must satisfy 0 < warn < hard")
