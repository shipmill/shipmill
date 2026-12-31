"""Spec 040: `shipmill status` shows every stage's level, and reads the open pull requests by
[autonomy] land"""

import json
import subprocess
from pathlib import Path

import pytest

from shipmill.commands.status import Config, Pull, Row, config_at, read_pulls, report
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.item import MergeState
from shipmill.ops.host_checks import Verdict
from shipmill.policy.autonomy import Autonomy, AutonomyPolicy, EnvironmentName
from tests.test_s169_status import NEEDED, VERSION, Reads, checkout, shipmill
from tests.test_s169_status import host as new_host
from tests.test_status_picture import (
    AGENTS,
    AUTONOMY,
    NO_PRS,
    OBSERVE,
    REPO,
    URL,
    facts,
    gate,
    lines,
)

FIX = "                 fix: "
HOLD = Row("HOLD", "#3", "freeze; opened by @a", False, fix=f"gh issue close 3 -R {REPO}")
OPEN = Row("PRS_OPEN", REPO, "#408 #409", False, named=(408, 409))
# #409, labelled shipmill-ready and reviewed (#2857)
PARKED = Row("PRS_PARKED", REPO, "TO_MERGE #409", False, to_merge=(409,))
MERGE = (
    'merge each pull request named once you have read it, or set land = "act" in [autonomy] in .github/shipmill.toml'
)


def autonomy_line(found: list[str]) -> int:
    (at,) = [i for i, line in enumerate(found) if line.startswith("  autonomy ")]
    return at


def test_s040_10_the_autonomy_line_follows_the_work_lines_with_every_stage() -> None:
    """#3943: after the work lines and the now and last lines"""
    text = lines(facts())
    at = autonomy_line(text)
    assert text[1].startswith("  repo ") and text[at - 1].startswith("  last ")
    assert text[at] == AUTONOMY
    deploy = AutonomyPolicy(
        triage=Autonomy.PROPOSE, deploy={EnvironmentName("production"): Autonomy.PROPOSE}, explicit=frozenset()
    )
    shown = lines(facts(autonomy=deploy, environments=(EnvironmentName("staging"),)))
    at = autonomy_line(shown)
    assert shown[at] == (
        "  autonomy       triage propose · fix act · land propose · release act · deploy.production propose"
        " · deploy.staging act · rollback act · intake propose · upgrade propose · revert observe"
    )
    assert not shown[at + 1].startswith(FIX)


def test_s040_10_a_held_stage_says_so_and_the_hold_line_keeps_its_fix() -> None:
    text = lines(facts(HOLD))
    assert text[autonomy_line(text)] == (
        "  autonomy       triage propose (held) · fix propose (held) · land propose · release propose (held)"
        " · rollback propose (held) · intake propose · upgrade propose · revert observe"
    )
    at = text.index(f"  hold           #3 {URL}/issues/3")
    assert text[at + 1] == f"{FIX}gh issue close 3 -R {REPO}"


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


