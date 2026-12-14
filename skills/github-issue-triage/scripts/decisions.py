#!/usr/bin/env python3
"""Keep a repo's decisions log: its logic is the package's shipmill.scripts.decisions
(src/shipmill/scripts/decisions.py, spec 148, S-148-8), whose docstring is the full usage.

Usage:
  decisions.py check [--file F]
  decisions.py find [--file F] [--all] TERM...
  decisions.py add [--file F] --title T --rule R --why W --applies A --enforced E
                   --source owner/repo#N [--supersedes D-N] [--date YYYY-MM-DD]
                   [--zone ZONE [--config C] [--decided-at TIME]]

This file keeps the guard and the shim alone. A script that loads it by its path gets the package
module's names, private ones too, as the same objects. Run as a program, or as `shipmill script
decisions`, it calls that module's main. Python 3.10, standard library only.
"""

from __future__ import annotations

import sys
from pathlib import Path

if str(Path(__file__).resolve().parents[2]) not in sys.path:  # the skills folder, holding the guard
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import _shipmill_guard

_shipmill_guard.check(__file__, ("script", "decisions"), __name__ == "__main__")  # spec 148
_shipmill_guard.shim(globals(), "shipmill.scripts.decisions")
