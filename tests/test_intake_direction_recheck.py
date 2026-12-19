"""Spec 111 in product intake: an opportunity naming an id the direction no longer lists"""

import importlib.util
import json
import os
import re
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from . import items, questions, verdicts
from .test_direction_ids_revisit import Reader, direction_text
from .test_direction_ids_revisit import run_script as run_triage
from .test_intake_state import Fake, decline, issue, read, said

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "product-intake" / "scripts" / "intake_state.py"
BOT = "shipmill-app[bot]"
CLOSED = "2026-11-20T10:00:00Z"
REASON = "Declined: it hits N-4, not a hosted service."


@pytest.fixture(scope="module")
def ist() -> ModuleType:
    spec = importlib.util.spec_from_file_location("intake_state_direction_recheck", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def serving(number: int, serves: str, member: int, *comments: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
    """An opportunity whose `Serves:` line is ``serves`` and whose evidence is #member, as product
    intake files it: its `item` pair names the goals of this repo's direction the line names (a
    product home's none) and the member (spec 160)"""
    labels = ("opportunity", *kwargs.pop("labels", ()))
    goals = [] if "/" in serves else re.findall(r"G-\d+", serves.split(";")[0])
    body = items.body(
        f"{serves}\n\n## Problem\n\nSlow.\n\n## Evidence\n\n- #{member}\n", serves=goals, evidence=[f"#{member}"]
    )
    found = issue(number, body=body, labels=labels, **kwargs)
    found["comments"]["nodes"] = list(comments)
    found.update(author={"__typename": "Bot", "login": "shipmill-app"}, authorAssociation="NONE")  # the App's (D-62)
    return found


def declined(number: int, member: int, reason: str, *comments: dict[str, Any]) -> dict[str, Any]:
    """An opportunity closed as not planned, the maintainer's reason in a comment the App's
    reading records as a decline with that reason (spec 160 section 3)"""
    found = serving(
        number,
        "Serves no goal.",
        member,
        said(reason, "2026-11-20T09:59:58Z"),
        *comments,
        state="CLOSED",
        reason="NOT_PLANNED",
        closed_at=CLOSED,
    )
    return read(found, {0: decline(reason)}, by=BOT)


def bot(body: str, at: str = "2026-11-21T10:00:00Z") -> dict[str, Any]:
    return said(f"@ana Decision needed: ...\n\n{body}\n<!-- shipmill:agent -->", at, "NONE", "shipmill-app", "Bot")


def asked(ident: str) -> str:
    """A recheck question on ident, as `shipmill decision ask --recheck` writes it"""
    return questions.question(f"the direction changed {ident}; does this still hold?", to="ana", recheck=ident)


def rechecked(ident: str, at: str = "2026-11-21T10:00:00Z") -> dict[str, Any]:
    """The App's recheck question on ident"""
    return said(asked(ident), at, "NONE", "shipmill-app", "Bot")


def recheck(
    ist: ModuleType, opened: list[dict[str, Any]], opportunities: list[dict[str, Any]], reader: Reader | None = None
) -> dict[int, tuple[str, str]]:
    """Every row's state and note after spec 111's recheck, as main reads them"""
    intake = ist.fetch(
        "o/r",
        label="opportunity",
        accepted="planned",
        marker="Triage:",
        skip=set(ist.SKIP_LABELS),
        categories=None,
        autonomy="propose",
        bot_login=BOT,
        run=Fake(opened, opportunities),
    )
    ids = ist.DirectionIds(reader or Reader(direction_text()))
    return {r.number: (r.state, r.note) for r in ist.direction_recheck(ist.rows(intake), intake, ids, BOT)}


GONE = ("GOAL_GONE", "serves G-9, which the direction no longer lists")
DROPPED = ("GOAL_GONE", "serves G-3, which the direction records as dropped")


# -- S-111-8: GOAL_GONE ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("serves", "expected"),
    [
        ("Serves: G-9.", GONE),
        ("Serves: G-3.", DROPPED),
        ("Serves: G-1, G-9.", GONE),
        ("Serves: G-3, G-9.", DROPPED),  # the first such goal, in its order
        ("Serves: G-1.", ("OPPORTUNITY_OPEN", "")),
        ("Serves: G-2.", ("OPPORTUNITY_OPEN", "")),  # met: still listed
        ("Serves: acme/home G-9.", ("OPPORTUNITY_OPEN", "")),  # a product home's goal isn't read
        ("Serves no goal; hits N-4: a hosted service.", ("OPPORTUNITY_OPEN", "")),
    ],
)
def test_s111_8_an_open_opportunity_serving_a_goal_gone_reads_goal_gone(
    ist: ModuleType, serves: str, expected: tuple[str, str]
) -> None:
    assert recheck(ist, [], [serving(10, serves, 1)])[10] == expected


def test_s111_8_accepted_and_accepted_into_read_goal_gone_and_handed_off_stands(ist: ModuleType) -> None:
    accepted = serving(11, "Serves: G-9.", 1, labels=("planned",))
    handed = serving(
        12, "Serves: G-9.", 2, said(verdicts.verdict("feature", ". Spec in #99"), CLOSED), labels=("planned",)
    )
    found = recheck(ist, [], [accepted, handed])
    assert found[11] == GONE
    assert found[12] == ("HANDED_OFF", "triage: feature")  # triage's, read REVISIT there
    # ACCEPTED_INTO, which --plans makes of an ACCEPTED one, reads GOAL_GONE too
    intake = ist.fetch(
        "o/r",
        label="opportunity",
        accepted="planned",
        marker="Triage:",
        skip=set(ist.SKIP_LABELS),
        categories=None,
        autonomy="propose",
        bot_login=BOT,
        run=Fake([], [accepted]),
    )
    rows = [replace(r, state="ACCEPTED_INTO", note="G-1") for r in ist.rows(intake)]
    ids = ist.DirectionIds(Reader(direction_text()))
    assert [(r.state, r.note) for r in ist.direction_recheck(rows, intake, ids, BOT)] == [GONE]
    assert {"GOAL_GONE", "DECLINE_RECHECK"} <= ist.ACTION


def test_s111_8_the_bot_logins_marker_settles_it_and_a_body_naming_no_gone_goal_too(ist: ModuleType) -> None:
    open_ = serving(10, "Serves: G-9.", 1, rechecked("G-9"))
    accepted = serving(11, "Serves: G-3.", 2, rechecked("G-3"), labels=("planned",))
    other = serving(13, "Serves: G-9.", 3, rechecked("G-3"))  # asked about another goal
    found = recheck(ist, [], [open_, accepted, other])
    assert found[10] == ("OPPORTUNITY_OPEN", "asked about G-9")
    assert found[11] == ("ACCEPTED", "asked about G-3")
    assert found[13] == GONE
    rewritten = serving(14, "Serves: G-1.", 4)  # the body's `Serves:` rewritten to a listed goal
    assert recheck(ist, [], [rewritten])[14] == ("OPPORTUNITY_OPEN", "")


def test_s111_8_a_legacy_recheck_line_settles_nothing(ist: ModuleType) -> None:
    # spec 160: the recheck is the needs-decision marker's recheck key; the legacy line, on a line of
    # its own or inline, is no marker
    legacy = "<!-- shipmill:direction-recheck G-9 -->"
    inline = serving(10, "Serves: G-9.", 1, bot(f"see {legacy} here"))
    assert recheck(ist, [], [inline])[10] == GONE
    own = serving(11, "Serves: G-9.", 2, bot(legacy))
    assert recheck(ist, [], [own])[11] == GONE


def test_s111_8_the_direction_is_read_once_and_only_when_an_opportunity_names_an_id(ist: ModuleType) -> None:
    reader = Reader(direction_text())
    plain = [serving(10, "Serves no goal.", 1), declined(12, 2, "Not now.")]
    assert recheck(ist, [], plain, reader) == {10: ("OPPORTUNITY_OPEN", ""), 12: ("DECLINED", "Not now.")}
    assert reader.reads == 0
    named = [serving(10, "Serves: G-9.", 1), serving(11, "Serves: G-3.", 2), declined(12, 3, REASON)]
    recheck(ist, [], named, reader)
    assert reader.reads == 1


def test_s111_8_one_product_show_serves_the_goals_and_the_recheck(ist: ModuleType) -> None:
    ran: list[list[str]] = []

    def execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        ran.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, direction_text(), "")

    read = ist.uvx_direction("shipmill==1.2.3", execute)
    assert [g.id for g in ist.uvx_goals("shipmill==1.2.3", direction=read)()] == ["G-1", "G-2", "G-3"]
    ids = ist.DirectionIds(read)
    assert ids.goal_gone("G-9") == GONE[1] and ids.non_goal_gone("N-4")
    assert ran == [["uvx", "--from", "shipmill==1.2.3", "shipmill", "product", "show", "--json", "--local"]]


