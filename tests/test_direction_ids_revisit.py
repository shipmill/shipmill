"""Spec 111: a verdict naming an id the direction no longer lists comes back to triage"""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill import item_rules

from . import verdicts
from .test_triage_state import SCRIPT, depends_read, first_page, forward, open_issue


@pytest.fixture(scope="module")
def ts() -> ModuleType:
    spec = importlib.util.spec_from_file_location("triage_state", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


REPO = ("o", "r")
BOT = "shipmill-app[bot]"
MEMBER = {"author": {"__typename": "User", "login": "ana"}, "authorAssociation": "MEMBER"}
STRANGER = {"author": {"__typename": "User", "login": "eve"}, "authorAssociation": "NONE"}
APP = {"author": {"__typename": "Bot", "login": "shipmill-app"}, "authorAssociation": "NONE"}
GOALS = {"G-1": None, "G-2": "met", "G-3": "dropped"}
NON_GOALS = ("N-1",)
GONE = ("REVISIT", "serves G-9, which the direction no longer lists")
DROPPED = ("REVISIT", "serves G-3, which the direction records as dropped")
HITS = ("REVISIT", "hits N-4, which the direction no longer lists")


def wont_fix(non_goal: str) -> str:
    """A Won't fix (non-goal) verdict hitting non_goal"""
    return verdicts.wont_fix(non_goal, "Not a hosted service", " It asks for a hosted dashboard.")


def direction_text(goals: dict[str, str | None] = GOALS, non_goals: tuple[str, ...] = NON_GOALS) -> str:
    """`shipmill product show --json --local` for a direction with these goals and non-goals"""
    return json.dumps(
        {
            "name": "Demo",
            "mission": "Ship it.",
            "users": [{"id": "U-1", "text": "a maintainer"}],
            "goals": [
                {"id": g, "text": f"goal {g}", "measure": None, "serves": [], "state": s} for g, s in goals.items()
            ],
            "non_goals": [{"id": n, "text": f"non-goal {n}"} for n in non_goals],
            "quality": [{"id": "Q-1", "text": "tested"}],
        }
    )


class Reader:
    """A stand-in for product_show's reader, counting its reads"""

    def __init__(self, text: str) -> None:
        self.text = text
        self.reads = 0

    def __call__(self) -> str:
        self.reads += 1
        return self.text


def said(body: str, who: dict[str, Any] = MEMBER, at: str = "2026-11-01T10:00:00Z") -> dict[str, Any]:
    return {"body": body, "createdAt": at, **who}


def state(
    ts: ModuleType,
    item: dict[str, Any],
    reader: Reader | None = None,
    states: dict[tuple[str, str, int], str] | None = None,
) -> tuple[str, str]:
    """An open issue's state as the script reads it: classify_open, then spec 111's ids"""
    found = ts.classify_open(item, "Triage:", "postponed", states or {}, None, REPO, BOT)
    ids = ts.DirectionIds(reader or Reader(direction_text()))
    result: tuple[str, str] = item_rules.direction_revisit(item, found, "Triage:", BOT, ids)
    return result


def issue(*comments: dict[str, Any], labels: tuple[str, ...] = (), body: str = "") -> dict[str, Any]:
    item = open_issue(7, list(comments), labels)
    item["body"] = body
    return item


# -- S-111-4: a goal the direction no longer lists, or records as dropped ---------------------


@pytest.mark.parametrize(
    ("verdict", "expected"),
    [
        (verdicts.verdict("implement", serves=("G-9",)), GONE),
        (verdicts.verdict("feature", " A new export format.", serves=("G-9",)), GONE),
        (verdicts.verdict("implement", serves=("G-3",)), DROPPED),
        (verdicts.verdict("implement", serves=("G-1", "G-9")), GONE),  # one goal named no longer listed
        (verdicts.verdict("implement", serves=("G-3", "G-9")), DROPPED),  # the first such goal, in its order
    ],
)
def test_s111_4_a_verdict_serving_a_goal_gone_or_dropped_reads_revisit(
    ts: ModuleType, verdict: str, expected: tuple[str, str]
) -> None:
    assert state(ts, issue(said(verdict))) == expected


@pytest.mark.parametrize(
    "verdict",
    [
        verdicts.verdict("implement", serves=("G-2",)),  # met: still listed
        verdicts.verdict("implement", serves=("G-1",)),
        verdicts.verdict("implement", ". Serves: acme/home G-9."),  # a product home's goal isn't read
        verdicts.verdict("implement", ". A bug fix.\n\nServes: G-9."),  # the prose serves nothing
    ],
)
def test_s111_4_a_met_or_listed_goal_changes_nothing(ts: ModuleType, verdict: str) -> None:
    assert state(ts, issue(said(verdict))) == ("NEEDS_PR", "")


def test_s111_4_the_newest_trusted_verdict_is_read(ts: ModuleType) -> None:
    # D-16: an outsider's newer verdict neither names a goal nor hides the trusted one's
    outsider = said(verdicts.verdict("implement", serves=("G-1",)), STRANGER, "2026-11-02T10:00:00Z")
    item = issue(said(verdicts.verdict("implement", serves=("G-9",))), outsider)
    assert state(ts, item) == GONE
    newer = said(verdicts.verdict("implement", serves=("G-1",)), APP, "2026-11-02T10:00:00Z")  # the --bot-login's
    assert state(ts, issue(said(verdicts.verdict("implement", serves=("G-9",))), newer)) == ("NEEDS_PR", "")
    only = issue(said(verdicts.verdict("implement", serves=("G-9",)), STRANGER))
    assert state(ts, only) == ("NEEDS_PR", "")


def test_s111_4_the_direction_is_read_once_and_only_for_a_verdict_naming_an_id(ts: ModuleType) -> None:
    reader = Reader(direction_text())
    ids = ts.DirectionIds(reader)
    plain = issue(said(verdicts.verdict("implement", ". A bug fix.")))
    found = ts.classify_open(plain, "Triage:", "postponed", {}, None, REPO, BOT)
    assert item_rules.direction_revisit(plain, found, "Triage:", BOT, ids) == ("NEEDS_PR", "")
    assert reader.reads == 0
    for _ in range(2):
        named = issue(said(verdicts.verdict("implement", serves=("G-9",))))
        found = ts.classify_open(named, "Triage:", "postponed", {}, None, REPO, BOT)
        assert item_rules.direction_revisit(named, found, "Triage:", BOT, ids) == GONE
    assert reader.reads == 1


def test_s111_4_without_the_direction_nothing_is_read(ts: ModuleType) -> None:
    item = issue(said(verdicts.verdict("implement", serves=("G-9",))))
    found = ts.classify_open(item, "Triage:", "postponed", {}, None, REPO, BOT)
    assert item_rules.direction_revisit(item, found, "Triage:", BOT, None) == ("NEEDS_PR", "")


@pytest.mark.parametrize(
    "printed",
    [
        "not json",
        json.dumps({"goals": []}),  # no non_goals list
        json.dumps({"goals": [{"id": "G-1", "state": "paused"}], "non_goals": []}),
        json.dumps({"goals": [{"id": "N-1"}], "non_goals": []}),
        json.dumps({"goals": [], "non_goals": [{"id": "G-1"}]}),
    ],
)
def test_s111_4_a_direction_out_of_shape_exits_2(ts: ModuleType, printed: str) -> None:
    with pytest.raises(SystemExit) as stop:
        state(ts, issue(said(verdicts.verdict("implement", serves=("G-9",)))), Reader(printed))
    assert stop.value.code == 2


# -- S-111-5: a won't fix whose non-goal the direction no longer lists -------------------------


def test_s111_5_a_wont_fix_on_a_non_goal_gone_reads_revisit(ts: ModuleType) -> None:
    assert state(ts, issue(said(wont_fix("N-4")))) == HITS


@pytest.mark.parametrize(
    "verdict",
    [
        wont_fix("N-1"),  # still listed
        verdicts.verdict("won't fix", ": it hits acme/home N-4."),  # a product home's non-goal: no hits
        verdicts.verdict("won't fix", ": it works as intended."),
    ],
)
def test_s111_5_a_wont_fix_on_a_listed_non_goal_changes_nothing(ts: ModuleType, verdict: str) -> None:
    assert state(ts, issue(said(verdict))) == ("TRIAGED", "")


# -- S-111-6: only NEEDS_PR, UNBLOCKED, TRIAGED, and POSTPONED read so ------------------------


def test_s111_6_needs_pr_unblocked_triaged_and_postponed_read_revisit(ts: ModuleType) -> None:
    assert state(ts, issue(said(verdicts.verdict("implement", serves=("G-9",))))) == GONE  # NEEDS_PR
    held = depends_read(issue(said(verdicts.verdict("implement", serves=("G-9",))), body="Depends on #3\n"), "#3")
    assert ts.classify_open(held, "Triage:", "postponed", {("o", "r", 3): "CLOSED"}, None, REPO, BOT)[0] == "UNBLOCKED"
    assert state(ts, held, states={("o", "r", 3): "CLOSED"}) == GONE
    assert state(ts, issue(said(verdicts.verdict("clarify", " Which format?", serves=("G-9",))))) == GONE  # TRIAGED
    parked = issue(said(verdicts.verdict("postponed", serves=("G-9",))), labels=("postponed",))
    assert ts.classify_open(parked, "Triage:", "postponed", {}, None, REPO, BOT)[0] == "POSTPONED"
    assert state(ts, parked) == GONE


def test_s111_6_an_issue_with_an_open_pull_request_still_reads_in_progress(ts: ModuleType) -> None:
    item = issue(said(verdicts.verdict("implement", serves=("G-9",))))
    item["timelineItems"] = forward([{"willCloseTarget": True, "source": {"number": 8, "state": "OPEN"}}])
    assert state(ts, item) == ("IN_PROGRESS", "#8:open")


def test_s111_6_a_blocked_issue_stands(ts: ModuleType) -> None:
    held = depends_read(issue(said(verdicts.verdict("implement", serves=("G-9",))), body="Depends on #3\n"), "#3")
    assert state(ts, held, states={("o", "r", 3): "OPEN"}) == ("BLOCKED", "o/r#3:open")


@pytest.mark.parametrize(
    ("verdict", "labels"),
    [
        (verdicts.plan("G-9"), ("goal-plan",)),
        (verdicts.verdict("opportunity", " A new capability.", serves=("G-9",)), ()),
        (verdicts.verdict("opportunity", serves=("G-3",)), ("opportunity",)),
    ],
)
def test_s111_6_product_intakes_own_verdict_reads_as_before(
    ts: ModuleType, verdict: str, labels: tuple[str, ...]
) -> None:
    item = issue(said(verdict), labels=labels)
    before = ts.classify_open(item, "Triage:", "postponed", {}, None, REPO, BOT)
    assert before[0] == "TRIAGED"
    reader = Reader(direction_text())
    assert state(ts, item, reader) == before
    assert reader.reads == 0


@pytest.mark.parametrize(
    "other",
    [
        "NEW",
        "IN_PROGRESS",
        "BLOCKED",
        "NEEDS_DECISION",
        "DECIDED",
        "WITH_PERSON",
        "HANDOFF_DUE",
        "UNTRUSTED",
        "REVISIT",
    ],
)
def test_s111_6_every_other_state_stands(ts: ModuleType, other: str) -> None:
    item = issue(said(verdicts.verdict("implement", serves=("G-9",))))
    reader = Reader(direction_text())
    assert item_rules.direction_revisit(item, (other, "n"), "Triage:", BOT, ts.DirectionIds(reader)) == (other, "n")
    assert reader.reads == 0
    assert {"NEEDS_PR", "UNBLOCKED", "TRIAGED", "POSTPONED"} == item_rules.DIRECTION_REVISITED


# -- S-111-7: DECLINE_RECHECK, a closed won't fix on a non-goal gone -------------------------


def declined(
    number: int,
    *comments: dict[str, Any],
    reason: str = "NOT_PLANNED",
    author: dict[str, Any] = STRANGER,
) -> dict[str, Any]:
    return {
        "number": number,
        "title": f"issue {number}",
        "state": "CLOSED",
        "stateReason": reason,
        **author,
        "comments": {"nodes": list(comments)},
    }


class Search:
    """A stand-in GraphQL runner answering the declined requests' search, counting its calls"""

    def __init__(self, nodes: list[dict[str, Any]]) -> None:
        self.nodes = nodes
        self.calls: list[tuple[str, dict[str, str | int]]] = []

    def __call__(self, query: str, variables: dict[str, str | int]) -> dict[str, Any]:
        self.calls.append((query, variables))
        return {"data": {"search": {"nodes": self.nodes}}}


def test_s111_7_a_closed_wont_fix_on_a_non_goal_gone_reads_decline_recheck(ts: ModuleType) -> None:
    search = Search(
        [
            declined(11, said(wont_fix("N-4"))),
            declined(12, said(wont_fix("N-1"))),  # still listed
            declined(13, said(wont_fix("N-4")), reason="COMPLETED"),
            declined(14, said(wont_fix("N-4"), APP)),  # the --bot-login's
            declined(15, said(wont_fix("N-4")), said(verdicts.verdict("implement", "."), at="2026-11-03T10:00:00Z")),
        ]
    )
    rows = ts.declined_rows("o/r", "Triage:", BOT, ts.DirectionIds(Reader(direction_text())), run=search)
    note = "N-4 is no longer a non-goal"
    assert rows == [
        {"number": 11, "state": "DECLINE_RECHECK", "title": "issue 11", "note": note},
        {"number": 14, "state": "DECLINE_RECHECK", "title": "issue 14", "note": note},
    ]
    assert "DECLINE_RECHECK" in ts.ACTION


def test_s111_7_an_untrusted_authors_wont_fix_reads_nothing(ts: ModuleType) -> None:
    # D-16: an outsider's comment of that form, alone or newest, is no verdict
    alone = declined(11, said(wont_fix("N-4"), STRANGER))
    over = declined(
        12, said(verdicts.verdict("implement", ".")), said(wont_fix("N-4"), STRANGER, "2026-11-03T10:00:00Z")
    )
    rows = ts.declined_rows("o/r", "Triage:", BOT, ts.DirectionIds(Reader(direction_text())), run=Search([alone, over]))
    assert rows == []


def test_s111_7_with_trusted_only_an_outsiders_issue_reads_nothing(ts: ModuleType) -> None:
    ids = ts.DirectionIds(Reader(direction_text()))
    search = Search([declined(11, said(wont_fix("N-4"))), declined(12, said(wont_fix("N-4")), author=MEMBER)])
    rows = ts.declined_rows("o/r", "Triage:", BOT, ids, trusted_only=True, run=search)
    assert [r["number"] for r in rows] == [12]


class PagedSearch(Search):
    """The declined requests' search whose issue holds older comments than its read gave, and
    the COMMENTS_PAGE answer of them, each answered once"""

    def __init__(self, nodes: list[dict[str, Any]], older: list[dict[str, Any]]) -> None:
        super().__init__(nodes)
        self.older = older

    def __call__(self, query: str, variables: dict[str, str | int]) -> dict[str, Any]:
        if "search(" in query:
            return super().__call__(query, variables)
        self.calls.append((query, variables))
        assert variables["cursor"] == "c2" and variables["number"] == 11
        page = {"pageInfo": {"hasPreviousPage": False, "startCursor": "c1"}, "nodes": self.older}
        return {"data": {"repository": {"issue": {"comments": page}}}}


def test_2960_a_declined_requests_older_comments_are_paged_back(ts: ModuleType) -> None:
    """#2960: the search reads an issue's newest comments; its Won't fix among older ones is paged
    back to, not read as no verdict"""
    newest = declined(11, said("+1", STRANGER, "2026-11-03T10:00:00Z"))
    newest["comments"]["pageInfo"] = {"hasPreviousPage": True, "startCursor": "c2"}
    search = PagedSearch([newest], [said(wont_fix("N-4"))])
    rows = ts.declined_rows("o/r", "Triage:", BOT, ts.DirectionIds(Reader(direction_text())), run=search)
    assert [r["number"] for r in rows] == [11] and len(search.calls) == 2
    assert "pageInfo { hasPreviousPage startCursor }" in ts.DECLINED_QUERY


def test_s111_7_one_search_of_at_most_100_issues(ts: ModuleType) -> None:
    reader = Reader(direction_text())
    search = Search([declined(11, said(verdicts.verdict("duplicate", " of #3.")))])
    assert ts.declined_rows("o/r", "Triage:", BOT, ts.DirectionIds(reader), run=search) == []
    assert reader.reads == 0  # no won't fix among them: the direction is never read
    assert len(search.calls) == 1
    query, variables = search.calls[0]
    assert variables == {"q": 'repo:o/r is:issue is:closed reason:"not planned" "it hits"'}
    assert "search(query: $q, type: ISSUE, first: 100)" in query


# -- the script: exit 1, one search and one direction read per run, nothing without it --------

FAKE_GH = """#!{python}
import json, os, sys
query = sys.argv[4] if sys.argv[1:3] == ["api", "graphql"] else ""
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(("search" if "search(" in query else "gh") + "\\n")
if "search(" in query:
    print(open(os.environ["FAKE_SEARCH"]).read())
else:
    print(open(os.environ["FAKE_DATA"]).read())
"""
FAKE_UVX = """#!{python}
import os, sys
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write("uvx " + " ".join(sys.argv[2:]) + "\\n")
print(open(os.environ["FAKE_DIRECTION"]).read())
"""


def run_script(tmp_path: Path, cwd: Path, *flags: str) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    fakes = tmp_path / "fakes"
    fakes.mkdir(exist_ok=True)
    for tool, text in (("gh", FAKE_GH), ("uvx", FAKE_UVX)):
        (fakes / tool).write_text(text.format(python=sys.executable), encoding="utf-8")
        (fakes / tool).chmod(0o700)
    # D-62: the script reads facts, where shipmill's own comment is the App's, the --bot-login
    item = issue(said(verdicts.verdict("implement", serves=("G-9",)), APP))
    plain = open_issue(8, [said(verdicts.verdict("implement", ". A bug fix."), APP)])
    files = {
        "FAKE_DATA": {"data": {"repository": first_page([item, plain])}},
        "FAKE_SEARCH": {
            "data": {
                "search": {
                    "nodes": [
                        declined(11, said(wont_fix("N-4"))),
                        declined(12, said(wont_fix("N-4"), STRANGER)),
                    ]
                }
            }
        },
    }
    env = {
        "XDG_STATE_HOME": str(tmp_path / "host-state"),
        "PATH": os.pathsep.join([str(fakes), "/usr/bin", "/bin"]),
        "FAKE_LOG": str(tmp_path / "calls.log"),
    }
    for key, value in files.items():
        (tmp_path / f"{key}.json").write_text(json.dumps(value), encoding="utf-8")
        env[key] = str(tmp_path / f"{key}.json")
    (tmp_path / "direction.json").write_text(direction_text(), encoding="utf-8")
    env["FAKE_DIRECTION"] = str(tmp_path / "direction.json")
    (tmp_path / "calls.log").write_text("", encoding="utf-8")
    cmd = [sys.executable, str(SCRIPT), "o/r", "--json", "--bot-login", BOT, *flags]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, env=env, cwd=cwd)
    return proc, (tmp_path / "calls.log").read_text(encoding="utf-8").splitlines()


