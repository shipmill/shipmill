"""Did anything in a repo move since the reads kept? The gate's pre-check (spec 103), `shipmill script
precheck`, run with this script's arguments (spec 173). Its `--help` is the usage; it exits 1 when
something moved.

This file keeps the guard and the command alone, and holds no name to read. Python 3.10, standard
library only.
"""

from __future__ import annotations

import sys
from pathlib import Path

if str(Path(__file__).resolve().parents[2]) not in sys.path:  # the skills folder, holding the guard
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import _shipmill_guard

_shipmill_guard.check(__file__, ("script", "precheck"), __name__ == "__main__")  # spec 148
_shipmill_guard.command(globals(), ("script", "precheck"))