def test_s040_10_json_carries_every_stage_under_the_hold_its_rows_show(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", config=f'{NEEDED}[agents]\nprompt = "/t"\n[autonomy]\nland = "act"\n')
    held = {"state": "HOLD", "subject": "#3", "detail": "freeze", "agent": False, "fix": "gh issue close 3"}
    reads = Reads((held, VERSION))
    answer = shipmill(new_host(tmp_path, reads), "--repo", str(root), "status", "--json").answer
    assert answer["rows"][0]["state"] == "HOLD"
    stages = {s["stage"]: s for s in answer["autonomy"]}
    assert list(stages) == ["triage", "fix", "land", "release", "rollback", "intake", "upgrade", "revert"]
    assert stages["land"] == {"stage": "land", "configured": "act", "effective": "propose", "source": "hold"}
    assert stages["fix"] == {"stage": "fix", "configured": "act", "effective": "propose", "source": "hold"}
    assert stages["intake"]["source"] == "default"
    assert len(reads.asked) == 3  # the hold comes from the watch's rows: no read of its own


def test_s040_11_under_observe_open_pull_requests_wait_on_you_with_the_land_fix() -> None:
    found = facts(OPEN, autonomy=OBSERVE)
    done = report(found)
    assert done.verdict is Verdict.WAITS
    fix = f'set land = "propose" or "act" in [autonomy], or land them by hand: /shipmill:github-pr-triage {REPO}'
    assert [(r.text, r.fix) for r in done.reasons] == [
        ("pull request #409 #408 wait to land: [autonomy] land is observe, so no session lands them", fix)
    ]
    text = lines(found)
    assert f"{FIX}{fix}" in text


def test_s040_11_under_propose_the_ready_ones_wait_on_you_to_merge_and_the_rest_are_the_gates() -> None:
    pulls = [Pull(409, False, MergeState.CLEAN, "main", ready=True), Pull(408, False, MergeState.CLEAN, "main")]
    found = facts(Row("PRS_OPEN", REPO, "#408", False, named=(408,)), PARKED, pulls=pulls)  # the watch's rows (#2857)
    done = report(found)
    assert done.verdict is Verdict.WAITS
    assert [(r.text, r.fix) for r in done.reasons] == [
        ("pull request #409 labelled shipmill-ready wait on you to merge", MERGE)
    ]
    text = lines(found)
    at = text.index(f"  to land        #408 {URL}/pull/408")
    assert text[at + 1 : at + 3] == [f"  to merge       #409 {URL}/pull/409", f"{FIX}{MERGE}"]
    # none labelled: all the gate's work, and a repo without the label reads the same
    plain = report(facts(OPEN, pulls=[Pull(409, False, MergeState.CLEAN, "main")]))
    assert (plain.verdict, plain.working) == (Verdict.WORKING, ["pull request #409 #408 to land"])
    # [agents] prs no longer decides it
    assert report(facts(OPEN, gate=gate(agents=NO_PRS))).verdict is Verdict.WORKING


def test_s061_11_status_reads_watch_states_to_merge_part_as_before() -> None:
    # watch_state.py now lists the ready one in PRS_PARKED as TO_MERGE, not in PRS_OPEN
    said = "WITH_PERSON #160 (@romamo); TO_MERGE #409"
    parked = Row("PRS_PARKED", REPO, said, False, people=((160, ("@romamo",)),), to_merge=(409,))
    pulls = [Pull(409, False, MergeState.CLEAN, "main", ready=True), Pull(408, False, MergeState.CLEAN, "main")]
    found = facts(Row("PRS_OPEN", REPO, "#408", False, named=(408,)), parked, pulls=pulls)
    done = report(found)
    assert done.verdict is Verdict.WAITS
    assert [(r.text, r.fix) for r in done.reasons] == [
        ("pull request #409 labelled shipmill-ready wait on you to merge", MERGE)
    ]
    text = lines(found)
    at = text.index(f"  to land        #408 {URL}/pull/408")
    assert text[at + 1 : at + 3] == [f"  to merge       #409 {URL}/pull/409", f"{FIX}{MERGE}"]
    assert f"  parked         #160 {URL}/pull/160 (@romamo)" in text
    assert not any("409" in line for line in text if "(@" in line)  # not on the parked line
    # the ready one alone: still yours to merge, with nothing to land
    alone = report(facts(PARKED, pulls=pulls[:1]))
    assert [r.text for r in alone.reasons] == ["pull request #409 labelled shipmill-ready wait on you to merge"]
    assert alone.working == []
    # #3818: the row's to_merge, never its detail: one in another form no longer stops the report
    other = report(facts(Row("PRS_PARKED", REPO, "TO_MERGE", False, to_merge=(409,)), pulls=pulls[:1]))
    assert other.reasons == alone.reasons


def test_s040_11_under_act_every_open_pull_request_is_the_gates_work() -> None:
    pulls = [Pull(409, False, MergeState.CLEAN, "main", ready=True)]
    found = facts(OPEN, pulls=pulls, autonomy=AutonomyPolicy(land=Autonomy.ACT), gate=gate(agents=NO_PRS))
    done = report(found)
    assert (done.verdict, done.reasons, done.working) == (Verdict.WORKING, [], ["pull request #409 #408 to land"])
    assert not any(line.startswith("  to merge") for line in lines(found))
    # under a hold, act lowers to propose: the ready one is yours to merge
    # the watch's rows under the hold (#2857)
    held_rows = (HOLD, Row("PRS_OPEN", REPO, "#408", False, named=(408,)), PARKED)
    held = report(facts(*held_rows, pulls=pulls, autonomy=AutonomyPolicy(land=Autonomy.ACT)))
    assert "pull request #409 labelled shipmill-ready wait on you to merge" in [r.text for r in held.reasons]
    assert "  landing        propose (held): the gate reviews and labels shipmill-ready, a person merges" in lines(
        facts(HOLD, autonomy=AutonomyPolicy(land=Autonomy.ACT), gate=gate(agents=AGENTS))
    )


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
