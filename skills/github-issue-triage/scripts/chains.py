#!/usr/bin/env python3
"""Write and show the links of a chain of work across issues and repos (spec 017): its logic is the
package's shipmill.scripts.chains (src/shipmill/scripts/chains.py, spec 148, S-148-9), whose
docstring is its usage.

This file keeps the guard and the shim alone. A script or test that loads it by path gets the
package module's names, private ones too, as the same objects; a rebinding through it is the
package module's. Run as a program, or as `shipmill script chains`, it calls that module's main.
Python 3.10, standard library only.
"""

from __future__ import annotations

import sys
from pathlib import Path

if str(Path(__file__).resolve().parents[2]) not in sys.path:  # the skills folder, holding the guard
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import _shipmill_guard

_shipmill_guard.check(__file__, ("script", "chains"), __name__ == "__main__")  # spec 148
_shipmill_guard.shim(globals(), "shipmill.scripts.chains")
