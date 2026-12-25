"""A red default branch, and the merges that may have turned it red (spec 079): `shipmill script base-red`,
run with this script's arguments (spec 171). Its `--help` is the usage.

This file keeps the guard and the command alone, and holds no name to read. Python 3.10, standard
library only.
"""

from __future__ import annotations

import sys
from pathlib import Path

if str(Path(__file__).resolve().parents[2]) not in sys.path:  # the skills folder, holding the guard
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import _shipmill_guard

_shipmill_guard.check(__file__, ("script", "base-red"), __name__ == "__main__")  # spec 148
_shipmill_guard.command(globals(), ("script", "base-red"))
