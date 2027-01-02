"""Spec 103, Part 2, the session's side: `watch_state.py --snapshot FILE` prints the gate's rows
when nothing moved since it read them, and otherwise reads the state as without it. The run is
as a session makes it, with a fake gh on PATH that answers the pre-check's reads and the tier
reads, and logs every call; the freshness rules are also checked with an injected clock"""

import ast
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.commands import MOVED
from shipmill.domain.gate.start_record import Hold, Start
from shipmill.domain.gate.watch_snapshot import snapshot_rows
from shipmill.domain.items.clause import HoldState, Kind
from shipmill.forge import precheck
from shipmill.store.gate_snapshot import save_snapshot

from . import watch_out
from .test_watch_tiers import BOT, QUESTION, checkout, known, pr, tier
from .watch_lines import parse_findings

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills"
COMMANDS = ROOT / "src" / "shipmill" / "commands"
WATCH = SCRIPTS / "github-ship-watch" / "scripts" / "watch_state.py"
NOW = dt.datetime(2026, 10, 27, 12, 0, tzinfo=dt.timezone.utc)  # noqa: UP017 (the script runs under 3.10 too)
FLAGS = ["--trusted-only", "--bot-login", BOT]
WORKFLOW = "ops.yml"

# answers the pre-check's `gh api -i` reads from FAKE_FORGE (path -> etag and body: a 304 when
# If-None-Match names its etag), the batched GraphQL comment read, and gh pr list; logs each call
FAKE_GH = """#!{python}
import json, os, re, sys
args = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(json.dumps(args) + "\\n")
if args[:2] == ["api", "-i"]:
    rest = args[2:]
    etag = None
    if rest[:1] == ["-H"]:
        etag = rest[1].split(": ", 1)[1]
        rest = rest[2:]
    forge = json.loads(os.environ["FAKE_FORGE"])
    answer = forge.get(rest[0])
    if answer is None:
        print("HTTP/2.0 404 Not Found\\r\\n\\r\\n" + json.dumps({"message": "Not Found"}))
        sys.exit(1)
    if etag == answer["etag"]:
        print("HTTP/2.0 304 Not Modified\\r\\nEtag: " + answer["etag"] + "\\r\\n\\r\\n")
        sys.exit(1)
    print("HTTP/2.0 200 OK\\r\\nEtag: " + answer["etag"] + "\\r\\n\\r\\n" + json.dumps(answer["body"]))
elif args[:2] == ["api", "graphql"]:
    query = next(a for a in args if a.startswith("query="))
    comments = json.loads(os.environ.get("FAKE_COMMENTS", "{}"))
    repository = {}
    for n in re.findall(r"n(\\d+): issueOrPullRequest", query):
        nodes = [
            {"author": {"__typename": "Bot" if who.endswith("[bot]") else "User", "login": who.replace("[bot]", "")},
             "authorAssociation": association, "body": body}
            for who, association, body in comments.get(n, [])
        ]
        repository["n" + n] = {"comments": {"pageInfo": {"hasPreviousPage": False}, "nodes": nodes}}
    print(json.dumps({"data": {"repository": repository}}))
else:
    sys.stderr.write("unexpected gh call: " + " ".join(args) + "\\n")
    sys.exit(1)
"""


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return watch_out


def forge(ws: ModuleType, head: str = "h1") -> dict[str, dict[str, Any]]:
    """Each pre-check read's etag and body, the default head's SHA given"""
    runs = {"total_count": 1, "workflow_runs": [{"id": 7, "status": "completed", "conclusion": "success"}]}
    bodies: dict[str, Any] = {}
    for path in precheck.paths("o/r", "main", (WORKFLOW,)):
        if "/issues?" in path:
            bodies[path] = [{"number": 12, "updated_at": "2026-10-27T11:00:00Z"}]
        elif "/git/ref/heads/" in path:
            bodies[path] = {"object": {"sha": head}}
        elif path.endswith("releases/latest"):
            bodies[path] = {"tag_name": "v1.0.0"}
        else:
            bodies[path] = runs
    return {path: {"etag": f'W/"{head}-{n}"', "body": body} for n, (path, body) in enumerate(bodies.items())}