@pytest.mark.parametrize(
    "printed",
    [
        "not json",
        json.dumps({"goals": [{"id": "G-1", "text": "x"}]}),  # no non_goals list
        json.dumps({"goals": [{"id": "G-1", "text": "x", "state": "paused"}], "non_goals": []}),
        json.dumps({"goals": [], "non_goals": [{"id": "G-1"}]}),
    ],
)
def test_s111_8_a_direction_out_of_shape_exits_2(ist: ModuleType, printed: str) -> None:
    with pytest.raises(SystemExit) as stop:
        recheck(ist, [], [serving(10, "Serves: G-9.", 1)], Reader(printed))
    assert stop.value.code == 2


def test_s111_8_a_failed_product_show_exits_2(ist: ModuleType) -> None:
    def execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 2, "", "shipmill: docs/product.md:3: a goal item is G-n: text\n")

    with pytest.raises(SystemExit) as stop:
        ist.DirectionIds(ist.uvx_direction("shipmill==1.2.3", execute)).goal_gone("G-1")
    assert stop.value.code == 2


# -- S-111-9: DECLINE_RECHECK ---------------------------------------------------------------


def test_s111_9_a_decline_on_a_non_goal_gone_reads_decline_recheck_and_its_members_declined(
    ist: ModuleType,
) -> None:
    found = recheck(
        ist,
        [issue(1), issue(2), issue(3)],
        [
            declined(12, 1, REASON),
            declined(13, 2, "Declined: it hits N-1, which stays."),  # still listed
            declined(14, 3, "Declined: it hits acme/home N-4."),  # a product home's non-goal
        ],
    )
    assert found == {
        12: ("DECLINE_RECHECK", "declined on N-4, which the direction no longer lists"),
        13: ("DECLINED", "Declined: it hits N-1, which stays."),
        14: ("DECLINED", "Declined: it hits acme/home N-4."),
    }  # no member reads NEW_FEEDBACK (D-10)


