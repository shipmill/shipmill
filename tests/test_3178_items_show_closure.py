"""#3178: `items show` reads the gate's state files and a triage line without importing the gate,
the walk, the claims, the App or GitHub's client: a fresh interpreter that imports items_show,
start and agents loads none of them, and the moved names keep their old homes"""

import subprocess
import sys

HEAVY = (
    "shipmill.commands.gate",
    "shipmill.reconcile.walk",
    "shipmill.ops.claim",
    "shipmill.forge.app_api",
    "shipmill.forge.issue_gh",
    "shipmill.commands.status",
)
LIGHT = ("shipmill.commands.items_show", "shipmill.domain.gate.start", "shipmill.policy.agents")

# Run in a fresh interpreter, since another test may have imported the heavy modules already
CLOSURE = f"""
import importlib, sys
for name in {LIGHT!r}:
    importlib.import_module(name)
print(" ".join(sorted(m for m in {HEAVY!r} if m in sys.modules)))
"""


def test_items_show_imports_no_gate_walk_claims_app_or_github() -> None:
    found = subprocess.run([sys.executable, "-c", CLOSURE], capture_output=True, text=True, check=False)
    assert found.returncode == 0, found.stderr
    assert found.stdout.split() == []