def kept(ws: ModuleType, answers: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """The reads the gate keeps of a forge, as precheck.json holds them"""
    script = precheck
    return [{"path": p, "etag": a["etag"], "digest": script.digest(p, a["body"])} for p, a in answers.items()]


def snapshot(
    ws: ModuleType,
    rows: list[dict[str, Any]],
    at: dt.datetime,
    flags: list[str] = FLAGS,
    tiers: list[int] | None = None,
) -> dict[str, Any]:
    return {
        "at": at.isoformat(),
        "flags": flags,
        "precheck": kept(ws, forge(ws)),
        "tiers": tiers or [1, 2, 3],
        "rows": rows,
    }


def tier_rows(tmp_path: Path) -> list[dict[str, Any]]:
    """What `watch_state.py --json --tier N` prints on the fake forge for tiers 1 and 3, with
    the session's flags: an incident, a failed operate run, open pull requests, and a question"""
    incident = {
        "number": 9,
        "title": "staging is down",
        "createdAt": "2026-10-27T10:00:00Z",
        "author": "alice",
        "labels": ["incident"],
        "closing_prs": [],
        # #4033: the issue's node as the change check's query read it, a maintainer's
        "node": {
            "number": 9,
            "title": "staging is down",
            "body": "",
            "createdAt": "2026-10-27T10:00:00Z",
            "lastEditedAt": None,
            "author": {"__typename": "User", "login": "alice"},
            "authorAssociation": "OWNER",
            "labels": {"nodes": [{"name": "incident"}]},
            "comments": {"pageInfo": {"hasPreviousPage": False, "startCursor": None}, "nodes": []},
        },
    }
    failed = {
        "workflow": WORKFLOW,
        "status": "completed",
        "conclusion": "failure",
        "createdAt": "2026-10-27T11:50:00Z",
        "url": "https://github.com/o/r/actions/runs/7",
    }
    prs = [pr(3), pr(5, "needs-decision")]
    (tmp_path / "t1").mkdir()
    (tmp_path / "t3").mkdir()
    first, _ = tier(tmp_path / "t1", 1, known(incidents=[incident], runs=[failed], prs=prs), *FLAGS)
    third, calls = tier(tmp_path / "t3", 3, known(prs=prs), *FLAGS, comments={"5": [[BOT, "NONE", QUESTION]]})
    assert any(c[:2] == ["api", "graphql"] for c in calls)  # tier 3 read the question's comments
    assert {r["state"] for r in first} == {"INCIDENT_OPEN", "OPERATE_FAILED"}
    assert {r["state"] for r in third} == {"PRS_OPEN", "NEEDS_DECISION"}
    return first + third


def session(
    tmp_path: Path,
    answers: dict[str, dict[str, Any]],
    *args: str,
    repo: str = "o/r",
) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
    """One watch_state.py run in a checkout with the fake gh, and every gh call it made"""
    work = checkout(tmp_path)
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    (fakes / "gh").write_text(FAKE_GH.replace("{python}", sys.executable), encoding="utf-8")
    (fakes / "gh").chmod(0o700)
    log = tmp_path / "gh.log"
    log.touch()
    env = {
        "PATH": os.pathsep.join([str(fakes), "/usr/bin", "/bin"]),
        "XDG_STATE_HOME": str(tmp_path / "host-state"),  # the test's own host state (spec 155)
        "HOME": str(tmp_path),
        "FAKE_LOG": str(log),
        "FAKE_FORGE": json.dumps(answers),
    }
    cmd = [sys.executable, str(WATCH), repo, "--repo-dir", str(work), *args]
    ran = subprocess.run(cmd, capture_output=True, text=True, env=env, check=False)
    proc = ran if "--text" in args else watch_out.watched(ran)
    return proc, [json.loads(line) for line in log.read_text().splitlines()]


def written(tmp_path: Path, data: object) -> Path:
    path = tmp_path / "snapshot.json"
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)  # noqa: UP017


# -- a fresh snapshot


def test_s103_14_a_fresh_snapshot_prints_the_tiers_rows_and_reads_nothing_but_the_pre_check(
    tmp_path: Path, ws: ModuleType
) -> None:
    rows = tier_rows(tmp_path)
    # the gate parses the rows and writes them back as watch_state.py printed them
    stored = snapshot_rows(parse_findings("\n".join(json.dumps(r) for r in rows)), [])
    assert stored == rows
    taken = now() - dt.timedelta(minutes=1)
    path = written(tmp_path, snapshot(ws, stored, taken, tiers=[1, 2, 3]))
    proc, calls = session(tmp_path / "s", forge(ws), "--json", "--snapshot", str(path), *FLAGS)
    printed = [json.loads(line) for line in proc.stdout.splitlines()]
    # the rows a --tier read of each prints on the same fake forge, incidents first as the report puts them
    assert sorted(map(json.dumps, printed)) == sorted(map(json.dumps, rows))
    assert printed[0]["state"] == "INCIDENT_OPEN"
    assert proc.stderr == f"read from the gate's snapshot of {taken.isoformat()} (tiers 1-3)\n"
    assert proc.returncode == 1  # an incident is an action, as the report reads it
    # no GraphQL request, and no REST request but the pre-check's, each answered 304
    assert [c[-1] for c in calls] == list(forge(ws))
    assert all(c[:4] == ["api", "-i", "-H", f"If-None-Match: {forge(ws)[c[-1]]['etag']}"] for c in calls)


