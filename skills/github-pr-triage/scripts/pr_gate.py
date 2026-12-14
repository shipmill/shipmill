#!/usr/bin/env python3
"""Merge gate: is each PR open, mergeable, and green on every CI check that has finished? Its
logic, and the docstring `--help` prints, is the package's shipmill.scripts.pr_gate
(src/shipmill/scripts/pr_gate.py, spec 148, S-148-9).

This file keeps the guard and the shim alone. A script, test or loader that loads it by its path
gets the package module's names, private ones too, as the same objects; a rebinding through it is
the package module's. Run as a program, or as `shipmill script pr-gate`, it calls that module's
main. Python 3.10, standard library only.
"""

from __future__ import annotations

import sys
from pathlib import Path

if str(Path(__file__).resolve().parents[2]) not in sys.path:  # the skills folder, holding the guard
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import _shipmill_guard

_shipmill_guard.check(__file__, ("script", "pr-gate"), __name__ == "__main__")  # spec 148
_shipmill_guard.shim(globals(), "shipmill.scripts.pr_gate")
