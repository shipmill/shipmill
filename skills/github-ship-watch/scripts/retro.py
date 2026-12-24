#!/usr/bin/env python3
"""The weekly retro's gather, findings, proposal and dedupe: `shipmill script retro <command>`, run with
this script's arguments (spec 169). Its `--help` lists the commands, and each command's `--help` is its
usage.

This file keeps the guard and the command alone, and holds no name to read. Python 3.10, standard
library only.
"""

from __future__ import annotations

import sys
from pathlib import Path

if str(Path(__file__).resolve().parents[2]) not in sys.path:  # the skills folder, holding the guard
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import _shipmill_guard

_shipmill_guard.check(__file__, ("script", "retro"), __name__ == "__main__")  # spec 148
_shipmill_guard.command(globals(), ("script", "retro"))
