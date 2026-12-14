"""Spec 092 (#1659): what the reports say of parked work. watch_state.py's GATE_IDLE row ends
by the hand's waits and wake and the config's [agents] idle_days (S-092-14); `shipmill status
--item` says when the gate hands an idle subject again, and the day a TRIAGED issue goes back
to triage under [agents] parked_days (S-092-15); the Docs list says what the spec says (S-092-16)"""

import dataclasses
import datetime as dt
import json
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

from shipmill.cli import main
from shipmill.errors import ReleaseError
from shipmill.item_status import Ref, explain
from shipmill.model import ItemRef
from shipmill.status import Issue, Pull, Row, parse_issues, read_issues
from shipmill.walk import HANDED, Hand, Handed, Head

from .test_parked_due import ago, triaged
from .test_status_item import NONE, Fake
from .test_status_picture import REPO, facts, host, repo_with_release
from .test_status_summary import configured
from .test_triage_state import run_script
from .test_watch_gate_idle import NOW, ROOT, ws

__all__ = ["ws"]  # the fixture, imported for the tests below

UTC = dt.UTC
AT = dt.datetime(2026, 11, 10, 9, 30, tzinfo=UTC)  # 3 d 4 h 35 min before NOW
SPEC_061 = "idle since 2026-11-10 09:30 UTC (3 d ago): session s1 wrote nothing on it; waits for a change"


def hands(path: Path) -> Path:
    """Four idle hands the gate's own writer saves: one with waits, one with wake, one with both,
    and one with neither, which will be due"""
    Handed(
        {
            "ISSUES NEW #5": Hand("s1", AT, idle=True, waits=ItemRef("o/lib", 12)),
            "ISSUES NEW #6": Hand("s1", AT, idle=True, wake=True),
            "ISSUES NEW #7": Hand("s1", AT, idle=True, waits=ItemRef("o/r", 3), wake=True),
            "PRS_OPEN #8": Hand("s1", AT, Head("a" * 40, None), idle=True),
        }
    ).save(path)
    return path


def details(ws: ModuleType, path: Path, idle_days: int) -> dict[str, str]:
    return {r.subject: r.detail for r in ws.idle_rows(path, NOW, idle_days)}


def test_s092_14_the_gate_idle_rows_three_endings(ws: ModuleType, tmp_path: Path) -> None:
    found = details(ws, hands(tmp_path / HANDED), 3)
    since = "idle since 2026-11-10 09:30 UTC (3 d ago): "
    assert found == {
        "ISSUES NEW #5": since + "session s1 wrote nothing on it; waits on o/lib#12",
        "ISSUES NEW #6": since + "session s1, handed it after 3 d idle, wrote nothing on it; waits for a change",
        "ISSUES NEW #7": since + "session s1, handed it after 3 d idle, wrote nothing on it; waits on o/r#3",
        "PRS_OPEN #8": since + "session s1 wrote nothing on it; waits for a change, or is handed again"
        " 2026-11-13 09:30 UTC to name what it waits on",
    }


