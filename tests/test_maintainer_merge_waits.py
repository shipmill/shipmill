"""#2313: a pull request only the maintainer may merge (it changes docs/product.md or
.github/shipmill.toml, D-34), parked by github-pr-triage's `pr_gate.py --park` (#2341: labelled
role:maintainer and assigned the maintainer, which watch_state.py lists in PRS_PARKED as
WITH_PERSON), reads under waits on you with its merge as the clear, in `status --item`,
`status --summary`, and `queue`, even when the gate handed it to a session that wrote nothing on
it (GATE_IDLE); a pull request an agent can still move keeps reading GATE_IDLE"""

import json
import subprocess
from pathlib import Path

import pytest

from shipmill.agents import Login
from shipmill.autonomy import Autonomy, AutonomyPolicy
from shipmill.cli import main
from shipmill.item_status import Ref, explain
from shipmill.model import Holder
from shipmill.model import Holder as SummaryHolder
from shipmill.queue import items
from shipmill.status import Facts, Pull, Row
from shipmill.status_summary import split
from tests.test_queue_idle_waits import row_json
from tests.test_status_item import NONE
from tests.test_status_picture import REPO, VERSION_JSON, facts, host, repo_with_release
from tests.test_status_summary import SummaryFake, configured, run_summary
from tests.triage_out import answer_triage_out

WROTE_NOTHING = "the gate handed it to a session that wrote nothing on it; it waits for a change"
NOTHING = "idle since 2026-12-06 10:00 UTC (1 d ago): session s1 wrote nothing on it; waits for a change"
PARKED, MOVABLE = 2313, 2314  # the maintainer's merge, parked; one an agent can still move
ROWS = [
    Row("PRS_OPEN", REPO, f"#{MOVABLE}", False),
    Row("PRS_PARKED", REPO, f"WITH_PERSON #{PARKED} (@octocat)", False),
    Row("GATE_IDLE", f"PRS_OPEN #{PARKED}", NOTHING, False),
    Row("GATE_IDLE", f"PRS_OPEN #{MOVABLE}", NOTHING, False),
]
PULLS = [Pull(PARKED, False, "CLEAN", "main", maintainer=True), Pull(MOVABLE, False, "CLEAN", "main")]
ACT = AutonomyPolicy(land=Autonomy.ACT)
MERGE = f"merge it by hand once you have read it: gh pr merge {PARKED} -R {REPO} --squash"
REASON = "assigned to you: a person's pull request, parked for its merge: waits on @octocat"


def picture(*rows: Row) -> Facts:
    return facts(*rows, pulls=PULLS, autonomy=ACT, maintainer=(Login("octocat"),))


def test_2313_a_parked_maintainer_merge_waits_on_you_over_gate_idle() -> None:
    found = picture(*ROWS)
    got = explain(found, Ref(str(PARKED), PARKED, None), lambda _: NONE, None)
    assert [(c.reason, c.holder, c.clears) for c in got.conditions] == [(REASON, Holder.MAINTAINER, MERGE)]
    record = items(found, lambda _: NONE, None)[PARKED]
    assert (record.holder, record.why, record.clears) == (Holder.MAINTAINER, REASON, MERGE)
    summary = split(found, lambda _: NONE, None)
    assert PARKED in summary.pulls[SummaryHolder.MAINTAINER]


def test_2313_a_pull_request_an_agent_can_still_move_keeps_gate_idle() -> None:
    found = picture(*ROWS)
    record = items(found, lambda _: NONE, None)[MOVABLE]
    assert (record.holder, record.why) == (Holder.ATTENTION, WROTE_NOTHING)
    assert MOVABLE in split(found, lambda _: NONE, None).pulls[SummaryHolder.ATTENTION]


def test_2313_a_pull_request_parked_for_someone_else_keeps_gate_idle() -> None:
    other = [Row("PRS_PARKED", REPO, f"WITH_PERSON #{PARKED} (@ann)", False), *ROWS[2:]]
    record = items(picture(*other), lambda _: NONE, None)[PARKED]
    assert (record.holder, record.why) == (Holder.ATTENTION, WROTE_NOTHING)


class ParkedFake(SummaryFake):
    """SummaryFake's picture with the parked and the movable pull requests of #2313, the parked
    one labelled role:maintainer in the list read"""

    labels: dict[int, list[dict[str, str]]] = {PARKED: [{"name": "role:maintainer"}]}

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        answer_triage_out(self, cmd)
        if cmd[1].endswith("watch_state.py") and "--host" not in cmd:
            self.seen.append(cmd)
            rows = [*(row_json(r) for r in ROWS), VERSION_JSON]
            return subprocess.CompletedProcess(cmd, 0, "".join(json.dumps(r) + "\n" for r in rows), "")
        if cmd[1].endswith("triage_state.py"):
            self.seen.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "", "")
        if cmd[:3] == ["gh", "pr", "list"]:
            self.seen.append(cmd)
            if "statusCheckRollup" in cmd[cmd.index("--json") + 1]:
                listed: list[dict[str, object]] = [
                    {
                        "number": p.number,
                        "statusCheckRollup": [],
                        "reviewDecision": "",
                        "labels": self.labels.get(p.number, []),
                    }
                    for p in PULLS
                ]
            else:
                listed = [
                    {
                        "number": p.number,
                        "isDraft": False,
                        "mergeStateStatus": "CLEAN",
                        "baseRefName": "main",
                        "labels": self.labels.get(p.number, []),
                    }
                    for p in PULLS
                ]
            return subprocess.CompletedProcess(cmd, 0, json.dumps(listed), "")
        if cmd[:3] == ["gh", "pr", "view"]:
            self.seen.append(cmd)
            return subprocess.CompletedProcess(
                cmd, 0, json.dumps({"statusCheckRollup": [], "reviewDecision": "", "labels": []}), ""
            )
        if cmd[:2] == ["gh", "api"] and cmd[2].startswith(f"repos/{REPO}/issues/"):  # --item's own state
            self.seen.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "open\n", "")
        return super().__call__(cmd)


