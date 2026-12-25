#!/usr/bin/env python3
"""The links of a chain of work across issues and repos (spec 017): `shipmill script chains <command>`, run
with this script's arguments. `show`, `impact`, `stalled` and `path` read a chain, each with its own `--help`;
`link` and `unlink` write it, and their usage is the docstring of src/shipmill/scripts/chains.py.

This file keeps the guard and the command alone, and holds no name to read. Python 3.10, standard
library only.
"""

from __future__ import annotations

import sys
from pathlib import Path

if str(Path(__file__).resolve().parents[2]) not in sys.path:  # the skills folder, holding the guard
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import _shipmill_guard

_shipmill_guard.check(__file__, ("script", "chains"), __name__ == "__main__")  # spec 148
_shipmill_guard.command(globals(), ("script", "chains"))
