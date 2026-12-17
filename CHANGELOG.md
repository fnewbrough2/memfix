# Changelog

## 0.1.0

First packaged release of the memory-health tool. Covers the package port and the capture-status fixes.

### Package

- `memfix` console entry point with lint, audit, capture, split, recover, and rewrite-pack modes.
- `memory_lint.py` forwards to the same CLI.
- Config file, `MEMFIX_STATE`, and `MEMFIX_SCAN_ROOTS` select the state directory, scan roots, and the 500/480/450 thresholds.
- `looks_cut` and `check_fact` for export, verify, and load gates.
- Transcript search over files passed by path.
- Pytest workflow on push and pull request.
- Gitignore for state, capture logs, audit output, archives, and backup files.

### Capture status

- `--mark-rewritten SHA` requires `--bot SLUG` and appends a status event only to `captures/<slug>.jsonl`.
- `--mark-resolved SHA --bot SLUG --reason "..."` records a resolved status the same way.
- Capture state folds on `(bot, sha256)`. Identical fact text for two bots stays two captures.
- A sha prefix that matches zero captures or more than one capture for that bot fails without writing.
- Directory globs are sorted.
- `--rewrite-pack` prints `memfix --mark-rewritten <sha> --bot <slug>`.
- `--repair-misfiled` reports status events whose capture lives in another bot's file and does not modify files.

### Gate and split

- Cut, truncated, and trimmed markers fail at any length.
- Mid-word endings and missing final punctuation fail past 120 characters.
- Hard-fail at 500 characters and above. Warn on 451–499. The target is 450.
- `split_fact` proposes parts of at most 450 characters. A cut tail is flagged for source recovery and is not trimmed or closed with a new period.
- Recover and audit read only configured scan roots plus transcript paths passed on the command line.