def every_key(ws: ModuleType) -> list[Any]:
    """Rows that carry, between them, every key a row prints: heads, expedite, impact and start"""
    until = dt.datetime(2026, 10, 28, 9, 0, tzinfo=dt.timezone.utc)  # noqa: UP017
    blocked = Start("NEEDS_PR", (Hold(Kind.BLOCKER, "o/r#5", HoldState.CLOSED, pr=8),))
    vetoed = Start("UNBLOCKED", (Hold(Kind.VETO, "o/r#7", HoldState.OPEN, until, "alice"),))
    return [
        ws.Row("PRS_OPEN", "o/r", "#3", "/shipmill:github-pr-triage o/r", ((3, "a" * 40),)),
        ws.Row("ISSUES", "o/r", "NEW #1", "triage it", expedite=True, impact=((1, 2),)),
        ws.Row("ISSUES", "o/r", "UNBLOCKED #6 #7", "build it", impact=(), start=((6, Start("UNBLOCKED")), (7, vetoed))),
        ws.Row("ISSUES_OPEN", "o/r", "BLOCKED #4", start=((4, blocked),)),
    ]


def test_3035_the_snapshot_the_gate_writes_is_read_back_with_every_key_a_row_has(
    tmp_path: Path, ws: ModuleType
) -> None:
    """The round trip: the gate parses the rows its tiers printed and writes snapshot.json, and
    the session's `state watch --snapshot` prints them as the tiers did, start records included"""
    rows = [r.json() for r in every_key(ws)]
    assert set().union(*rows) == {
        "state",
        "subject",
        "detail",
        "agent",
        "fix",
        "heads",
        "expedite",
        "impact",
        "start",
    }  # a key added to the row is added here, so the snapshot reads it too
    path, taken = tmp_path / "snapshot.json", now() - dt.timedelta(minutes=1)
    walked = parse_findings("\n".join(json.dumps(r) for r in rows))
    save_snapshot(path, taken, FLAGS, kept(ws, forge(ws)), [3, 4, 6], walked, [])
    proc, _ = session(tmp_path / "s", forge(ws), "--json", "--snapshot", str(path), *FLAGS)
    assert proc.stderr == f"read from the gate's snapshot of {taken.isoformat()} (tiers 3-6)\n"
    assert sorted(proc.stdout.splitlines()) == sorted(json.dumps(r, sort_keys=True) for r in rows)


@pytest.mark.parametrize(
    ("state", "start", "why"),
    [
        ("ISSUES", {"6": {"unheld": "NEW", "holds": []}}, "unheld must be NEEDS_PR or UNBLOCKED"),
        ("ISSUES", ["6"], "not an object of numbers to records"),
        ("PLANS", {"6": {"unheld": "UNBLOCKED", "holds": []}}, "only an ISSUES or ISSUES_OPEN row has start"),
    ],
)
def test_3035_a_start_the_gate_never_writes_leaves_the_snapshot_unused(
    tmp_path: Path, ws: ModuleType, state: str, start: object, why: str
) -> None:
    row = {"state": state, "subject": "o/r", "detail": "UNBLOCKED #6", "agent": False, "fix": "f", "start": start}
    path = written(tmp_path, snapshot(ws, [row], NOW - dt.timedelta(minutes=1)))

    def transport(path: str, etag: str | None) -> tuple[int, str | None, str]:
        raise AssertionError("a snapshot refused on its own reads nothing")

    found = ws.fresh_snapshot(path, "o/r", FLAGS, NOW, transport)
    assert isinstance(found, str) and "is not the snapshot the gate writes" in found and why in found


def test_s103_14_a_200_with_the_same_digest_is_no_move(tmp_path: Path, ws: ModuleType) -> None:
    """The session's own token may get another ETag over the same content"""
    rows = tier_rows(tmp_path)
    path = written(tmp_path, snapshot(ws, rows, now() - dt.timedelta(minutes=2)))
    answers = {p: {**a, "etag": f"{a['etag']}-session"} for p, a in forge(ws).items()}
    proc, calls = session(tmp_path / "s", answers, "--json", "--snapshot", str(path), *FLAGS)
    assert proc.stderr.startswith("read from the gate's snapshot of ")
    assert len(proc.stdout.splitlines()) == len(rows) and len(calls) == len(answers)


