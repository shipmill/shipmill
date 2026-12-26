#!/usr/bin/env python3
"""A GitHub Actions run's failing tests, per job: `shipmill script failed-tests`, run with this script's arguments.

This file keeps the guard and the command alone, and holds no name to read. Python 3.10, standard
library only.
"""

from __future__ import annotations

import sys
from pathlib import Path

if str(Path(__file__).resolve().parents[2]) not in sys.path:  # the skills folder, holding the guard
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import _shipmill_guard

_shipmill_guard.check(__file__, ("script", "failed-tests"), __name__ == "__main__")  # spec 148
_shipmill_guard.command(globals(), ("script", "failed-tests"))