def test_s111_9_a_bot_login_marker_after_the_close_reads_declined_again(ist: ModuleType) -> None:
    after = declined(12, 1, REASON, rechecked("N-4"))
    before = declined(13, 2, REASON, rechecked("N-4", "2026-11-19T10:00:00Z"))  # before the close
    other = declined(14, 3, REASON, rechecked("N-1"))
    found = recheck(ist, [issue(1), issue(2), issue(3)], [after, before, other])
    assert found == {
        12: ("DECLINED", REASON),
        13: ("DECLINE_RECHECK", "declined on N-4, which the direction no longer lists"),
        14: ("DECLINE_RECHECK", "declined on N-4, which the direction no longer lists"),
    }


# -- S-111-10: a marker by anyone else settles neither --------------------------------------


@pytest.mark.parametrize(
    ("association", "login", "kind"),
    [("OWNER", "ana", "User"), ("MEMBER", "maintainer", "User"), ("NONE", "eve", "User"), ("NONE", "other", "Bot")],
)
def test_s111_10_a_marker_by_anyone_else_settles_neither(
    ist: ModuleType, association: str, login: str, kind: str
) -> None:
    gone = serving(10, "Serves: G-9.", 1, said(asked("G-9"), "2026-11-21T10:00:00Z", association, login, kind))
    decline = declined(12, 2, REASON, said(asked("N-4"), "2026-11-21T10:00:00Z", association, login, kind))
    found = recheck(ist, [issue(2)], [gone, decline])
    assert found[10] == GONE
    assert found[12] == ("DECLINE_RECHECK", "declined on N-4, which the direction no longer lists")


def test_s111_10_without_a_bot_login_nothing_settles(ist: ModuleType) -> None:
    gone = serving(10, "Serves: G-9.", 1, rechecked("G-9"))
    assert ist.direction_asked(gone, None) == set()
    assert ist.direction_asked(gone, BOT) == {"G-9"}


# -- the script: exit 1, and S-111-11 ------------------------------------------------------

FAKE_GH = """
import json, re, sys
from pathlib import Path

data = json.loads((Path(__file__).parent / "gh.json").read_text())
query = next(a[len("query="):] for a in sys.argv if a.startswith("query="))
page = lambda nodes: {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": nodes}
with (Path(__file__).parent / "calls.log").open("a") as log:
    log.write("gh\\n")
if "labels: [$label]" in query:
    repo = {"issues": page(data["opportunities"])}
elif "issues(states: OPEN" in query:
    repo = {"hasDiscussionsEnabled": False, "issues": page(data["opened"])}
elif "issueOrPullRequest" in query:
    repo = {f"m{n}": {"reactions": {"totalCount": 0}} for n in re.findall(r"m(\\d+):", query)}
else:
    sys.exit(f"unexpected query: {query}")
print(json.dumps({"data": {"repository": repo}}))
"""
FAKE_UVX = """
import sys
from pathlib import Path

here = Path(__file__).parent
with (here / "calls.log").open("a") as log:
    log.write("uvx " + " ".join(sys.argv[1:]) + "\\n")
print((here / "direction.json").read_text())
"""
# As intake_state.py printed it before spec 111, for the same GitHub data
BEFORE = (
    "intake autonomy: propose\n"
    "#11    ACCEPTED         Issue 11  [1 requests, +1 0; hand it to triage's spec gate]\n"
    "#4     NEW_FEEDBACK     Issue 4  [+1 0; issue]\n"
    "#13    OPPORTUNITY_OPEN Issue 13  [1 requests, +1 0]\n"
    "#10    OPPORTUNITY_OPEN Issue 10  [1 requests, +1 0]\n"
    f"#12    DECLINED         Issue 12  [1 requests, +1 0; {REASON}]\n"
)


