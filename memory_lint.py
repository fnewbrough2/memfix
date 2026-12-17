#!/usr/bin/env python3
"""Compatibility wrapper for previous ``memory_lint.py`` invocations.

Prefer ``memfix`` or ``python -m memfix``. Flags are the same, except
``--mark-rewritten`` and ``--mark-resolved`` require ``--bot <slug>``.
Status events are written only to ``captures/<slug>.jsonl``.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from memfix.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