def test_s092_14_the_time_it_is_handed_again_is_idle_days_after_the_hand_in_utc(ws: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / HANDED
    at = dt.datetime(2026, 11, 12, 23, 10, tzinfo=dt.timezone(dt.timedelta(hours=-5)))  # 2026-11-13 04:10 UTC
    Handed({"ISSUES NEW #5": Hand("s1", at, idle=True)}).save(path)
    (row,) = ws.idle_rows(path, NOW, 7)
    assert row.detail.endswith("; waits for a change, or is handed again 2026-11-20 04:10 UTC to name what it waits on")


def test_s092_14_with_idle_days_0_and_no_waits_the_row_reads_as_s061_20_says(ws: ModuleType, tmp_path: Path) -> None:
    found = details(ws, hands(tmp_path / HANDED), 0)
    assert found["PRS_OPEN #8"] == SPEC_061
    assert found["ISSUES NEW #6"] == SPEC_061  # a hand with wake, under idle_days 0, too
    assert found["ISSUES NEW #5"] == SPEC_061.replace("waits for a change", "waits on o/lib#12")


def agents(tmp_path: Path, extra: str) -> Path:
    (tmp_path / ".github").mkdir(parents=True, exist_ok=True)
    (tmp_path / ".github" / "shipmill.toml").write_text(
        f'mode = "off"\n\n[agents]\nprompt = "/shipmill:github-issue-triage {{repo}}"\n{extra}', encoding="utf-8"
    )
    return tmp_path


def test_s092_14_the_watch_reads_agents_idle_days(ws: ModuleType, tmp_path: Path) -> None:
    assert ws.idle_days(tmp_path) == 0  # no config: no gate
    assert ws.idle_days(agents(tmp_path / "default", "")) == 3
    assert ws.idle_days(agents(tmp_path / "set", "idle_days = 5\n")) == 5
    for bad in ("idle_days = 91\n", "idle_days = -1\n", 'idle_days = "3"\n'):
        with pytest.raises(ws.Refused, match=r"\[agents\] idle_days must be an integer from 0 to 90"):
            ws.idle_days(agents(tmp_path / "bad", bad))


# -- S-092-15: shipmill status --item


def idle_facts(detail: str) -> list[str]:
    rows = [Row("PRS_OPEN", REPO, "#8", False), Row("GATE_IDLE", "PRS_OPEN #8", detail, False)]
    found = facts(*rows, pulls=[Pull(8, False, "CLEAN", "main")])
    return [c.reason for c in explain(found, Ref("8", 8, None), lambda _: NONE, None).conditions]


def test_s092_15_status_item_says_when_the_gate_hands_an_idle_subject_again() -> None:
    due = SPEC_061 + ", or is handed again 2026-11-13 09:30 UTC to name what it waits on"
    assert idle_facts(due)[-1] == (
        "the gate handed it to a session that wrote nothing on it; it waits for a change, or the gate hands it"
        " again 2026-11-13 09:30 UTC to name what it waits on"
    )
    # a hand with wake, or under idle_days 0: no time is coming
    woke = "idle since 2026-11-10 09:30 UTC (3 d ago): session s1, handed it after 3 d idle, wrote nothing on it;"
    for detail in (SPEC_061, woke + " waits for a change"):
        assert (
            idle_facts(detail)[-1] == "the gate handed it to a session that wrote nothing on it; it waits for a change"
        )


def test_s092_15_a_triaged_issue_under_parked_days_says_the_day_it_goes_back_to_triage() -> None:
    back = dt.date(2026, 11, 20)
    found = facts(issues=[Issue(3, "TRIAGED", parked=back), Issue(4, "TRIAGED", verdict="clarify", parked=back)])
    reasons = {
        n: [c.reason for c in explain(found, Ref(str(n), n, None), lambda _: NONE, None).conditions] for n in (3, 4)
    }
    assert reasons[3] == ["triaged with nothing pending; it goes back to triage on 2026-11-20"]
    assert reasons[4] == ["triaged as clarify: waits on the reporter's answer; it goes back to triage on 2026-11-20"]
    plain = dataclasses.replace(found, issues=[Issue(3, "TRIAGED")])  # parked_days 0: as today
    assert [c.reason for c in explain(plain, Ref("3", 3, None), lambda _: NONE, None).conditions] == [
        "triaged with nothing pending"
    ]


def test_s092_15_triage_state_prints_the_day_a_triaged_line_goes_back(tmp_path: Path) -> None:
    updated = dt.datetime.now(UTC) - dt.timedelta(days=1)
    item = triaged(updated.strftime("%Y-%m-%dT%H:%M:%SZ"))
    proc = run_script(tmp_path, [item], "--parked-days", "7")
    assert proc.returncode == 0, proc.stderr
    (line,) = map(json.loads, proc.stdout.splitlines())
    assert (line["state"], line["parked"]) == ("TRIAGED", (updated + dt.timedelta(days=7)).date().isoformat())
    for flags in ((), ("--parked-days", "0")):  # no parked_days: no date
        assert "parked" not in json.loads(run_script(tmp_path, [item], *flags).stdout)
    proposal = triaged(ago(1), ("opportunity",))  # one parked_due keeps TRIAGED: no date either
    assert "parked" not in json.loads(run_script(tmp_path, [proposal], "--parked-days", "7").stdout)


def test_s092_15_a_parked_triage_state_doesnt_write_is_refused() -> None:
    line = {"number": 3, "state": "TRIAGED", "title": "t", "note": "", "parked": "2026-11-20"}
    assert parse_issues(json.dumps(line))[0].parked == dt.date(2026, 11, 20)
    for bad in ({**line, "parked": "soon"}, {**line, "parked": "2026-13-40"}, {**line, "state": "NEW"}):
        with pytest.raises(ReleaseError, match="a parked it doesn't write"):
            parse_issues(json.dumps(bad))


def test_s092_15_the_triage_read_passes_parked_days_when_not_0() -> None:
    seen: list[list[str]] = []

    def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    read_issues(REPO, run, None, (), 7)
    read_issues(REPO, run, None)
    assert seen[0][-2:] == ["--parked-days", "7"] and "--parked-days" not in seen[1]


class ParkedFake(Fake):
    """Fake's picture, whose triage read answers #4 TRIAGED with nothing pending and, given
    --parked-days, the day it goes back"""

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if cmd[1].endswith("triage_state.py"):
            self.seen.append(cmd)
            line = {"number": 4, "state": "TRIAGED", "title": "t", "note": ""}
            line |= {"parked": "2026-11-27"} if "--parked-days" in cmd else {}
            return subprocess.CompletedProcess(cmd, 0, json.dumps(line) + "\n", "")
        return super().__call__(cmd)


def test_s092_15_status_item_reads_agents_parked_days(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = configured(repo_with_release(tmp_path / "repo"))
    fake = ParkedFake()
    # #2789: --json reads the issues itself, before watch_state.py; the text form takes them from
    # watch_state.py's own triage read, which reads [agents] parked_days as its own config
    assert main(["--repo", str(root), "status", "--item", "4", "--json"], state=fake, login=host) == 0
    assert "it goes back to triage on 2026-11-27" in capsys.readouterr().out
    (triage,) = [c for c in fake.seen if c[1].endswith("triage_state.py")]
    at = triage.index("--parked-days")
    assert triage[at + 1] == "7"  # the default, with an [agents] table


# -- S-092-16: the Docs list


def folded(*parts: str) -> str:
    return " ".join((ROOT.joinpath(*parts)).read_text(encoding="utf-8").split())


def test_s092_16_the_docs_say_what_spec_092s_docs_list_says(ws: ModuleType) -> None:
    for path in (("skills", "shipmill-setup", "SKILL.md"), ("docs", "install.md")):
        text = folded(*path)
        assert "`idle_days` (default 3" in text and "`parked_days` (default 7" in text, path
        assert "0 never" in text, path
    watch = folded("skills", "github-ship-watch", "SKILL.md")
    assert "waits on <owner/repo>#<N>" in watch
    assert "or is handed again <YYYY-MM-DD HH:MM> UTC to name what it waits on" in watch
    assert "handed it after <n> d idle, wrote nothing on it; waits for a change" in watch
    assert ws.__doc__ is not None
    help_text = " ".join(ws.__doc__.split())
    assert "or is handed again <YYYY-MM-DD HH:MM> UTC to name what it waits on" in help_text
    assert "handed it after <n> d idle, wrote nothing on it; waits for a change" in help_text
    triage = ("skills", "github-issue-triage")
    for parked in ((*triage, "SKILL.md"), (*triage, "references", "triage-rubric.md")):
        assert "PARKED_DUE" in folded(*parked), parked
    assert "PARKED_DUE" in folded("src", "shipmill", "state", "triage.py")  # triage_state.py's logic (S-148-5)
    for due in ((*triage, "references", "needs-decision.md"), ("skills", "github-pr-triage", "SKILL.md")):
        text = folded(*due)
        assert "idle_days" in text and "waits-on marker" in text and "needs-decision question" in text, due
        assert "one step that clears it" in text, due
    for spec in ("061-gate-starts-on-change.md", "089-gate-wait-by-cause.md"):
        text = folded("docs", "specs", spec)
        assert "Spec 092 reads the waited item in the change check" in text, spec
        assert "hands an idle subject that names nothing once after `idle_days`" in text, spec