def test_s103_14_the_table_prints_each_row_as_the_report_does(tmp_path: Path, ws: ModuleType) -> None:
    row = {"state": "BOT_FAILED", "subject": "release.yml", "detail": "failure", "agent": True, "fix": "gh run rerun 5"}
    path = written(tmp_path, snapshot(ws, [row], now() - dt.timedelta(minutes=1), tiers=[2]))
    proc, _ = session(tmp_path / "s", forge(ws), "--text", "--snapshot", str(path), *FLAGS)
    note, _, table = proc.stdout.partition("\n")
    assert note.startswith("read from the gate's snapshot of ") and note.endswith("(tiers 2)")
    assert table == ws.Row("BOT_FAILED", "release.yml", "failure", "gh run rerun 5").text() + "\n"
    assert table == "BOT_FAILED     release.yml      failure\n               fix: gh run rerun 5\n"
    assert proc.stderr == "" and proc.returncode == 1


def test_s103_14_fresh_takes_the_injected_clock(ws: ModuleType, tmp_path: Path) -> None:
    calls: list[str] = []
    answers = forge(ws)

    def transport(path: str, etag: str | None) -> tuple[int, str | None, str]:
        calls.append(path)
        return 304, etag, ""

    path = written(tmp_path, snapshot(ws, [], NOW - dt.timedelta(minutes=14, seconds=59)))
    found = ws.fresh_snapshot(path, "o/r", FLAGS, NOW, transport)
    assert isinstance(found, ws.Snapshot) and found.rows == ()
    assert calls == list(answers)


# -- a snapshot not used


def gone(ws: ModuleType, tmp_path: Path) -> Path:
    return tmp_path / "nowhere.json"


def garbled(ws: ModuleType, tmp_path: Path) -> Path:
    path = tmp_path / "snapshot.json"
    path.write_text("{not json", encoding="utf-8")
    return path


def other_shape(ws: ModuleType, tmp_path: Path) -> Path:
    found = snapshot(ws, [], NOW)
    del found["tiers"]
    return written(tmp_path, found)


def no_precheck(ws: ModuleType, tmp_path: Path) -> Path:
    return written(tmp_path, {**snapshot(ws, [], NOW), "precheck": []})


def bad_row(ws: ModuleType, tmp_path: Path) -> Path:
    row = {"state": "BOT_FAILED", "subject": "release.yml", "detail": "failure", "agent": "yes", "fix": "x"}
    return written(tmp_path, snapshot(ws, [row], NOW))


def old(ws: ModuleType, tmp_path: Path) -> Path:
    return written(tmp_path, snapshot(ws, [], NOW - dt.timedelta(minutes=15)))


def other_flags(ws: ModuleType, tmp_path: Path) -> Path:
    return written(tmp_path, snapshot(ws, [], NOW, flags=["--bot-login", BOT]))


def moved(ws: ModuleType, tmp_path: Path) -> Path:
    found = snapshot(ws, [], NOW)
    found["precheck"] = kept(ws, forge(ws, head="h0"))  # the gate read another default head
    return written(tmp_path, found)


NOT_USED = {
    "missing": (gone, "no file at "),
    "not JSON": (garbled, "is not the snapshot the gate writes: "),
    "another shape": (other_shape, "is not the snapshot the gate writes: expected exactly at, flags"),
    "no pre-check read": (no_precheck, "is not the snapshot the gate writes: it holds no pre-check read"),
    "a malformed row": (bad_row, "is not the snapshot the gate writes: a row needs string state"),
    "15 minutes old": (old, "it was taken at "),
    "other flags": (other_flags, "it was read with other flags: --bot-login "),
    "a moved digest": (moved, "the forge moved since the gate read it: repos/o/r/git/ref/heads/main"),
}


@pytest.mark.parametrize("make, why", NOT_USED.values(), ids=NOT_USED.keys())
def test_s103_15_a_snapshot_not_fresh_says_why_with_the_injected_clock(
    ws: ModuleType, tmp_path: Path, make: Any, why: str
) -> None:
    def transport(path: str, etag: str | None) -> tuple[int, str | None, str]:
        answer = forge(ws)[path]
        return (304, etag, "") if etag == answer["etag"] else (200, answer["etag"], json.dumps(answer["body"]))

    found = ws.fresh_snapshot(make(ws, tmp_path), "o/r", FLAGS, NOW, transport)
    assert isinstance(found, str) and why in found