def test_2313_queue_status_item_and_summary_read_it_under_waits_on_you(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = configured(repo_with_release(tmp_path / "repo"))
    assert main(["--repo", str(root), "queue", "--json"], state=ParkedFake(), login=host) == 0
    queued = {i["number"]: i for i in json.loads(capsys.readouterr().out)["items"]}
    assert (queued[PARKED]["holder"], queued[PARKED]["clears"]) == ("maintainer", MERGE)
    assert (queued[MOVABLE]["holder"], queued[MOVABLE]["why"]) == ("attention", WROTE_NOTHING)
    assert main(["--repo", str(root), "status", "--item", str(PARKED), "--json"], state=ParkedFake(), login=host) == 0
    item = json.loads(capsys.readouterr().out)
    assert (item["holder"], item["why"], item["clears"]) == ("maintainer", REASON, MERGE)
    code, out, _ = run_summary(root, capsys, "--json", fake=ParkedFake())
    assert code == 0
    found = json.loads(out)["split"]
    assert found["maintainer"]["pulls"] == [PARKED]
    assert found["attention"]["pulls"] == [MOVABLE]


NO_PR_CI = (
    "no workflow under .github/workflows/ runs on pull_request, pull_request_target, or merge_group,"
    " so it gets no checks and the merge gate holds it PENDING (#1776)"
)
ADD_CI_OR_MERGE = (
    "add a workflow that runs the repo's tests, type check, or lint on pull_request (doctor's ci row),"
    f" or merge it by hand once you have read it: gh pr merge {PARKED} -R {REPO} --squash"
)


def test_2712_status_item_names_the_missing_pull_request_ci_and_both_clears(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """#2712: a pull request parked for the maintainer that ran no checks, in a checkout with no
    workflow on pull_request, says why in doctor's words and names both steps that clear it"""
    root = configured(repo_with_release(tmp_path / "repo"))
    assert main(["--repo", str(root), "status", "--item", str(PARKED)], state=ParkedFake(), login=host) == 0
    out = capsys.readouterr().out
    assert f"  why:  {REASON}\n" in out
    assert f"  why:  {NO_PR_CI}\n" in out
    assert f"        clears: the maintainer ({ADD_CI_OR_MERGE})\n" in out
    assert main(["--repo", str(root), "status", "--item", str(PARKED), "--json"], state=ParkedFake(), login=host) == 0
    item = json.loads(capsys.readouterr().out)
    found = [(c["reason"], c["clears"]) for c in item["conditions"]]
    assert (NO_PR_CI, ADD_CI_OR_MERGE) in found


@pytest.mark.parametrize("text", ["on: pull_request\n", "on:\n  merge_group:\n"])
def test_2712_status_item_names_no_missing_ci_in_a_checkout_that_runs_pr_ci(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str
) -> None:
    root = configured(repo_with_release(tmp_path / "repo"))
    (root / ".github" / "workflows").mkdir()
    (root / ".github" / "workflows" / "ci.yml").write_text(text, encoding="utf-8")
    assert main(["--repo", str(root), "status", "--item", str(PARKED)], state=ParkedFake(), login=host) == 0
    out = capsys.readouterr().out
    assert f"  why:  {REASON}\n" in out
    assert "no workflow under" not in out


def test_2712_queue_and_summary_read_no_workflow() -> None:
    """S-094-10: only status --item reads the workflows; queue's and the summary's explanation of
    the same parked pull request, with no reach, names no missing CI"""
    found = picture(*ROWS)
    got = explain(found, Ref(str(PARKED), PARKED, None), lambda _: NONE, None)
    assert [c.reason for c in got.conditions] == [REASON]


class OtherRoleFake(ParkedFake):
    """ParkedFake with the parked pull request labelled another role, not role:maintainer"""

    labels = {PARKED: [{"name": "role:security"}]}


def test_2313_a_pull_request_of_another_role_assigned_to_you_keeps_gate_idle(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D-153 moves only a pull request labelled role:maintainer (or human, which counts as it):
    one of another role keeps S-091-5's GATE_IDLE, though watch_state.py lists both as WITH_PERSON"""
    root = configured(repo_with_release(tmp_path / "repo"))
    assert main(["--repo", str(root), "queue", "--json"], state=OtherRoleFake(), login=host) == 0
    queued = {i["number"]: i for i in json.loads(capsys.readouterr().out)["items"]}
    assert (queued[PARKED]["holder"], queued[PARKED]["why"]) == ("attention", WROTE_NOTHING)
