"""Spec 103, Part 3: `triage_state.py --patch FILE` reads again only the open issues that changed
since the tier 6 readings snapshot.json keeps, keeps the rest, and prints what a full read
prints. Each run is the script's main in this process (#3136), with a fake gh that answers from
one fake forge and logs which issues each call read"""

import datetime as dt
import functools
import json
import re
import subprocess
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import pytest

from shipmill.forge import triage_answers, triage_reads

from . import items, questions, threads, verdicts
from .in_process import GhFailed, gh_answering, triage_run

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "github-issue-triage" / "scripts" / "triage_state.py"
UTC = dt.timezone.utc  # noqa: UP017 (the script runs under 3.10 too)


def gh_answer(forge: dict[str, Any], log: list[dict[str, Any]], args: list[str]) -> str:
    """Answers each gh call from the forge: the full first query, a read by number, the patched
    read's changed and inputs query, the decided pull requests, and the holds' states; logs each
    call's kind and the issues it read to log"""
    query = next((a.split("=", 1)[1] for a in args if a.startswith("query=")), "")
    values = dict(a.split("=", 1) for a in args[2:] if "=" in a and not a.startswith("query="))
    issues = {int(n): i for n, i in forge["issues"].items()}
    pulls = {int(n): at for n, at in forge["pulls"].items()}
    tags = {
        "pageInfo": {"hasPreviousPage": False, "startCursor": None},
        "nodes": [{"name": n, "target": {"tagger": {"date": d}}} for n, d in forge["tags"]],
    }
    milestones = {
        "pageInfo": {"hasNextPage": False},
        "nodes": [{"number": n, "title": t} for n, t in forge["milestones"]],
    }
    empty = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}

    def node(number: int, state: bool = False) -> dict[str, Any]:
        found = {k: v for k, v in issues[number].items() if k not in ("state", "closedAt")}
        if state:
            found["state"] = issues[number]["state"]
        return found

    def logged(kind: str, numbers: Iterable[int] = ()) -> None:
        log.append({"kind": kind, "numbers": sorted(numbers)})

    def first() -> dict[str, Any]:
        return {"tags": tags, "closed": {"nodes": []}, "vetoable": empty}

    aliases = [int(n) for n in re.findall(r"i(\d+): issueOrPullRequest", query)]
    held = re.findall(
        r'r(\d+): repository\(owner: "[^"]+", name: "[^"]+"\) \{ issueOrPullRequest\(number: (\d+)\)', query
    )
    last = {"pageInfo": {"hasNextPage": False}}
    answer: dict[str, Any]
    if "changed: issues" in query:
        since = values["since"]
        changed = [i for i in issues.values() if i["updatedAt"] >= since]
        changed.sort(key=lambda i: i["updatedAt"], reverse=True)
        listed = sorted(pulls.items(), key=lambda p: p[1], reverse=True)
        decided = {p["number"] for p in forge["decided"]}  # merged and labelled decided
        logged("changed")
        answer = {
            "tags": tags,
            "milestones": milestones,
            "changed": {**last, "nodes": [{k: i[k] for k in ("number", "state", "updatedAt")} for i in changed]},
            "pulls": {
                **last,
                "nodes": [
                    {
                        "number": n,
                        "updatedAt": at,
                        "merged": n in decided,
                        "labels": {"nodes": [{"name": "decided"}] if n in decided else []},
                    }
                    for n, at in listed
                ],
            },
        }
    elif "milestones(" in query:
        logged("inputs")
        answer = {"tags": tags, "milestones": milestones}
    elif "open: issues" in query:
        opened = sorted((n for n, i in issues.items() if i["state"] == "OPEN"), reverse=True)
        logged("full", opened)
        answer = {"open": {**empty, "nodes": [node(n) for n in opened]}, **first()}
    elif aliases or "closed: issues" in query:  # a read by number, maybe of no open issue at all
        logged("numbered", aliases)
        answer = {f"i{n}": (node(n, True) if n in issues else {} if n in pulls else None) for n in aliases}
        if "tags: refs" in query:
            answer.update(first())
    elif "decided: pullRequests" in query:
        logged("decided")
        answer = {"decided": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": forge["decided"]}}
    elif held:
        logged("states", [int(n) for _, n in held])
        data: dict[str, Any] = {}
        for alias, number in held:
            n = int(number)
            found: dict[str, Any] | None
            if n in issues:
                i = issues[n]
                reason = "COMPLETED" if i["state"] == "CLOSED" else None
                found = {
                    "__typename": "Issue",
                    "state": i["state"],
                    "stateReason": reason,
                    "closedAt": i.get("closedAt"),
                }
            elif n in pulls:
                found = {"__typename": "PullRequest", "state": "OPEN", "closedAt": None}
            else:
                found = None
            data["r" + alias] = {"issueOrPullRequest": found}
        return json.dumps({"data": data})
    else:
        raise GhFailed("fake gh: unexpected call " + query[:200])
    return json.dumps({"data": {"repository": answer}})


OWNER = {"author": {"__typename": "User", "login": "amy"}, "authorAssociation": "OWNER"}
SPEC_BODY = items.build("docs/specs/001-x.md", "one part")  # as specs split files it


def stamp(moment: dt.datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def now() -> dt.datetime:
    return dt.datetime.now(UTC)


LONG_AGO = stamp(now() - dt.timedelta(days=3))


def comment(body: str, at: str = LONG_AGO) -> dict[str, Any]:
    return {"body": body, "createdAt": at, **OWNER}


def body_read(number: int, app: str | None = None, **keys: Any) -> dict[str, Any]:
    """S-160-22: the readings comment that reads amy's body as holding keys (none: nothing), so
    her body is owed no reading and the issue reads as its markers say: amy's where no App is
    set, else the App's (D-62)"""
    read = {**comment(threads.reading(None, LONG_AGO, repo="o/r", **keys)), "databaseId": 9000 + number}
    if app is not None:
        read |= {"author": {"__typename": "Bot", "login": app.removesuffix("[bot]")}, "authorAssociation": "NONE"}
    return read


def by_app(node: dict[str, Any], app: str, **keys: Any) -> dict[str, Any]:
    """An issue node of issue() whose body's reading, holding keys, the App wrote, for a read
    with --bot-login app"""
    kept = [c for c in node["comments"]["nodes"] if c.get("databaseId") != 9000 + node["number"]]
    return {**node, "comments": {"nodes": [*kept, body_read(node["number"], app, **keys)]}}


def issue(number: int, body: str = "", comments: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    pages = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}
    return {
        "number": number,
        "title": f"issue {number}",
        "body": body,
        "createdAt": LONG_AGO,  # as the read asks: the body's facts hold its item pair (spec 160)
        "updatedAt": LONG_AGO,
        **OWNER,
        "milestone": None,
        "labels": {"pageInfo": {"hasNextPage": False}, "nodes": []},
        "assignees": {"nodes": []},
        "comments": {"nodes": [*(comments or []), body_read(number)]},
        "timelineItems": dict(pages),
        "blockedBy": dict(pages),
        "subIssues": dict(pages),
        "parent": None,
        "state": "OPEN",
        "closedAt": None,
    }


def window_pr(until: dt.datetime) -> dict[str, Any]:
    """Spec 067: a merged spec pull request approved at notify, whose veto window holds the
    build issues of docs/specs/001-x.md until ``until``: approved an hour before it, merged then"""
    approved = stamp(until - dt.timedelta(hours=1))
    mark = questions.decided("accepted-spec", until, "approve", to=None)
    return {
        "number": 20,
        "mergedAt": approved,
        "updatedAt": approved,
        "files": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [{"path": "docs/specs/001-x.md"}]},
        "comments": {"nodes": [comment(mark, approved)]},
    }


def backlog(window: dt.datetime | None = None) -> dict[str, Any]:
    """#10 depends on #11, both triaged implement; #12 untriaged; #13 triaged implement; with a
    window, #14 a build issue its spec's veto window holds"""
    implement = [comment(verdicts.verdict("implement", "."))]
    issues = {
        10: issue(10, "", implement),
        11: issue(11, "", implement),
        12: issue(12),
        13: issue(13, "", implement),
    }
    # spec 160: #10 waits on #11 by the blocked-by relation, never a Depends on line
    blocker = {
        "number": 11,
        "state": "OPEN",
        "stateReason": None,
        "closedAt": None,
        "repository": {"nameWithOwner": "o/r"},
    }
    issues[10]["blockedBy"] = {**issues[10]["blockedBy"], "nodes": [blocker]}
    if window is not None:
        issues[14] = issue(14, SPEC_BODY)
    return {
        "issues": {str(n): i for n, i in issues.items()},
        "pulls": {"20": LONG_AGO},
        "tags": [["v1.0.0", LONG_AGO]],
        "milestones": [[1, "M1"]],
        "decided": [] if window is None else [window_pr(window)],
    }


class Forge:
    """The fake forge, the fake gh that answers from it, and a run of the script: its main in
    this process (#3136)"""

    def __init__(self, tmp_path: Path, data: dict[str, Any]) -> None:
        self.root = tmp_path
        self.data = data
        self.log: list[dict[str, Any]] = []
        self.snapshot = tmp_path / "state" / "snapshot.json"
        self.snapshot.parent.mkdir()

    def update(self, number: int, **fields: Any) -> None:
        self.data["issues"][str(number)].update(fields)

    def execute(self) -> Callable[[list[str]], subprocess.CompletedProcess[str]]:
        """A gh answering from the forge as it is now, a fresh log of its calls"""
        self.log = []
        return gh_answering(functools.partial(gh_answer, json.loads(json.dumps(self.data)), self.log))

    def run_raw(self, *flags: str) -> subprocess.CompletedProcess[str]:
        """The script on flags after o/r"""
        return triage_run(self.root, self.execute(), "o/r", *flags)

    def run(self, *flags: str, patch: bool = True) -> subprocess.CompletedProcess[str]:
        proc = self.run_raw("--json", *flags, *(["--patch", str(self.snapshot)] if patch else []))
        assert proc.returncode in (0, 1), proc.stderr
        return proc

    def calls(self) -> list[dict[str, Any]]:
        return list(self.log)

    def read(self, kind: str) -> list[list[int]]:
        """The issues each call of a kind read, in order"""
        return [c["numbers"] for c in self.calls() if c["kind"] == kind]

    def stored(self) -> dict[str, Any]:
        found: dict[str, Any] = json.loads(self.snapshot.read_text(encoding="utf-8"))
        return found

    def store(self, data: dict[str, Any]) -> None:
        self.snapshot.write_text(json.dumps(data), encoding="utf-8")

    def full(self, *flags: str) -> subprocess.CompletedProcess[str]:
        """What a read without --patch prints on the forge as it is now"""
        return self.run(*flags, patch=False)


def rows(proc: subprocess.CompletedProcess[str]) -> dict[int, str]:
    return {r["number"]: r["state"] for r in map(json.loads, proc.stdout.splitlines())}


def same_as_full(forge: Forge, patched: subprocess.CompletedProcess[str], *flags: str) -> None:
    """The patched read printed, byte for byte, and exited as a full read on the same forge"""
    full = forge.full(*flags)
    assert patched.stdout == full.stdout
    assert patched.returncode == full.returncode


@pytest.fixture
def forge(tmp_path: Path) -> Forge:
    found = Forge(tmp_path, backlog())
    first = found.run()
    assert found.read("full") == [[10, 11, 12, 13]]  # no snapshot.json yet: every open issue
    assert rows(first) == {10: "BLOCKED", 11: "NEEDS_PR", 12: "NEW", 13: "NEEDS_PR"}
    return found


def test_s103_17_an_updated_issue_reads_it_and_the_issues_whose_links_name_it(forge: Forge) -> None:
    kept = forge.stored()
    assert kept["triage"]["10"]["links"] == [11]  # its blocked-by relation
    assert kept["triage"]["11"]["links"] == [] and kept["triage"]["11"]["updated"] == LONG_AGO
    # #11 is triaged again since the read: a new comment, a new updatedAt
    forge.update(
        11,
        updatedAt=stamp(now()),
        comments={"nodes": [comment(verdicts.verdict("won't fix", ", by design.")), body_read(11)]},
    )
    patched = forge.run()
    assert forge.read("full") == []
    assert forge.read("numbered") == [[10, 11]]  # that issue, the one whose links name it, no other
    assert rows(patched) == {10: "BLOCKED", 11: "TRIAGED", 12: "NEW", 13: "NEEDS_PR"}
    same_as_full(forge, patched)


def test_s103_17_nothing_changed_reads_no_open_issue(forge: Forge) -> None:
    before = forge.stored()["triage"]
    patched = forge.run()
    assert forge.read("numbered") == [[]] and forge.read("full") == []  # the tags and recent closes alone
    assert forge.stored()["triage"] == before
    same_as_full(forge, patched)


def test_s103_17_a_new_issue_is_read(forge: Forge) -> None:
    forge.data["issues"]["15"] = {**forge.data["issues"]["12"], "number": 15, "title": "issue 15"}
    forge.update(15, updatedAt=stamp(now()))
    patched = forge.run()
    assert forge.read("numbered") == [[15]]
    assert rows(patched)[15] == "NEW"
    same_as_full(forge, patched)


def test_s103_18_closing_a_blocker_unblocks_the_issue_that_depends_on_it(forge: Forge) -> None:
    closed = stamp(now())
    forge.update(11, state="CLOSED", closedAt=closed, updatedAt=closed)
    # GitHub's blocked-by node on #10 reads the closed #11 as well (spec 160: the relation holds it)
    forge.data["issues"]["10"]["blockedBy"]["nodes"][0].update(state="CLOSED", stateReason="COMPLETED", closedAt=closed)
    patched = forge.run()
    assert forge.read("numbered") == [[10]]  # #11 closed: it drops out, its dependent is read again
    assert rows(patched) == {10: "UNBLOCKED", 12: "NEW", 13: "NEEDS_PR"}
    assert "11" not in forge.stored()["triage"]
    same_as_full(forge, patched)


def test_s103_19_an_issue_past_its_due_is_read_again_though_nothing_updated_it(tmp_path: Path) -> None:
    ends = now() + dt.timedelta(hours=2)
    forge = Forge(tmp_path, backlog(window=ends))
    held = forge.run()
    assert rows(held)[14] == "BLOCKED"
    kept = forge.stored()
    assert kept["triage"]["14"]["due"] == stamp(ends) and kept["triage"]["14"]["links"] == [20]
    # the clock passes the window's end: the forge reads it ended, and so does the reading's due
    forge.data["decided"] = [window_pr(now() - dt.timedelta(minutes=1))]
    kept["triage"]["14"]["due"] = stamp(now() - dt.timedelta(minutes=1))
    forge.store(kept)
    patched = forge.run()
    assert forge.read("numbered") == [[14]]
    assert rows(patched)[14] == "NEW"  # fell due by the clock alone, and reads as a fresh read does
    same_as_full(forge, patched)


@pytest.mark.parametrize("why", ["can't be read", "unread comment"])
def test_3839_a_hold_with_no_end_of_its_own_is_read_again_by_every_patched_read(tmp_path: Path, why: str) -> None:
    """Its start record holds the build issue an hour ahead of the read, so a reading kept longer would
    let the build start with nothing settled"""
    pr = window_pr(now() - dt.timedelta(days=2))
    approved = pr["mergedAt"]
    if why == "can't be read":
        before = dt.datetime.fromisoformat(approved) - dt.timedelta(hours=1)
        pr["comments"] = {"nodes": [comment(questions.decided("accepted-spec", before, "approve", to=None), approved)]}
    else:
        said = {**comment("Is this the right scope?", stamp(now() - dt.timedelta(days=1))), "databaseId": 77}
        pr["comments"]["nodes"].append(said)
    forge = Forge(tmp_path, backlog(window=now()))
    forge.data["decided"] = [pr]
    for read in (forge.run(), forge.run()):
        [row] = [r for r in map(json.loads, read.stdout.splitlines()) if r["number"] == 14]
        assert row["state"] == "BLOCKED" and why in row["note"]
    assert forge.read("numbered") == [[14]]  # nothing on GitHub changed between the two


def test_s103_19_a_triaged_issue_falls_parked_due_by_the_clock_alone(tmp_path: Path) -> None:
    """Spec 092's PARKED_DUE is a reading the clock alone changes: its due is updatedAt plus
    --parked-days, so the patched read reads it again once that passes"""
    data = backlog()
    data["issues"]["13"]["comments"] = {
        "nodes": [comment(verdicts.verdict("won't fix", ", by design.")), body_read(13)]
    }
    forge = Forge(tmp_path, data)
    assert rows(forge.run("--parked-days", "4"))[13] == "TRIAGED"  # updated 3 days ago
    kept = forge.stored()
    assert kept["triage"]["13"]["due"] == stamp(dt.datetime.fromisoformat(LONG_AGO) + dt.timedelta(days=4))
    # two days pass: the forge's updatedAt and the kept reading's due and updated move back two days
    back = dt.timedelta(days=2)
    earlier = stamp(dt.datetime.fromisoformat(LONG_AGO) - back)
    forge.update(13, updatedAt=earlier)
    kept["triage"]["13"]["updated"] = earlier
    kept["triage"]["13"]["due"] = stamp(dt.datetime.fromisoformat(kept["triage"]["13"]["due"]) - back)
    forge.store(kept)
    patched = forge.run("--parked-days", "4")
    assert forge.read("numbered") == [[13]] and forge.read("full") == []
    assert rows(patched)[13] == "PARKED_DUE"
    same_as_full(forge, patched, "--parked-days", "4")


def test_s103_20_a_changed_parked_days_reads_every_open_issue(tmp_path: Path) -> None:
    data = backlog()
    data["issues"]["13"]["comments"] = {
        "nodes": [comment(verdicts.verdict("won't fix", ", by design.")), body_read(13)]
    }
    forge = Forge(tmp_path, data)
    assert rows(forge.run())[13] == "TRIAGED"
    patched = forge.run("--parked-days", "2")
    assert forge.read("full") == [[10, 11, 12, 13]] and forge.read("numbered") == []
    assert rows(patched)[13] == "PARKED_DUE"
    same_as_full(forge, patched, "--parked-days", "2")


def test_s103_18_closing_the_opportunity_a_request_was_grouped_into_reads_it_again(tmp_path: Path) -> None:
    """#2054: a request whose newest triage verdict names "grouped into #16" reads
    OPPORTUNITY_CLOSED once #16 closes, though #16's Evidence never named it"""
    data = backlog()
    data["issues"]["12"]["comments"] = {"nodes": [comment(verdicts.grouped("#16", None)), body_read(12)]}
    data["issues"]["16"] = issue(16, "## Evidence\n\n- none yet\n")
    data["issues"]["16"]["labels"] = {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": "opportunity"}]}
    forge = Forge(tmp_path, data)
    assert rows(forge.run())[12] == "TRIAGED"
    closed = stamp(now())
    forge.update(16, state="CLOSED", closedAt=closed, updatedAt=closed)
    patched = forge.run()
    assert 12 in forge.read("numbered")[0]
    assert rows(patched)[12] == "OPPORTUNITY_CLOSED"
    same_as_full(forge, patched)


def test_s103_19_an_issue_not_yet_due_keeps_its_reading(tmp_path: Path) -> None:
    forge = Forge(tmp_path, backlog(window=now() + dt.timedelta(hours=2)))
    forge.run()
    forge.run()
    assert forge.read("numbered") == [[]]
    assert rows(forge.run())[14] == "BLOCKED"


def test_s103_20_a_veto_window_opened_since_read_reads_in_full(tmp_path: Path) -> None:
    data = backlog()
    data["issues"]["14"] = issue(14, SPEC_BODY)  # a build issue filed before its spec's amendment
    forge = Forge(tmp_path, data)
    assert rows(forge.run())[14] == "NEW"
    # the amendment, decided at notify, merges since the read: its window holds #14, whose
    # links don't name it yet
    merged = window_pr(now() + dt.timedelta(hours=2))
    merged["updatedAt"] = stamp(now())
    forge.data["decided"] = [merged]
    forge.data["pulls"]["20"] = stamp(now())
    patched = forge.run()
    assert forge.read("full") == [[10, 11, 12, 13, 14]] and forge.read("numbered") == []
    assert rows(patched)[14] == "BLOCKED"
    same_as_full(forge, patched)


def test_s103_20_no_triage_reads_every_open_issue(tmp_path: Path) -> None:
    forge = Forge(tmp_path, backlog())
    forge.store({"at": "2026-10-27T12:00:00+00:00", "flags": []})  # the session's snapshot without one
    forge.run()
    assert forge.read("full") == [[10, 11, 12, 13]] and forge.read("numbered") == []
    assert forge.read("inputs") == [[]] and forge.read("changed") == []


def test_s103_20_an_unreadable_snapshot_reads_every_open_issue(tmp_path: Path) -> None:
    forge = Forge(tmp_path, backlog())
    forge.snapshot.write_text("{not json", encoding="utf-8")
    forge.run()
    assert forge.read("full") == [[10, 11, 12, 13]]
    assert set(forge.stored()["triage"]) == {"10", "11", "12", "13"}


def test_s103_20_a_triage_read_with_other_flags_reads_every_open_issue(forge: Forge) -> None:
    kept = forge.stored()
    forge.store({**kept, "at": "2026-10-27T12:00:00+00:00", "rows": []})  # beside the session's rows
    proc = forge.run("--trusted-only")
    assert forge.read("full") == [[10, 11, 12, 13]] and forge.read("changed") == []
    found = forge.stored()
    assert found["flags"] == ["--trusted-only"]
    assert "rows" not in found and "at" not in found  # nothing in it was read with other flags (D-16)
    same_as_full(forge, proc, "--trusted-only")


def test_s103_20_changed_inputs_read_every_open_issue(forge: Forge) -> None:
    forge.data["tags"].append(["v1.1.0", stamp(now())])  # a new stable tag
    forge.run()
    assert forge.read("changed") == [[]] and forge.read("full") == [[10, 11, 12, 13]]
    assert forge.read("numbered") == []


def test_s103_20_a_full_read_a_day_old_reads_every_open_issue(forge: Forge) -> None:
    kept = forge.stored()
    kept["reconciled"] = (now() - dt.timedelta(hours=24)).isoformat()
    forge.store(kept)
    forge.run()
    assert forge.read("full") == [[10, 11, 12, 13]] and forge.read("numbered") == []
    assert now() - dt.datetime.fromisoformat(forge.stored()["reconciled"]) < dt.timedelta(minutes=5)


def test_s103_21_a_full_read_that_differs_from_the_patched_one_says_so_and_replaces_it(forge: Forge) -> None:
    kept = forge.stored()
    kept["reconciled"] = (now() - dt.timedelta(hours=25)).isoformat()
    kept["triage"]["13"]["state"] = "TRIAGED"  # a reading the patching got wrong
    forge.store(kept)
    proc = forge.run()
    assert proc.stderr == "tier 6 patch drift: #13 TRIAGED != NEEDS_PR\n"
    assert forge.read("full") == [[10, 11, 12, 13]]
    assert forge.stored()["triage"]["13"]["state"] == "NEEDS_PR"
    same_as_full(forge, proc)


def test_s103_21_an_issue_updated_since_is_no_drift(forge: Forge) -> None:
    kept = forge.stored()
    kept["reconciled"] = (now() - dt.timedelta(hours=25)).isoformat()
    forge.store(kept)
    forge.update(
        11,
        updatedAt=stamp(now()),
        comments={"nodes": [comment(verdicts.verdict("won't fix", ", by design.")), body_read(11)]},
    )
    proc = forge.run()
    assert proc.stderr == ""  # the patched read would have read it again too


def test_s103_17_the_session_snapshot_beside_the_readings_stays(forge: Forge) -> None:
    session = {"at": "2026-10-27T12:00:00+00:00", "precheck": [], "tiers": [6], "rows": []}
    forge.store({**forge.stored(), **session})
    forge.run()
    found = forge.stored()
    assert {k: found[k] for k in session} == session


def test_s103_17_a_number_github_cant_resolve_drops_out() -> None:
    gone = {"type": "NOT_FOUND", "path": ["repository", "i9"], "message": "Could not resolve"}
    other = {"type": "NOT_FOUND", "path": ["repository", "r0"], "message": "Could not resolve"}
    assert triage_answers.gone_only({"errors": [gone]}) and not triage_answers.gone_only({"errors": [gone, other]})
    data = triage_reads.numbered_repository(
        lambda q, v: {"data": {"repository": {"i9": None}}, "errors": [gone]}, "q", {}
    )
    assert data == {"i9": None}


def test_s103_patch_an_unwritable_snapshot_exits_2_naming_it(tmp_path: Path) -> None:
    """A snapshot.json it can't write back stops the read with exit 2, never exit 1 with no rows,
    which watch_state.py would read as a tier 6 with nothing in it (Q-1)"""
    forge = Forge(tmp_path, backlog())
    forge.snapshot.mkdir()  # a folder where the file goes: read as missing, unwritable
    proc = forge.run_raw("--json", "--patch", str(forge.snapshot))
    assert proc.returncode == 2 and proc.stdout == ""
    assert proc.stderr.startswith(f"--patch can't write {forge.snapshot}")


def test_s103_patch_goes_without_a_label(tmp_path: Path) -> None:
    """Its rows are JSON whatever is asked, so --patch needs no --json (spec 169)"""
    proc = Forge(tmp_path, backlog()).run_raw("--patch", "x", "--label", "y")
    assert proc.returncode == 2 and "--patch goes without --label" in proc.stderr
