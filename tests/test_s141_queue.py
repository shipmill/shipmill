"""Spec 141, section 2 (#2851): a dry run's walk writes nothing in the state directory and reads
the snapshot its own tier read patched; and #2407's evidence reads handed on the agent in the
listing (S-141-13). `shipmill queue` and `status --item`, which ran and read it, were dropped in
#3048 (see D-205); `gate owner/name --dry-run --walk` runs it now"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.gate.gate_records import End, Hand
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.listing import GateVerdict, Verdicts
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.gate import state_dir, watch_state
from shipmill.host.git import Git
from shipmill.roles import resolve
from shipmill.store.gate_snapshot import SNAPSHOT
from shipmill.store.tick_reads import KNOWN
from shipmill.views.gate import lines

from .test_gate import NOW
from .test_gate import checkout as checkout
from .test_gate_not_taken import FLAGS, OBSERVING, SUMMARY, WAITING, keep, reading, readings
from .test_gate_walk import PRS, Source, tick
from .test_s141_listing import AT, RETRY, SHA, listed, pull, walked

REPO = "romamo/demo"


# -- S-141-8


def test_s141_8_a_dry_runs_tier_reads_write_nothing_in_the_state_directory(checkout: Git) -> None:
    state = state_dir(checkout)
    state.mkdir(parents=True)
    kept = json.dumps({"flags": [], "triage": {}})
    (state / SNAPSHOT).write_text(kept, encoding="utf-8")
    seen: list[list[str]] = []

    from shipmill.domain.gate.change_check import Changes
    from shipmill.domain.gate.watch_row import GateRead
    from shipmill.reconcile.state_read import StateRead

    def run(cmd: list[str], env: Mapping[str, str] | None, known: Mapping[str, object]) -> GateRead:
        seen.append(cmd)
        patched = Path(cmd[cmd.index("--patch") + 1])
        patched.write_text(json.dumps({"flags": [], "triage": {"7": {"number": 7}}}), encoding="utf-8")
        return GateRead([], "")

    read = watch_state(REPO, checkout.root, StateRead(), state, NOW, reader=run, dry_run=True)
    read.tier(6, Changes("sig", ()))
    assert sorted(p.name for p in state.iterdir()) == [SNAPSHOT]  # no known.json
    assert (state / SNAPSHOT).read_text(encoding="utf-8") == kept  # its snapshot untouched
    patched = read.snapshot_at() / SNAPSHOT
    assert str(patched) == seen[0][seen[0].index("--patch") + 1] and not patched.is_relative_to(state)
    assert json.loads(patched.read_text(encoding="utf-8"))["triage"] == {"7": {"number": 7}}  # what the listing reads
    assert (read.snapshot_at() / KNOWN).is_file()
    real = watch_state(REPO, checkout.root, StateRead(), state, NOW, reader=run)
    real.tier(6, Changes("sig", ()))
    assert real.snapshot_at() == state and (state / KNOWN).is_file()  # a real tick's, as before


# -- review of #2854: a dry run's not_taken from its scratch


@dataclass
class Scratched(Source):
    """A state read whose tier 6 read patched a snapshot in a scratch folder, as a dry run's does"""

    folder: Path = Path()

    def snapshot_at(self) -> Path:
        return self.folder


def test_s141_8_a_dry_runs_not_taken_reads_the_snapshot_its_walk_patched(checkout: Git, tmp_path: Path) -> None:
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    keep(checkout, readings(reading(30, "BLOCKED")), NOW)  # the last real tick's, stale
    fresh = {"flags": FLAGS, "triage": WAITING, "read": NOW.isoformat()}
    (scratch / SNAPSHOT).write_text(json.dumps(fresh), encoding="utf-8")
    decision = tick(checkout, Scratched({3: [PRS]}, folder=scratch), agents=OBSERVING, roles=resolve, dry_run=True)
    assert decision.reason.endswith(SUMMARY)  # the stale snapshot would read #30 alone
    assert decision.not_taken is not None and [w.number for w in decision.not_taken.issues] == [12, 15, 20, 21]


# -- S-141-13


def test_s141_13_2407s_evidence_reads_handed_on_the_agent_in_the_listing(tmp_path: Path) -> None:
    """#2407's evidence on pull request #9: answered, its label off, the hand ended ok at 09:12,
    and its verdict blocked by an open incident and a head behind origin/main"""
    verdict = (
        f"#9 BLOCKED head={SHA}",
        "  refused: an open incident on production's latest deploy: #31",
        "  behind: origin/main moved 2 commits past the head",
    )
    source = Source({3: [Finding("PRS_OPEN", REPO, "#9", False, ((9, SHA),), None)]}, pulls={9: pull()})
    handed = {"PRS_OPEN #9": Hand(GateSession("s1"), AT, ended=End.OK)}
    found = listed(walked(tmp_path / "state", source, handed), {}, Verdicts({9: GateVerdict("BLOCKED", SHA, verdict)}))
    printed = json.loads(json.dumps(found.record()))
    record = next(i for i in printed["items"] if i["number"] == 9)
    assert (record["walk"], record["holder"], record["until"]) == ("handed", "agent", (AT + RETRY).isoformat())
    text = lines(found, "holder")  # the walk's text
    agent, you = text.index("  agent takes it"), text.index("  waits on you: none")
    at9 = next(i for i, line in enumerate(text) if line.startswith("    #9 pull handed: "))
    assert at9 > agent and you < agent  # under agent takes it; waits on you lists nothing
    shown = "\n".join(text[at9 : at9 + 4])
    assert "an open incident on production's latest deploy: #31" in shown and "behind: origin/main moved" in shown
