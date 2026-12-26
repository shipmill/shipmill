"""#3178: `items show` reads the gate's state files and a triage line without importing the gate,
the walk, the claims, the App or GitHub's client: a fresh interpreter that imports items_show,
start and agents loads none of them, and the moved names keep their old homes"""

import subprocess
import sys

HEAVY = ("shipmill.gate", "shipmill.walk", "shipmill.ops.claim", "shipmill.app", "shipmill.github", "shipmill.status")
LIGHT = ("shipmill.commands.items_show", "shipmill.domain.gate.start", "shipmill.agents")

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


def test_the_moved_names_keep_their_old_homes() -> None:
    """The gate, the walk and the status report's readers keep their names, the same objects"""
    from shipmill import gate, status, walk
    from shipmill.domain.gate import gate_records as records  # spec 173 slice 9: gate_files.py is gone
    from shipmill.domain.gate import triage_line  # spec 169 slice 20: the triage line's one home
    from shipmill.store import gate_records as codec

    for name in ("SUBJECT_KEY", "End", "Hand", "Head", "WaitedItem"):
        assert getattr(walk, name) is getattr(records, name)
    for name in ("HANDED", "ITEMS", "NEXT", "hand_of", "malformed"):
        assert getattr(walk, name) is getattr(codec, name)
    for name in ("TICK", "TICK_KEYS", "items_of"):
        assert getattr(gate, name) is getattr(codec, name)
    assert status.Issue is triage_line.TriageIssue
