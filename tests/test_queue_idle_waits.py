"""#1981: an item the gate marked idle whose hand records the item its newest waits-on marker
by the bot names (handed.json's waits, D-111) waits on that item, in `queue` and in `status
--item` alike, and through it on whoever holds that item; only an idle hand with no such marker
reads "wrote nothing" """

import json
import subprocess
from pathlib import Path

import pytest

from shipmill.autonomy import Autonomy, AutonomyPolicy
from shipmill.cli import main
from shipmill.model import Holder, Item, ItemRef
from shipmill.queue import items
from shipmill.status import Facts, Issue, Pull, Row
from tests.test_status_item import NONE
from tests.test_status_picture import REPO, VERSION_JSON, facts, host, repo_with_release
from tests.test_status_summary import SummaryFake, configured
from tests.triage_out import answer_triage_out

WROTE_NOTHING = "the gate handed it to a session that wrote nothing on it; it waits for a change"
IDLE = "idle since 2026-11-26 10:00 UTC (5 d ago): session s1"
# watch_state.py's GATE_IDLE detail for a hand with waits (S-092-14), and for one without
WAITS = f"{IDLE} wrote nothing on it; waits on"
HELD = f"{WAITS} {REPO}#1664"
NOTHING = f"{IDLE} wrote nothing on it; waits for a change"

# The four items of #1981: #1666 (stacked on #1664, which waits on needs-decision) carries the
# bot's waits-on marker; #1902 is held on #1888 in prose only; #1534's pull request is #1666;
# #1536 waits on #1534 and #1535, whose pull request #1665 waits on needs-decision
ROWS = [
    Row("PRS_OPEN", REPO, "#1902 #1666 #1665 #1664", False),
    Row("NEEDS_DECISION", REPO, "#1665 #1664", False),
    Row("GATE_IDLE", "PRS_OPEN #1666", HELD, False),
    Row("GATE_IDLE", "PRS_OPEN #1902", NOTHING, False),
]
ISSUES = [
    Issue(1534, "IN_PROGRESS", note="#1666:open"),
    Issue(1535, "IN_PROGRESS", note="#1665:open"),
    Issue(1536, "BLOCKED", note=f"waits on {REPO}#1534:open, {REPO}#1535:open"),
    Issue(1888, "NEEDS_DECISION"),
]
ACT = AutonomyPolicy(land=Autonomy.ACT)  # no land-propose condition beside the reading
PULLS = [Pull(n, False, "CLEAN", "main") for n in (1664, 1665, 1666, 1902)]


def records(found: Facts) -> dict[int, Item]:
    return items(found, lambda _: NONE, None)


def picture(*rows: Row) -> Facts:
    return facts(*ROWS, *rows, issues=ISSUES, pulls=PULLS, autonomy=ACT)


def test_an_idle_pull_request_with_a_marker_waits_on_its_item_and_who_holds_it() -> None:
    got = records(picture())[1666]
    reasons = [c.reason for c in got.conditions]
    assert WROTE_NOTHING not in reasons
    assert f"waits on {REPO}#1664, as the agent's hold on it says" in reasons
    assert ItemRef(REPO, 1664) in got.waits_on
    assert (got.holder, got.via) == (Holder.MAINTAINER, 1664)
    assert got.why == "waits on the answer to its needs-decision question"


def test_the_items_that_count_with_it_wait_on_the_maintainer_too() -> None:
    got = records(picture())
    assert (got[1534].holder, got[1534].via) == (Holder.MAINTAINER, 1666)
    assert got[1536].holder is Holder.MAINTAINER
    assert all(got[n].holder is not Holder.ATTENTION for n in (1534, 1536, 1666))


def test_an_idle_hand_with_no_marker_still_wrote_nothing() -> None:
    got = records(picture())[1902]
    assert (got.holder, got.why) == (Holder.ATTENTION, WROTE_NOTHING)
    assert got.waits_on == ()


def test_a_marker_naming_an_item_no_longer_open_holds_nothing() -> None:
    closed = Row("GATE_IDLE", "PRS_OPEN #1902", f"{WAITS} {REPO}#7", False)
    rows = [r for r in ROWS if r.subject != "PRS_OPEN #1902"]
    got = records(facts(*rows, closed, issues=ISSUES, pulls=PULLS, autonomy=ACT))[1902]
    assert (got.holder, got.why) == (Holder.ATTENTION, WROTE_NOTHING)


