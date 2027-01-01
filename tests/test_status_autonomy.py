"""Spec 040: `shipmill status` reads the open pull requests by [autonomy] land, as committed at origin/HEAD"""

import json
import subprocess
from pathlib import Path

import pytest

from shipmill.commands.status import Config, config_at, read_pulls
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.status_report import On, Report, StatusVerdict, TakenBy, WorkKind
from shipmill.domain.items.item import MergeState
from shipmill.ops.status_report import Pull, Row, report
from shipmill.policy.autonomy import Autonomy, AutonomyPolicy
from tests.status_said import steps
from tests.test_s169_status import NEEDED, Reads, checkout, shipmill
from tests.test_s169_status import host as new_host
from tests.test_status_picture import (
    NO_PRS,
    OBSERVE,
    REPO,
    URL,
    facts,
    gate,
)

HOLD = Row("HOLD", "#3", "freeze; opened by @a", False, fix=f"gh issue close 3 -R {REPO}")
OPEN = Row("PRS_OPEN", REPO, "#408 #409", False, named=(408, 409))
# #409, labelled shipmill-ready and reviewed (#2857)
PARKED = Row("PRS_PARKED", REPO, "TO_MERGE #409", False, to_merge=(409,))


def test_s040_10_status_reads_the_autonomy_committed_at_origin_head(tmp_path: Path) -> None:
    """Spec 169 slice 20, #3237: the settings policy.load reads at origin/HEAD, [autonomy] alone setting a
    level (R-9); a level it doesn't know is refused, naming the key"""
    root = checkout(tmp_path / "none")
    assert config_at(root) == Config(None, None)  # no config: every default
    text = f'{NEEDED}[agents]\nprompt = "merge when green"\n[autonomy]\nland = "observe"\n'
    root = checkout(tmp_path / "set", config=text)
    settings = config_at(root).settings
    assert settings is not None
    assert settings.autonomy.land is Autonomy.OBSERVE
    root = checkout(tmp_path / "bad", config=f'{NEEDED}[autonomy]\nland = "merge"\n')
    with pytest.raises(ShipmillError, match="land"):
        config_at(root)


@pytest.mark.parametrize(
    "toml",
    [
        '[autonomy]\ndeploy.production = "act"\n',
        '[autonomy]\ndeploy.production = "act"\n[environments]\nproduction = 1\n',
        'environments = "production"\n',
    ],
)
def test_s040_10_status_refuses_environments_shipmill_autonomy_refuses(tmp_path: Path, toml: str) -> None:
    """Refused with exit 2 before any read, as `policy.load` refuses them for `autonomy` too"""
    root = checkout(tmp_path / "repo", config=NEEDED + toml)
    reads = Reads()
    for shown in (["--json"], ["--text"]):
        assert shipmill(new_host(tmp_path, reads), "--repo", str(root), "status", *shown).code == 2
    assert reads.asked == [] and reads.gh == []


def pull(number: int, ready: bool = False) -> Pull:
    return Pull(number, False, MergeState.CLEAN, "main", ready=ready)


def to_land(found: Report) -> list[str]:
    assert all(work.kind is WorkKind.LAND for work in found.next.items)
    return [str(work.ref) for work in found.next.items]


def to_merge(number: int) -> tuple[str, str, str]:
    return "merge", f"{REPO}#{number}", f"merge it once you have read it: {URL}/pull/{number}"


def test_s040_11_under_observe_open_pull_requests_wait_on_you_with_the_land_fix() -> None:
    done = report(facts(OPEN, pulls=[pull(409), pull(408)], autonomy=OBSERVE))
    assert done.verdict is StatusVerdict.WAITS_ON_YOU
    fix = f'set land = "propose" or "act" in [autonomy], or land it by hand: /shipmill:github-pr-triage {REPO}'
    assert steps(done) == [("merge", f"{REPO}#408", fix), ("merge", f"{REPO}#409", fix)]
    assert to_land(done) == []


