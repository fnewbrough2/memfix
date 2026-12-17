"""Command line for the memfix memory-health tools.

Exit codes: 0 clean, 1 violations or misfiled status events, 2 usage error.
``--mark-rewritten`` and ``--mark-resolved`` require ``--bot``. Status events
are appended only to that bot's capture log.
"""

from __future__ import annotations

import argparse
import json
import sys

from memfix import __version__
from memfix.audit import audit, format_audit
from memfix.captures import CaptureLookupError, capture, format_rewrite_pack, mark, repair_misfiled
from memfix.config import load_settings
from memfix.lint import collect_facts, lint_facts, render_rows, render_summary
from memfix.recover import recover
from memfix.split import split_fact

EPILOG = """
examples:
  memfix exports/bot-alpha/memory.jsonl
  memfix --capture - --bot bot-alpha --type world
  memfix --rewrite-pack bot-alpha
  memfix --mark-rewritten SHA --bot bot-alpha
  memfix --mark-resolved SHA --bot bot-alpha --reason "duplicate"
  memfix --repair-misfiled
  memfix --recover --root ./exports
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="memfix",
        description=(
            "Gate, lint, capture, and split memory facts. "
            "Facts must stay at or under 499 characters; the target is 450."
        ),
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("paths", nargs="*", help="export files or folders to lint; '-' reads stdin")
    parser.add_argument("--text", help="lint pasted text (blank lines or '- ' bullets separate facts)")
    parser.add_argument("--bot", help="bot slug for capture, mark, pasted input, or split context")
    parser.add_argument("--type", default="?", help="memory type stored with --capture")
    parser.add_argument("--meta", default="", help="library file or note stored with --capture")
    parser.add_argument("--strict", action="store_true", help="lint: also fail on over-target warnings")
    parser.add_argument("--json", action="store_true", help="lint or --repair-misfiled: print JSON")
    parser.add_argument("--audit", action="store_true", help="scan newest export per bot and update history")
    parser.add_argument(
        "--record",
        nargs=2,
        action="append",
        metavar=("SOURCE", "FILE"),
        help="with --audit: add a row from a recall dump",
    )
    parser.add_argument("--capture", nargs="?", const="-", metavar="FILE", help="capture fact text from FILE or stdin")
    parser.add_argument("--recover", action="store_true", help="capture cut facts, using fuller copies under scan roots")
    parser.add_argument("--rewrite-pack", metavar="BOT", help="print open captures and the exact mark command")
    parser.add_argument("--mark-rewritten", metavar="SHA256", help="append a rewritten status event; requires --bot")
    parser.add_argument("--mark-resolved", metavar="SHA256", help="append a resolved status event; requires --bot and --reason")
    parser.add_argument("--reason", help="reason stored on a status event")
    parser.add_argument("--split", metavar="FILE", help="print proposed parts for one fact (file or '-')")
    parser.add_argument(
        "--repair-misfiled",
        action="store_true",
        help="report status events whose capture lives in another bot's file; read-only",
    )
    parser.add_argument("--include-backups", action="store_true", help="with --audit: also scan backup exports")
    parser.add_argument("--transcript", action="append", default=[], metavar="FILE", help="with --recover: extra transcript export")
    parser.add_argument("--config", help="TOML config path (else MEMFIX_CONFIG, else ./memfix.toml)")
    parser.add_argument("--state", help="state directory (else MEMFIX_STATE, else config, else ./state)")
    parser.add_argument("--root", action="append", metavar="DIR", help="scan root (repeatable); overrides config and MEMFIX_SCAN_ROOTS")
    parser.add_argument("--agents-dir", help="optional roster directory; unset skips roster lookup")
    parser.add_argument("--version", action="store_true", help="print version and exit")
    args = parser.parse_args(argv)
    if args.version:
        print(__version__)
        return 0

    modes = [
        name
        for name, enabled in (
            ("audit", args.audit),
            ("repair-misfiled", args.repair_misfiled),
            ("recover", args.recover),
            ("rewrite-pack", bool(args.rewrite_pack)),
            ("mark-rewritten", bool(args.mark_rewritten)),
            ("mark-resolved", bool(args.mark_resolved)),
            ("capture", args.capture is not None),
            ("split", bool(args.split)),
        )
        if enabled
    ]
    if len(modes) > 1:
        return _usage(f"choose one mode, got: {', '.join(modes)}")
    if args.record and not args.audit:
        return _usage("--record requires --audit")
    if args.transcript and not args.recover:
        return _usage("--transcript requires --recover")
    if args.include_backups and not (args.audit or args.recover):
        return _usage("--include-backups requires --audit or --recover")
    if args.strict and modes:
        return _usage("--strict applies to lint mode")
    if args.json and modes and modes != ["repair-misfiled"]:
        return _usage("--json applies to lint mode or --repair-misfiled")
    if args.text and modes:
        return _usage("--text applies to lint mode")
    if (args.mark_rewritten or args.mark_resolved) and not args.bot:
        flag = "--mark-rewritten" if args.mark_rewritten else "--mark-resolved"
        return _usage(
            f"{flag} requires --bot <slug>. "
            "Status is stored only in captures/<slug>.jsonl and matched on (bot, sha256)."
        )
    if args.mark_resolved and not args.reason:
        return _usage('--mark-resolved requires --reason "..."')
    if args.reason and not (args.mark_resolved or args.mark_rewritten):
        return _usage("--reason requires --mark-resolved or --mark-rewritten")
    if args.capture is not None and not args.bot:
        return _usage("--capture requires --bot")

    try:
        settings = load_settings(
            config_path=args.config,
            state_dir=args.state,
            scan_roots=args.root,
            agents_dir=args.agents_dir,
        )
    except (OSError, ValueError) as exc:
        return _usage(str(exc))

    try:
        if args.audit:
            result = audit(settings, args.record, include_backups=args.include_backups)
            print(format_audit(result), end="")
            return 0
        if args.repair_misfiled:
            return _repair(settings, as_json=args.json)
        if args.recover:
            stats = recover(settings, args.transcript, include_backups=True)
            print(json.dumps(stats, indent=1))
            return 0
        if args.rewrite_pack:
            print(format_rewrite_pack(args.rewrite_pack, settings.captures_dir), end="")
            return 0
        if args.mark_rewritten:
            mark(
                args.mark_rewritten,
                args.bot,
                captures_dir=settings.captures_dir,
                status="rewritten",
                reason=args.reason,
            )
            return 0
        if args.mark_resolved:
            mark(
                args.mark_resolved,
                args.bot,
                captures_dir=settings.captures_dir,
                status="resolved",
                reason=args.reason,
            )
            return 0
        if args.capture is not None:
            body = sys.stdin.read() if args.capture == "-" else _read(args.capture)
            capture(
                body,
                args.bot,
                args.type,
                args.meta,
                captures_dir=settings.captures_dir,
                limit=settings.split_limit,
            )
            return 0
        if args.split:
            body = sys.stdin.read() if args.split == "-" else _read(args.split)
            parts, tail, flags = split_fact(body, limit=settings.split_limit)
            for index, part in enumerate(parts, 1):
                print(f"Part {index} ({len(part)} chars): {part}")
            if tail:
                print(f"LOST TAIL: {tail}")
            for flag in flags:
                print("Note:", flag)
            return 0
    except CaptureLookupError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.code
    except OSError as exc:
        return _usage(str(exc))

    if not args.paths and not args.text:
        parser.print_help(sys.stderr)
        return 2
    facts = collect_facts(args.paths, args.text, args.bot)
    report = lint_facts(
        facts,
        max_chars=settings.max_chars,
        target_chars=settings.gate_target,
        strict=args.strict,
    )
    rows = render_rows(report, as_json=args.json)
    if rows:
        print(rows)
    print(render_summary(report), file=sys.stderr)
    return report.exit_code


def _repair(settings, *, as_json: bool) -> int:
    findings = repair_misfiled(settings.captures_dir)
    if as_json:
        print(json.dumps([item.as_dict() for item in findings], indent=1))
    elif not findings:
        print("no misfiled status events")
    else:
        for item in findings:
            where = ",".join(item.capture_files) if item.capture_files else "-"
            print(
                f"MISFILED status_file={item.status_file} line={item.line} "
                f"sha256={item.sha256} declared_bot={item.declared_bot} "
                f"capture_files={where} issue={item.issue}"
            )
    return 1 if findings else 0


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _usage(message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