def test_s111_7_the_script_reads_decline_recheck_and_revisit_and_exits_1(tmp_path: Path) -> None:
    checkout = tmp_path / "checkout"
    (checkout / "docs").mkdir(parents=True)
    (checkout / "docs" / "product.md").write_text("# Demo\n", encoding="utf-8")
    proc, calls = run_script(tmp_path, checkout)
    assert proc.returncode == 1, proc.stderr
    rows = [(r["number"], r["state"], r["note"]) for r in map(json.loads, proc.stdout.splitlines())]
    assert rows == [
        (7, "REVISIT", "serves G-9, which the direction no longer lists"),
        (11, "DECLINE_RECHECK", "N-4 is no longer a non-goal"),
        (8, "NEEDS_PR", ""),
    ]
    assert calls.count("search") == 1
    assert [c for c in calls if c.startswith("uvx")] == ["uvx product show --json --local"]


def test_s111_7_a_label_run_makes_no_search(tmp_path: Path) -> None:
    # --label reads only the open issues carrying one (the gate's tier 4): no closed request's line
    checkout = tmp_path / "checkout"
    (checkout / "docs").mkdir(parents=True)
    (checkout / "docs" / "product.md").write_text("# Demo\n", encoding="utf-8")
    proc, calls = run_script(tmp_path, checkout, "--label", "needs-decision")
    assert proc.returncode == 1, proc.stderr
    rows = [(r["number"], r["state"]) for r in map(json.loads, proc.stdout.splitlines())]
    assert rows == [(7, "REVISIT"), (8, "NEEDS_PR")]
    assert "search" not in calls


