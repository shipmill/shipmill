"""A shipmill command run in a child process, for a caller whose read runs in another folder or environment:
its command line, and why one failed"""

import json
import subprocess
import sys
from pathlib import Path

STATE = "state"
SCRIPT = "script"

BOOT = (
    "import sys; sys.path.insert(0, sys.argv.pop(1)); sys.argv[0] = 'shipmill'; "  # its caller in the call ledger
    "from shipmill.commands import entry; entry.run()"
)
"""What the child runs: the package this one is in, its folder first, and `-P` so the child's folder shadows no
module"""

PACKAGE_ROOT = str(Path(__file__).resolve().parents[2])
"""The folder holding the shipmill package"""


def child(group: str, name: str) -> tuple[str, ...]:
    """`shipmill <group> <name>` in a child of this interpreter, its arguments to follow"""
    return (sys.executable, "-P", "-c", BOOT, PACKAGE_ROOT, group, name)


def child_failure(ran: subprocess.CompletedProcess[str]) -> str:
    """Why a child failed: a moved command's refusals, which it prints as JSON on stdout (O-2), each
    with its fix, else what the child wrote on stderr, or for refusals of another shape its stdout"""
    try:
        answer = json.loads(ran.stdout)
    except ValueError:
        answer = None
    refusals = answer.get("refusals") if isinstance(answer, dict) else None
    if not refusals:
        return (ran.stderr or "").strip()
    if not isinstance(refusals, list) or not all(isinstance(r, dict) and r.get("message") for r in refusals):
        return ((ran.stderr or "").strip() or ran.stdout.strip())[-500:]
    return "; ".join(str(text) for refusal in refusals for text in (refusal["message"], refusal.get("fix")) if text)
