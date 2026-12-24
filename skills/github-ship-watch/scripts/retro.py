#!/usr/bin/env python3
"""The weekly retro's findings, proposal and dedupe: their logic is the package's shipmill.scripts.retro
(src/shipmill/scripts/retro.py, spec 148, S-148-9), whose docstring is their usage. Its gather is
`shipmill script retro gather` (spec 169).

This file keeps the guard and the shim alone. A script that loads it by path gets the package
module's names, private ones too, as the same objects; a rebinding through it is the package
module's. Run as a program, or as `shipmill script retro`, it calls that module's main. Python
3.10, standard library only.
"""

from __future__ import annotations

import sys
from pathlib import Path

if str(Path(__file__).resolve().parents[2]) not in sys.path:  # the skills folder, holding the guard
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import _shipmill_guard

_shipmill_guard.check(__file__, ("script", "retro"), __name__ == "__main__")  # spec 148
_shipmill_guard.shim(globals(), "shipmill.scripts.retro")
