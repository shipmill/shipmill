"""One way every shipmill script runs gh: its logic is the package's shipmill.scripts.gh_call, which
is shipmill.forge.gh_call (src/shipmill/forge/gh_call.py; spec 148, S-148-4; spec 166, F-6), and
which docs/retry-policy.md (D-174) describes.

This file keeps the guard and the shim alone. Every skill script loads it by path once,
registered as `shipmill_gh_call`, and gets the package module's names, private ones too, as the
same objects; a rebinding through it is the package module's. Run as a program, or as
`shipmill script gh-call`, it calls that module's main. Python 3.10, standard library only.
"""

from __future__ import annotations

import sys
from pathlib import Path

if str(Path(__file__).resolve().parents[2]) not in sys.path:  # the skills folder, holding the guard
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import _shipmill_guard

_shipmill_guard.check(__file__, ("script", "gh-call"), __name__ == "__main__")  # spec 148
_shipmill_guard.shim(globals(), "shipmill.scripts.gh_call")
