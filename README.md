# memfix

Versioned memory-health linter, capture/split workflow, and export length gate.

> **Community tool, not an official Grok Bot or xAI product.** Released under the MIT License and provided "as is", without warranty of any kind.

Memory exports cut a fact at 500 characters and the cut text is gone. Keep every fact at or under the 450-character target. Split anything longer at sentence boundaries into self-contained parts. Do not save a cut tail until a fuller copy is recovered from source.

## Install

```bash
pip install -e ".[dev]"
memfix --version
```

`python -m memfix` and `python memory_lint.py` call the same command.

## Length gate

`memfix.looks_cut` and `memfix.check_fact` are the shared helpers for export, verify, and load gates. The same length rule is what the companion exporter [botmove-export](https://github.com/fnewbrough2/botmove-export) applies before a package is loaded.

| Length or shape | Result |
| --- | --- |
| Cut marker at any length: `[text cut off...]`, `[truncated...]`, `(trimmed)`, or a trailing ellipsis | Hard fail |
| Mid-word ending, or no final punctuation, when the text is longer than 120 characters | Hard fail |
| 500 characters or more (`len > 499`) | Hard fail |
| 451–499 characters (over the 450 target, still under the hard limit) | Warning |
| 450 characters or fewer, and not cut | Pass |

```python
from memfix import check_fact, looks_cut

looks_cut("Noted [truncated]")
check_fact(fact_text)  # max_chars=499, target_chars=450
```

`check_fact(...).level` is `ok`, `warn`, or `fail`. `passed` is true unless the level is `fail`. A loader that must stay on the 450 target should require `level == "ok"`.

## Configure

Copy `config.example.toml` to `memfix.toml` (gitignored) or pass `--config`.

| Setting | Default | Override |
| --- | --- | --- |
| State directory | `state` | `--state`, `MEMFIX_STATE` |
| Scan roots | `.` | `--root` (repeatable), `MEMFIX_SCAN_ROOTS` |
| Hard / warn / target | 500 / 480 / 450 | `[thresholds]` in the TOML file |
| Roster directory | unset | `--agents-dir`, `MEMFIX_AGENTS_DIR` |

Precedence is CLI, then environment, then the config file, then defaults. Scan roots are only the directories you set. Audit and recover do not add a built-in temporary directory.

State layout:

```text
state/
  captures/<slug>.jsonl
  history.csv
  latest.json
```

`state/`, `captures/`, `*.jsonl` outside `tests/fixtures/`, `history.csv`, `latest.json`, `archive/`, and `*.bak-*` are gitignored.

The audit column `warn_480_499` counts facts in `[warn, hard)` using the configured warn threshold (default 480). Lint warnings follow the target instead, so a 451–479 character fact warns in lint and is not in that audit bucket.

## Commands

```bash
memfix exports/bot-alpha/memory.jsonl
memfix --text "Bot Alpha keeps a synthetic blue widget on shelf three."
memfix --strict --json exports/bot-alpha
memfix --audit --root ./exports
memfix --capture fact.txt --bot bot-alpha --type world --meta world
memfix --split fact.txt
memfix --rewrite-pack bot-alpha
memfix --mark-rewritten SHA --bot bot-alpha
memfix --mark-resolved SHA --bot bot-alpha --reason "duplicate"
memfix --repair-misfiled
memfix --recover --root ./exports --transcript ./transcripts/bot-alpha.jsonl
```

Exit codes: `0` clean, `1` lint violations (or warnings with `--strict`, or misfiled status events), `2` usage error.

`--repair-misfiled` only prints. It does not rewrite capture logs.

## Capture workflow

Capture state is folded on `(bot, sha256)`. The same text saved for two bots is two captures, even though the sha256 matches.

1. Capture the fact for the owning bot.
2. Forget the old fact (match its opening words).
3. Save each proposed part as its own fact. Leave a cut tail for source recovery. Parts are proposals of at most 450 characters. The splitter does not trim a cut tail or close it with a new period.
4. Mark it rewritten. `--bot` is required:

```bash
memfix --mark-rewritten <sha256> --bot bot-alpha
```

`memfix --rewrite-pack bot-alpha` prints that command exactly. A sha prefix must match one capture for that bot. Zero matches or more than one match is an error, and no file is changed. The status event is appended only to `captures/<slug>.jsonl`:

```json
{"event": "status", "bot": "bot-alpha", "sha256": "<sha>", "status": "rewritten", "at_et": "<timestamp>"}
```

Marking `bot-beta` does not read or write `bot-alpha.jsonl`.

Lost tails can be searched in transcript exports passed by path:

```python
from memfix.transcripts import search_transcripts

search_transcripts(["./transcripts/bot-alpha.jsonl"], needle, min_extra=5)
```

`--recover` uses fuller copies found under the configured scan roots, plus any `--transcript` paths.

## Compatibility

`memory_lint.py` forwards to `memfix`. Existing flags map as follows.

| Previous invocation | memfix |
| --- | --- |
| `memory_lint.py FILE` | `memfix FILE` |
| `--text`, `--bot`, `--strict`, `--json` | same |
| `--audit`, `--record SOURCE FILE` | same |
| `--capture FILE`, `--recover`, `--split FILE` | same |
| `--rewrite-pack BOT` | same, and the pack prints `--bot` |
| `--mark-rewritten SHA` | `--mark-rewritten SHA --bot SLUG` |

`--mark-rewritten` without `--bot` is a usage error. The old form could attach a status event to whichever capture file happened to contain that sha prefix.

## Tests

```bash
pytest
```

Fixtures under `tests/fixtures/` are synthetic. Do not commit capture logs or real exports.

## License

MIT, see [LICENSE](LICENSE). Companion exporter: [botmove-export](https://github.com/fnewbrough2/botmove-export).