def test_s103_15_a_snapshot_refused_on_its_own_reads_nothing(ws: ModuleType, tmp_path: Path) -> None:
    def transport(path: str, etag: str | None) -> tuple[int, str | None, str]:
        raise AssertionError(f"read {path}")

    for make in (gone, garbled, old, other_flags):
        assert isinstance(ws.fresh_snapshot(make(ws, tmp_path), "o/r", FLAGS, NOW, transport), str)


@pytest.mark.parametrize("case", ["missing", "15 minutes old", "other flags", "a moved digest"])
def test_s103_15_a_session_with_a_stale_snapshot_reads_as_without_it(tmp_path: Path, ws: ModuleType, case: str) -> None:
    taken = now() - dt.timedelta(minutes=16 if case == "15 minutes old" else 1)
    data = snapshot(ws, [], taken, flags=["--trusted-only"] if case == "other flags" else FLAGS)
    if case == "a moved digest":
        data["precheck"] = kept(ws, forge(ws, head="h0"))
    path = tmp_path / "missing.json" if case == "missing" else written(tmp_path, data)
    plain, plain_calls = session(tmp_path / "plain", forge(ws), "--json", *FLAGS)
    used, used_calls = session(tmp_path / "used", forge(ws), "--json", "--snapshot", str(path), *FLAGS)
    # the same read as a run without --snapshot: its rows, its refusal, its exit, and its gh calls
    assert (used.stdout, used.stderr, used.returncode) == (plain.stdout, plain.stderr, plain.returncode)
    assert plain_calls and [c for c in used_calls if c[:2] != ["api", "-i"]] == plain_calls


def test_s103_15_another_repos_snapshot_is_not_used(tmp_path: Path, ws: ModuleType) -> None:
    """D-16: rows are the repo's they were read of; a snapshot whose pre-check read another
    repo shows nothing of this one unchanged, though its own reads answer 304"""
    row = {"state": "BOT_FAILED", "subject": "release.yml", "detail": "failure", "agent": True, "fix": "gh run rerun 5"}
    path = written(tmp_path, snapshot(ws, [row], now() - dt.timedelta(minutes=1), tiers=[2]))
    proc, _ = session(tmp_path / "s", forge(ws), "--json", "--snapshot", str(path), *FLAGS, repo="x/y")
    assert proc.returncode == 2 and "BOT_FAILED" not in proc.stdout  # the fake forge answers no read of x/y
    found = ws.fresh_snapshot(path, "x/y", FLAGS, now(), lambda p, etag: (304, etag, ""))
    assert "read another repo: repos/o/r/" in found


def test_s103_15_snapshot_goes_with_the_full_report_alone(tmp_path: Path) -> None:
    for flags in (["--tier", "1"], ["--sweep"], ["--host", "sessions"]):
        proc, _ = session(tmp_path / flags[0].strip("-"), {}, "--snapshot", "x.json", *flags)
        assert proc.returncode == 2 and "--snapshot reads the gate's rows" in proc.stderr


# -- every other state script reads fresh


def logic_of(script: Path) -> str:
    """A skill script's logic: the command modules of the words its last line names"""
    *_, last = ast.parse(script.read_text(encoding="utf-8")).body
    assert isinstance(last, ast.Expr) and isinstance(last.value, ast.Call), script
    words = ast.literal_eval(last.value.args[1])
    named = [module for command, module in MOVED.items() if command[: len(words)] == words]
    assert named, script
    return "".join((COMMANDS / f"{module}.py").read_text(encoding="utf-8") for module in named)


def test_s103_16_no_other_state_script_takes_snapshot() -> None:
    scripts = sorted(SCRIPTS.glob("*/scripts/*.py"))
    assert any(p.name == "pr_gate.py" for p in scripts) and any(p.name == "triage_state.py" for p in scripts)
    taking = [p.name for p in scripts if "--snapshot" in logic_of(p)]
    assert taking == ["watch_state.py"]


@pytest.mark.parametrize(
    "script, given",
    [
        (SCRIPTS / "github-pr-triage" / "scripts" / "pr_gate.py", ["-R", "o/r", "3"]),
        (SCRIPTS / "github-issue-triage" / "scripts" / "triage_state.py", ["o/r"]),
    ],
    ids=["pr_gate.py", "triage_state.py"],
)
def test_s103_16_pr_gate_and_triage_state_refuse_snapshot(script: Path, given: list[str]) -> None:
    cmd = [sys.executable, str(script), *given, "--snapshot", "x.json"]
    proc = watch_out.watched(subprocess.run(cmd, capture_output=True, text=True, check=False))
    assert proc.returncode == 2 and "unrecognized arguments: --snapshot x.json" in proc.stdout + proc.stderr
