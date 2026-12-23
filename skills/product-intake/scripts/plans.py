#!/usr/bin/env python3
"""Check a goal plan's body, or list a plan issue's items: `shipmill script plans`, run with this
script's arguments (spec 169). Its `--help` is the usage.

This file keeps the guard and the command alone, and holds no name to read. Python 3.10, standard
library only.
"""

from __future__ import annotations

import sys
from pathlib import Path

if str(Path(__file__).resolve().parents[2]) not in sys.path:  # the skills folder, holding the guard
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import _shipmill_guard

_shipmill_guard.check(__file__, ("script", "plans"), __name__ == "__main__")  # spec 148
_shipmill_guard.command(globals(), ("script", "plans"))