def test_a_marker_naming_another_repos_item_waits_elsewhere() -> None:
    other = Row("GATE_IDLE", "PRS_OPEN #1902", f"{WAITS} other/lib#2", False)
    rows = [r for r in ROWS if r.subject != "PRS_OPEN #1902"]
    got = records(facts(*rows, other, issues=ISSUES, pulls=PULLS, autonomy=ACT))[1902]
    assert got.holder is Holder.ELSEWHERE and got.waits_on == (ItemRef("other/lib", 2),)


def test_a_hand_handed_again_after_idle_days_still_waits_on_its_item() -> None:
    # S-092-14: a hand with wake reads `session <id>, handed it after <n> d idle, wrote nothing
    # on it; waits on <owner/repo>#<N>`, which still names the item it waits on
    woken = Row(
        "GATE_IDLE",
        "PRS_OPEN #1902",
        "idle since 2026-11-26 10:00 UTC (5 d ago): session s1, handed it after 3 d idle, wrote nothing on it;"
        " waits on other/lib#2",
        False,
    )
    rows = [r for r in ROWS if r.subject != "PRS_OPEN #1902"]
    got = records(facts(*rows, woken, issues=ISSUES, pulls=PULLS, autonomy=ACT))[1902]
    assert got.holder is Holder.ELSEWHERE and got.waits_on == (ItemRef("other/lib", 2),)


def row_json(r: Row) -> dict[str, object]:
    return {"state": r.state, "subject": r.subject, "detail": r.detail, "agent": r.agent}


class IdleFake(SummaryFake):
    """SummaryFake's picture with the four items of #1981 and the items they wait on"""

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        answer_triage_out(self, cmd)
        if cmd[1].endswith("watch_state.py") and "--host" not in cmd:
            self.seen.append(cmd)
            rows = [*(row_json(r) for r in ROWS), VERSION_JSON]
            return subprocess.CompletedProcess(cmd, 0, "".join(json.dumps(r) + "\n" for r in rows), "")
        if cmd[1].endswith("triage_state.py"):
            self.seen.append(cmd)
            lines = [{"number": i.number, "state": i.state, "title": "t", "note": i.note} for i in ISSUES]
            return subprocess.CompletedProcess(cmd, 0, "".join(json.dumps(line) + "\n" for line in lines), "")
        if cmd[:3] == ["gh", "pr", "list"]:
            self.seen.append(cmd)
            if "statusCheckRollup" in cmd[cmd.index("--json") + 1]:
                listed = [
                    {"number": p.number, "statusCheckRollup": [], "reviewDecision": "", "labels": []} for p in PULLS
                ]
            else:
                listed = [
                    {
                        "number": p.number,
                        "isDraft": False,
                        "mergeStateStatus": "CLEAN",
                        "baseRefName": "main",
                        "labels": [],
                    }
                    for p in PULLS
                ]
            return subprocess.CompletedProcess(cmd, 0, json.dumps(listed), "")
        if cmd[:3] == ["gh", "pr", "view"]:
            self.seen.append(cmd)
            return subprocess.CompletedProcess(
                cmd, 0, json.dumps({"statusCheckRollup": [], "reviewDecision": "", "labels": []}), ""
            )
        if cmd[:2] == ["gh", "api"] and cmd[2].startswith(f"repos/{REPO}/issues/"):
            self.seen.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "open\n", "")
        return super().__call__(cmd)


@pytest.mark.parametrize("number", [1666, 1902, 1534, 1536])
def test_queue_and_status_item_read_each_item_the_same(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], number: int
) -> None:
    root = configured(repo_with_release(tmp_path / "repo"))
    assert main(["--repo", str(root), "queue", "--json"], state=IdleFake(), login=host) == 0
    queued = {i["number"]: i for i in json.loads(capsys.readouterr().out)["items"]}
    assert main(["--repo", str(root), "status", "--item", str(number), "--json"], state=IdleFake(), login=host) == 0
    item = json.loads(capsys.readouterr().out)
    assert {k: item[k] for k in queued[number] if k != "number"} == {
        k: v for k, v in queued[number].items() if k != "number"
    }
    held = {1666: "maintainer", 1902: "attention", 1534: "maintainer", 1536: "maintainer"}
    assert item["holder"] == held[number]