def run_intake(tmp_path: Path, steered: bool, *flags: str) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    checkout = tmp_path / "checkout"
    (checkout / "docs").mkdir(parents=True)
    if steered:
        (checkout / "docs" / "product.md").write_text("# Demo\n", encoding="utf-8")
    fakes = tmp_path / "bin"
    fakes.mkdir()
    gh = {
        "opened": [issue(1), issue(2), issue(3), issue(4), issue(5)],
        "opportunities": [
            serving(10, "Serves: G-9.", 1),
            serving(11, "Serves: G-3.", 2, labels=("planned",)),
            declined(12, 3, REASON),
            serving(13, "Serves: G-1.", 5),
        ],
    }
    (fakes / "gh.json").write_text(json.dumps(gh), encoding="utf-8")
    (fakes / "direction.json").write_text(direction_text(), encoding="utf-8")
    (fakes / "calls.log").write_text("", encoding="utf-8")
    for name, body in (("gh", FAKE_GH), ("uvx", FAKE_UVX)):
        (fakes / name).write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
        (fakes / name).chmod(0o755)
    env = {"XDG_STATE_HOME": os.environ["XDG_STATE_HOME"], "PATH": f"{fakes}:/usr/bin:/bin"}
    cmd = [sys.executable, str(SCRIPT), "o/r", "--bot-login", BOT, *flags]
    proc = subprocess.run(cmd, cwd=checkout, env=env, capture_output=True, text=True, check=False)
    return proc, (fakes / "calls.log").read_text(encoding="utf-8").splitlines()


def test_s111_8_the_script_reads_goal_gone_and_decline_recheck_and_exits_1(tmp_path: Path) -> None:
    proc, calls = run_intake(tmp_path, True, "--json")
    assert proc.returncode == 1, proc.stderr
    lines = [json.loads(line) for line in proc.stdout.splitlines()[1:]]
    assert [(r["number"], r["state"], r["note"]) for r in lines] == [
        (11, "GOAL_GONE", "serves G-3, which the direction records as dropped"),
        (4, "NEW_FEEDBACK", "issue"),
        (13, "OPPORTUNITY_OPEN", ""),
        (10, "GOAL_GONE", "serves G-9, which the direction no longer lists"),
        (12, "DECLINE_RECHECK", "declined on N-4, which the direction no longer lists"),
    ]
    gone = next(r for r in lines if r["number"] == 10)
    assert {"author", "association", "handed"} <= set(gone)  # the watch's trust reads its opener (D-16)
    plugin = json.loads((SCRIPT.parents[3] / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    pinned = f"shipmill=={plugin['version']}"
    assert [c for c in calls if c.startswith("uvx")] == [f"uvx {pinned} product show --json --local"]  # once


def test_s111_11_without_docs_product_md_intake_reads_no_direction_and_prints_as_before(tmp_path: Path) -> None:
    proc, calls = run_intake(tmp_path, False)
    assert (proc.returncode, proc.stdout) == (1, BEFORE), proc.stderr
    assert calls and set(calls) == {"gh"}  # no `product show`, and no query beyond intake's own
    plain, plain_calls = run_intake(tmp_path / "json", False, "--json")
    assert plain.returncode == 1 and "GOAL_GONE" not in plain.stdout and "DECLINE_RECHECK" not in plain.stdout
    assert set(plain_calls) == {"gh"}


def test_s111_11_without_docs_product_md_triage_reads_no_direction_and_prints_as_before(tmp_path: Path) -> None:
    bare = tmp_path / "bare"
    bare.mkdir()
    proc, calls = run_triage(tmp_path, bare)
    assert proc.returncode == 1, proc.stderr
    assert proc.stdout == (
        '{"holder": "agent", "note": "", "number": 8, "place": 6, "start": {"holds": [], "unheld": "NEEDS_PR"}, '
        '"state": "NEEDS_PR", "step": "build", "tier": 6, "title": "issue 8"}\n'
        '{"holder": "agent", "note": "", "number": 7, "place": 6, "start": {"holds": [], "unheld": "NEEDS_PR"}, '
        '"state": "NEEDS_PR", "step": "build", "tier": 6, "title": "issue 7"}\n'
    )
    assert "search" not in calls and not any(c.startswith("uvx") for c in calls)
