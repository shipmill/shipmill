"""Classify a repo's issues by what triage still owes them: its logic is the package's
shipmill.state.triage (src/shipmill/state/triage.py, spec 148, S-148-5), whose docstring defines
each state.

This file keeps the guard and the shim alone. A skill script that loads it by path, registered as
`shipmill_triage_state`, gets the package module's names, private ones too, as the same objects;
a rebinding through it is the package module's. Run as a program, or as `shipmill state triage`,
it calls that module's main. Python 3.10, standard library only.
"""

from __future__ import annotations

import sys
from pathlib import Path

if str(Path(__file__).resolve().parents[2]) not in sys.path:  # the skills folder, holding the guard
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import _shipmill_guard

_shipmill_guard.check(__file__, ("state", "triage"), __name__ == "__main__")  # spec 148
_shipmill_guard.shim(globals(), "shipmill.state.triage")