def test_s040_11_under_propose_the_ready_ones_wait_on_you_to_merge_and_the_rest_are_the_gates() -> None:
    pulls = [pull(409, ready=True), pull(408)]
    # the watch's rows (#2857)
    done = report(facts(Row("PRS_OPEN", REPO, "#408", False, named=(408,)), PARKED, pulls=pulls))
    assert done.verdict is StatusVerdict.WAITS_ON_YOU
    assert steps(done) == [to_merge(409)] and to_land(done) == [f"{REPO}#408"]
    # none labelled: all the gate's work, and a repo without the label reads the same
    plain = report(facts(OPEN, pulls=[pull(409), pull(408)]))
    assert (plain.verdict, steps(plain)) == (StatusVerdict.READY, [])
    assert to_land(plain) == [f"{REPO}#408", f"{REPO}#409"]
    assert {work.taken_by for work in plain.next.items} == {TakenBy.GATE}
    # [agents] prs no longer decides it
    assert report(facts(OPEN, pulls=[pull(409), pull(408)], gate=gate(agents=NO_PRS))) == plain


def test_s061_11_status_reads_watch_states_to_merge_part_as_before() -> None:
    # watch_state.py now lists the ready one in PRS_PARKED as TO_MERGE, not in PRS_OPEN
    said = "WITH_PERSON #160 (@romamo); TO_MERGE #409"
    parked = Row("PRS_PARKED", REPO, said, False, people=((160, ("@romamo",)),), to_merge=(409,))
    pulls = [pull(409, ready=True), pull(408), pull(160)]
    done = report(facts(Row("PRS_OPEN", REPO, "#408", False, named=(408,)), parked, pulls=pulls))
    assert done.verdict is StatusVerdict.WAITS_ON_YOU
    assert steps(done) == [to_merge(409)] and to_land(done) == [f"{REPO}#408"]
    assert [(w.ref.number, w.on, w.waits_for) for w in done.waits_on_others.items] == [(160, On.PERSON, "@romamo")]
    # the ready one alone: still yours to merge, with nothing to land
    alone = report(facts(PARKED, pulls=pulls[:1]))
    assert steps(alone) == [to_merge(409)] and to_land(alone) == []
    # #3818: the row's to_merge, never its detail: one in another form no longer stops the report
    other = report(facts(Row("PRS_PARKED", REPO, "TO_MERGE", False, to_merge=(409,)), pulls=pulls[:1]))
    assert other == alone


def test_s040_11_under_act_every_open_pull_request_is_the_gates_work() -> None:
    pulls = [pull(409, ready=True), pull(408)]
    act = AutonomyPolicy(land=Autonomy.ACT)
    done = report(facts(OPEN, pulls=pulls, autonomy=act, gate=gate(agents=NO_PRS)))
    assert (done.verdict, steps(done)) == (StatusVerdict.READY, [])
    assert to_land(done) == [f"{REPO}#408", f"{REPO}#409"]
    # under a hold, act lowers to propose: the ready one is yours to merge
    # the watch's rows under the hold (#2857)
    held_rows = (HOLD, Row("PRS_OPEN", REPO, "#408", False, named=(408,)), PARKED)
    held = report(facts(*held_rows, pulls=pulls, autonomy=act))
    assert steps(held) == [to_merge(409), ("lift_hold", f"{REPO}#3", f"gh issue close 3 -R {REPO}")]
    assert to_land(held) == [f"{REPO}#408"]


def test_s040_11_the_ready_label_comes_from_the_one_pull_request_read() -> None:
    seen: list[list[str]] = []

    def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        seen.append(cmd)
        out = [
            {"number": 9, "isDraft": False, "mergeStateStatus": "CLEAN", "baseRefName": "main", "labels": []},
            {
                "number": 8,
                "isDraft": False,
                "mergeStateStatus": "CLEAN",
                "baseRefName": "main",
                "labels": [{"id": "x", "name": "shipmill-ready", "description": "", "color": "0e8a16"}],
            },
        ]
        return subprocess.CompletedProcess(cmd, 0, json.dumps(out), "")

    assert [p.ready for p in read_pulls(REPO, run)] == [False, True]
    assert len(seen) == 1
