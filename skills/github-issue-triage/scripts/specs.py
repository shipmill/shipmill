#!/usr/bin/env python3
"""Keep a repo's feature specs: its logic is the package's shipmill.scripts.specs
(src/shipmill/scripts/specs.py, spec 148, S-148-8), whose docstring is the full usage.

Usage:
  specs.py new [--dir D] [--title T] SLUG
  specs.py check [--dir D] [--decisions F]
  specs.py find [--dir D] TERM...
  specs.py criteria [--dir D] NNN
  specs.py coverage [--dir D] [--root R] [--spec NNN]...
  specs.py split [--dir D] [--repo OWNER/REPO] [--group K,K...]... [--after B:A]... [--milestone T]
                 [--base REF] [--json] NNN
  specs.py same-approval [--base REF] SPEC ANSWERED_HEAD HEAD
  specs.py contradictions [--base REF] [--decisions F] [--new-only] [--json] SPEC

This file keeps the guard and the shim alone. A script that loads it by its path gets the package
module's names, private ones too, as the same objects. Run as a program, or as `shipmill script
specs`, it calls that module's main. Python 3.10, standard library only.
"""

from __future__ import annotations

import sys
from pathlib import Path

if str(Path(__file__).resolve().parents[2]) not in sys.path:  # the skills folder, holding the guard
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import _shipmill_guard

_shipmill_guard.check(__file__, ("script", "specs"), __name__ == "__main__")  # spec 148
_shipmill_guard.shim(globals(), "shipmill.scripts.specs")
