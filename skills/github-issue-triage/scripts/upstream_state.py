#!/usr/bin/env python3
"""Read every open upstream report of a product for its coordinator (spec 038, D-47): its logic is
the package's shipmill.state.upstream (src/shipmill/state/upstream.py, spec 148, S-148-9), whose
docstring is its usage.

This file keeps the guard and the shim alone. A script or test that loads it by path gets the
package module's names, private ones too, as the same objects; a rebinding through it is the
package module's. Run as a program, or as `shipmill state upstream`, it calls that module's main.
Python 3.10, standard library only.
"""

from __future__ import annotations

import sys
from pathlib import Path

if str(Path(__file__).resolve().parents[2]) not in sys.path:  # the skills folder, holding the guard
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import _shipmill_guard

_shipmill_guard.check(__file__, ("state", "upstream"), __name__ == "__main__")  # spec 148
_shipmill_guard.shim(globals(), "shipmill.state.upstream")