def test_s111_7_a_decline_recheck_issue_starts_no_chain() -> None:
    # it is closed: watch_state.py walks chains from the open issues only
    path = SCRIPT.parents[2] / "github-ship-watch" / "scripts" / "watch_state.py"
    spec = importlib.util.spec_from_file_location("ws_decline_chain", path)
    assert spec is not None and spec.loader is not None
    ws = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = ws
    spec.loader.exec_module(ws)
    lines = [
        {"number": 7, "state": "NEEDS_PR", "title": "t", "note": ""},
        {"number": 11, "state": "DECLINE_RECHECK", "title": "t", "note": "N-4 is no longer a non-goal"},
    ]
    assert ws.chain_starts("o/r", "\n".join(map(json.dumps, lines))) == ["o/r#7"]


def test_without_docs_product_md_the_script_runs_no_search_and_reads_no_direction(tmp_path: Path) -> None:
    # S-111-11's triage_state.py half; intake_state.py's is #1891's
    bare = tmp_path / "bare"
    bare.mkdir()
    proc, calls = run_script(tmp_path, bare)
    assert proc.returncode == 1, proc.stderr
    rows = [(r["number"], r["state"], r["note"]) for r in map(json.loads, proc.stdout.splitlines())]
    assert rows == [(8, "NEEDS_PR", ""), (7, "NEEDS_PR", "")]
    assert "search" not in calls and not any(c.startswith("uvx") for c in calls)
