"""Memory-health gate, capture workflow, and export length checks.

Facts must stay strictly under 500 characters. The target is 450.
``looks_cut`` and ``check_fact`` are the shared helpers for export, verify,
and load gates.
"""

from memfix.gate import FactCheck, check_fact, looks_cut
from memfix.split import split_fact

__version__ = "0.1.0"

__all__ = [
    "FactCheck",
    "check_fact",
    "looks_cut",
    "split_fact",
    "__version__",
]
