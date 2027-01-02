"""watch_state.py's --tier, --sweep, and --known (spec 046): the reads the gate's walk makes,
run as the gate runs them, with a fake gh on PATH that logs every call"""

import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.forge import triage_queries

from . import configs, questions, threads, watch_out
from .conftest import at_origin_head, inited_checkout
from .watch_lines import parse_findings

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "github-ship-watch" / "scripts" / "watch_state.py"
TRIAGE = ROOT / "skills" / "github-issue-triage" / "scripts" / "triage_state.py"
NOW = dt.datetime(2026, 10, 27, 12, 0, tzinfo=dt.timezone.utc)  # noqa: UP017 (the script runs under 3.10 too)
HEAD = "a" * 40
BOT = "shipmill-app[bot]"
QUESTION = questions.question("merge it?", to="alice")
CONFIG = """name = "app"
mode = "release"
version_files = "none"

[changelog]
style = "keep-a-changelog"

[bump]
from = "headings"
major = ["Breaking"]
minor = ["Added"]
patch = ["Fixed"]

[lanes.rc]
schedule = ["Mon 07:00 UTC"]

[environments.staging]
lane = "rc"
workflow = "deploy.yml"

[agents]
prompt = "/triage {repo}"
"""
OPERATE = """on:
  schedule:
    - cron: "*/10 * * * *"
jobs:
  operate:
    uses: shipmill/shipmill/.github/workflows/operate.yml@v0
"""
# answers gh pr list and the batched GraphQL comment read; anything else fails the run
FAKE_GH = """#!{python}
import json, os, re, sys
args = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(json.dumps(args) + "\\n")
if args[:2] == ["api", "graphql"] and "timelineItems(itemTypes: [LABELED_EVENT]" in "".join(args):
    query = next(a for a in args if a.startswith("query="))
    queued = json.loads(os.environ.get("FAKE_QUEUED", "{}"))
    repository = {}
    for n in re.findall(r"n(\\d+): pullRequest", query):
        nodes = [{"createdAt": at, "label": {"name": name}} for at, name in queued[n]["events"]]
        repository["n" + n] = {"title": queued[n]["title"], "timelineItems": {"nodes": nodes}}
    print(json.dumps({"data": {"repository": repository}}))
elif args[:2] == ["api", "graphql"] and "states: MERGED" in "".join(args):  # the window's last held merge
    page = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}
    print(json.dumps({"data": {"repository": {"defaultBranchRef": {"name": "main"}, "l0": page}}}))
elif args[:2] == ["api", "graphql"]:
    query = next(a for a in args if a.startswith("query="))
    comments = json.loads(os.environ.get("FAKE_COMMENTS", "{}"))
    repository = {}
    for n in re.findall(r"n(\\d+): issueOrPullRequest", query):
        nodes = comments.get(n, [])  # GraphQL's comment nodes, as tier() builds them
        repository["n" + n] = {"comments": {"pageInfo": {"hasPreviousPage": False}, "nodes": nodes}}
    print(json.dumps({"data": {"repository": repository}}))
elif args[:2] == ["pr", "list"]:
    print(os.environ.get("FAKE_PRS", "[]"))
elif args[:2] == ["pr", "view"]:  # the merge gate's read of a shipmill-ready one under propose (#2857): a person's
    print(json.dumps({"state": "OPEN", "isDraft": False, "mergeable": "MERGEABLE", "baseRefName": "main",
        "headRefOid": "a" * 40, "statusCheckRollup": [], "author": {"login": "amy", "is_bot": False}, "body": "",
        "files": [{"path": "src/app.py"}], "changedFiles": 1, "commits": [], "title": "x", "updatedAt": ""}))
elif args[:2] == ["issue", "list"] and "expedite" in args:  # spec 070's expedite outcomes
    print("[]")
else:
    sys.stderr.write("unexpected gh call: " + " ".join(args) + "\\n")
    sys.exit(1)
"""


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return watch_out


def checkout(tmp_path: Path) -> Path:
    work = tmp_path / "work"
    inited_checkout(work)
    (work / ".github" / "workflows").mkdir(parents=True)
    (work / ".github" / "shipmill.toml").write_text(CONFIG, encoding="utf-8")
    at_origin_head(work)
    (work / ".github" / "workflows" / "ops.yml").write_text(OPERATE, encoding="utf-8")
    return work


def committed(work: Path) -> None:
    """work as a repository whose origin/main holds its files"""
    who = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    for args in (["init", "-q"], ["add", "-A"], [*who, "commit", "-q", "-m", "x"]):
        subprocess.run(["git", "-C", str(work), *args], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(work), "update-ref", "refs/remotes/origin/main", "HEAD"], check=True)


def pr(
    number: int,
    *labels: str,
    draft: bool = False,
    fork: bool = False,
    assignees: tuple[str, ...] = (),
    author: str = "amy",
) -> dict[str, object]:
    """One open pull request as `gh pr list --json` prints it, with what it depends on as
    watch_state.py adds it: an App author as app/<slug>"""
    return {
        "number": number,
        "isDraft": draft,
        "isCrossRepository": fork,
        "labels": [{"name": label} for label in labels],
        "headRefOid": HEAD,
        "assignees": [{"login": login} for login in assignees],
        "author": {"login": author, "is_bot": author.startswith("app/")},
        "depends": [],  # what it depends on (S-160-23): the change check's known.json carries it
    }


def known(**given: object) -> dict[str, object]:
    found: dict[str, object] = {"default_branch": "main", "held": False, "prs": [], "incidents": [], "runs": []}
    return found | given


def graphql(said: list[list[str]]) -> list[dict[str, Any]]:
    """Each [login, association, body] as GraphQL lists a comment, each person's typed comment read
    by the App as a session reads it (threads.read_typed, spec 160 section 3)"""
    nodes = [
        {
            "author": {"__typename": "Bot" if who.endswith("[bot]") else "User", "login": who.removesuffix("[bot]")},
            "authorAssociation": association,
            "body": body,
            "createdAt": f"2026-11-01T10:{i:02d}:00Z",
        }
        for i, (who, association, body) in enumerate(said)
    ]
    found: list[dict[str, Any]] = threads.read_typed({"comments": {"nodes": nodes}}, BOT, repo="o/r")["comments"][
        "nodes"
    ]
    return found


def tier(
    tmp_path: Path,
    number: int,
    data: dict[str, object],
    *flags: str,
    comments: dict[str, list[list[str]]] | None = None,
    config: str = CONFIG,
    queued: object = None,
) -> tuple[list[dict[str, object]], list[list[str]]]:
    """One --tier read, its rows and every gh call it made; queued is each queued pull request's title
    and label events. The config is committed at origin/main too, where the land window is read"""
    work = checkout(tmp_path)
    (work / ".github" / "shipmill.toml").write_text(config, encoding="utf-8")
    at_origin_head(work)
    committed(work)
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    (fakes / "gh").write_text(FAKE_GH.replace("{python}", sys.executable), encoding="utf-8")
    (fakes / "gh").chmod(0o700)
    log = tmp_path / "gh.log"
    log.touch()
    path = tmp_path / "known.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    env = {
        "PATH": os.pathsep.join([str(fakes), "/usr/bin", "/bin"]),
        "XDG_STATE_HOME": str(tmp_path / "host-state"),  # the test's own host state (spec 155)
        "HOME": str(tmp_path),
        "FAKE_LOG": str(log),
        "FAKE_COMMENTS": json.dumps({n: graphql(said) for n, said in (comments or {}).items()}),
        "FAKE_QUEUED": json.dumps(queued or {}),
    }
    cmd = [sys.executable, str(SCRIPT), "o/r", "--repo-dir", str(work), "--json", "--tier", str(number)]
    proc = watch_out.watched(
        subprocess.run([*cmd, "--known", str(path), *flags], capture_output=True, text=True, env=env, check=False)
    )
    assert proc.returncode in (0, 1), proc.stderr
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    # S-070-3: a tier 3 or 6 read with a row an expedite outcome could be in, under [agents],
    # lists the open expedite opportunities once; the other reads are each test's to check
    expedite = [c for c in calls if c[:2] == ["issue", "list"] and "expedite" in c]
    assert len(expedite) <= 1
    return [json.loads(line) for line in proc.stdout.splitlines()], [c for c in calls if c not in expedite]


def test_s046_7_tier_1_prints_its_rows_alone(tmp_path: Path) -> None:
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
        "workflow": "ops.yml",
        "status": "completed",
        "conclusion": "failure",
        "createdAt": "2026-10-27T11:50:00Z",
        "url": "https://github.com/o/r/actions/runs/7",
    }
    release = {**failed, "workflow": "release.yml", "url": "https://github.com/o/r/actions/runs/8"}
    rows, calls = tier(tmp_path, 1, known(incidents=[incident], runs=[failed, release], prs=[pr(3)]))
    assert sorted((r["state"], r["subject"]) for r in rows) == [("INCIDENT_OPEN", "#9"), ("OPERATE_FAILED", "ops.yml")]
    assert calls == []  # the change check read the incidents and the runs already


def test_s046_7_tier_3_prints_open_and_waiting_pull_requests_alone(tmp_path: Path) -> None:
    prs = [pr(3), pr(4, draft=True), pr(5, "needs-decision"), pr(6, fork=True), pr(7, "decided")]
    comments = {"5": [[BOT, "NONE", QUESTION]], "7": []}
    rows, calls = tier(tmp_path, 3, known(prs=prs), "--trusted-only", "--bot-login", BOT, comments=comments)
    assert [(r["state"], r["detail"]) for r in rows] == [("PRS_OPEN", "#3 #7"), ("NEEDS_DECISION", "#5")]
    assert rows[0]["heads"] == {"3": HEAD, "7": HEAD}
    # the one batched comment read, of the pull requests labelled needs-decision or decided
    assert len(calls) == 1 and calls[0][:2] == ["api", "graphql"]
    assert "n5: issueOrPullRequest" in calls[0][3] and "n7: issueOrPullRequest" in calls[0][3]


def test_853_a_persons_assigned_pull_request_is_no_tier_3_item(tmp_path: Path) -> None:
    # "hold it: I merge it by hand", taken up: labelled role:maintainer and assigned; one labelled
    # without an assignee (human reads as role:maintainer, in any case) stays for a session to assign
    held = pr(160, "role:maintainer", assignees=("romamo",))
    prs = [pr(3), held, pr(161, "Human"), pr(162, "ROLE:Infra", draft=True, assignees=("amy",))]
    rows, _ = tier(tmp_path, 3, known(prs=prs))
    parked = ("PRS_PARKED", "WITH_PERSON #160 (@romamo)")  # report only, beside PRS_OPEN (S-061-11)
    assert [(r["state"], r["detail"]) for r in rows] == [("PRS_OPEN", "#3 #161"), parked]
    only, _ = tier(tmp_path / "held", 3, known(prs=[held]))
    # only its report-only PRS_PARKED row (S-061-11), so the gate's walk hands no session for it
    assert [(r["state"], r["agent"]) for r in only] == [("PRS_PARKED", False)]


def test_853_the_full_report_lists_a_persons_pull_request_as_with_person(ws: ModuleType) -> None:
    prs = [pr(3), pr(160, "role:maintainer", assignees=("romamo",)), pr(158, "human", assignees=("ann", "bo-b"))]
    rows = ws.intake("o/r", 0, "", [*prs, pr(161, "role:maintainer")], lambda n: [])
    assert [(r.state, r.detail) for r in rows] == [
        ("PRS_OPEN", "#3 #161"),
        ("PRS_PARKED", "WITH_PERSON #158 (@ann @bo-b) #160 (@romamo)"),
    ]
    assert "PRS_PARKED" not in ws.AGENT | ws.ACTION and rows[1].fix is None  # report only
    malformed = {**prs[1], "assignees": [{"name": "Rom"}]}
    with pytest.raises(ws.Refused, match="#160's assignees"):
        ws.intake("o/r", 0, "", [malformed], lambda n: [])


# -- #1162 (spec 061): under land = "propose", a pull request labelled shipmill-ready waits on a merge

READY_PRS = [pr(3), pr(12, "shipmill-ready"), pr(4, "role:maintainer", "shipmill-ready", assignees=("a",))]
AS_BEFORE = [("PRS_OPEN", "#3 #12"), ("PRS_PARKED", "WITH_PERSON #4 (@a)")]
TO_MERGE = [("PRS_OPEN", "#3"), ("PRS_PARKED", "WITH_PERSON #4 (@a); TO_MERGE #12")]


@pytest.mark.parametrize(
    ("autonomy", "held", "expected"),
    [
        ("", False, TO_MERGE),  # land propose by default
        ('\n[autonomy]\nland = "act"\n', True, TO_MERGE),  # a hold turns act into propose
        ('\n[autonomy]\nland = "act"\n', False, AS_BEFORE),
        ('\n[autonomy]\nland = "observe"\n', False, AS_BEFORE),
    ],
)
def test_s061_11_tier_3_parks_a_ready_pull_request_to_merge_under_propose_alone(
    tmp_path: Path, autonomy: str, held: bool, expected: list[tuple[str, str]]
) -> None:
    rows, calls = tier(tmp_path, 3, known(prs=READY_PRS, held=held), config=CONFIG + autonomy)
    assert [(r["state"], r["detail"]) for r in rows] == expected
    # the labels the change check read are enough, save the merge gate's read of the ready one under
    # propose, a person's here, which needs no review record (#2857)
    assert [c[:3] for c in calls] == ([["pr", "view", "12"]] if expected == TO_MERGE else [])
    parked = [f for f in parse_findings("\n".join(json.dumps(r) for r in rows)) if f.state == "PRS_PARKED"]
    assert [f.agent for f in parked] == [False]  # report only: the gate's walk hands no session for it


def test_s061_11_the_full_report_parks_a_ready_pull_request_to_merge_under_propose_alone(ws: ModuleType) -> None:
    def found(land: str | None) -> list[tuple[str, str]]:
        return [(r.state, r.detail) for r in ws.intake("o/r", 0, "", READY_PRS, lambda n: [], land=land)]

    assert found("propose") == TO_MERGE
    assert found("act") == found("observe") == found(None) == AS_BEFORE
    alone = ws.intake("o/r", 0, "", [pr(12, "shipmill-ready"), pr(9, "shipmill-ready")], lambda n: [], land="propose")
    assert [(r.state, r.detail, r.fix) for r in alone] == [("PRS_PARKED", "TO_MERGE #9 #12", None)]


def test_853_known_needs_each_pull_requests_assignees(tmp_path: Path) -> None:
    without = {k: v for k, v in pr(3).items() if k != "assignees"}
    path = tmp_path / "known.json"
    path.write_text(json.dumps(known(prs=[without])), encoding="utf-8")
    cmd = [sys.executable, str(SCRIPT), "o/r", "--repo-dir", str(checkout(tmp_path)), "--json", "--tier", "3"]
    proc = watch_out.watched(subprocess.run([*cmd, "--known", str(path)], capture_output=True, text=True, check=False))
    assert proc.returncode == 2 and "gh pr list's fields" in proc.stderr


# -- #914 (D-67): the App's own draft is resumed once nothing on it is open

APP = "app/shipmill-app"  # gh pr list's login for BOT
ANSWER = "Option 1, go ahead."


def test_914_an_answered_app_draft_is_a_tier_3_item(tmp_path: Path) -> None:
    """The issue's repro: the App parked its pull request as a draft on a question, the
    maintainer answered, and every later tick read no open pull request. Now the draft is
    AGENT_DRAFT in tier 3, an agent's row; a person's draft is still in no row"""
    answered = pr(20, "needs-decision", draft=True, author=APP)
    quiet = pr(21, draft=True, author=APP)  # no question, no hold
    prs = [answered, quiet, pr(22, draft=True), pr(23, draft=True, author="app/other-app")]
    comments = {"20": [[BOT, "NONE", QUESTION], ["alice", "OWNER", ANSWER]], "21": []}
    rows, calls = tier(tmp_path, 3, known(prs=prs), "--bot-login", BOT, comments=comments)
    assert [(r["state"], r["detail"], r["agent"]) for r in rows] == [("AGENT_DRAFT", "#20 #21", True)]
    assert "/shipmill:github-pr-triage o/r" in str(rows[0]["fix"])
    # the one batched comment read takes the App's drafts, never a person's or another bot's
    assert len(calls) == 1 and "n20: issueOrPullRequest" in calls[0][3] and "n21: issueOrPullRequest" in calls[0][3]
    assert "n22:" not in calls[0][3] and "n23:" not in calls[0][3]


def test_914_an_app_draft_waiting_on_its_question_is_held(tmp_path: Path, ws: ModuleType) -> None:
    waiting = pr(20, "needs-decision", draft=True, author=APP)
    rows, _ = tier(tmp_path, 3, known(prs=[waiting]), "--bot-login", BOT, comments={"20": [[BOT, "NONE", QUESTION]]})
    assert [(r["state"], r["detail"]) for r in rows] == [("NEEDS_DECISION", "#20")]  # no item for a session
    full = ws.intake("o/r", 0, "", [waiting], lambda n: threads.rows((BOT, "NONE", QUESTION)), BOT)
    assert [(r.state, r.detail, r.fix) for r in full] == [
        ("AGENT_DRAFT_HELD", "#20 (question)", None),
        ("NEEDS_DECISION", "#20", "answer the needs-decision question on o/r #20"),
    ]
    assert "AGENT_DRAFT_HELD" not in ws.ACTION | ws.AGENT and "AGENT_DRAFT" in ws.ACTION & ws.AGENT


def test_914_a_hold_comment_on_an_app_draft_holds_it_until_its_item_closes(ws: ModuleType) -> None:
    draft = pr(20, draft=True, author=APP)
    hold = threads.rows((BOT, "NONE", threads.waits_on("o/r#5", "it lands first", repo="o/r")))
    asked: list[set[tuple[str, str, int]]] = []

    def states(state: str) -> object:
        def read(refs: set[tuple[str, str, int]]) -> dict[tuple[str, str, int], str]:
            asked.append(refs)
            return {r: state for r in refs}

        return read

    held = ws.intake("o/r", 0, "", [draft], lambda n: hold, BOT, hold_states=states("OPEN"))
    assert [(r.state, r.detail) for r in held] == [("AGENT_DRAFT_HELD", "#20 (o/r#5)")]
    merged = ws.intake("o/r", 0, "", [draft], lambda n: hold, BOT, hold_states=states("MERGED"))
    assert [(r.state, r.detail) for r in merged] == [("AGENT_DRAFT", "#20")]
    assert asked == [{("o", "r", 5)}, {("o", "r", 5)}]
    # one whose state can't be read holds: a failed read never resumes a draft
    unknown = ws.intake("o/r", 0, "", [draft], lambda n: hold, BOT, hold_states=lambda refs: {})
    assert [r.state for r in unknown] == ["AGENT_DRAFT_HELD"]


def test_1005_a_hold_sentence_naming_the_draft_itself_holds_nothing(ws: ModuleType) -> None:
    draft = pr(20, draft=True, author=APP)
    hold = threads.rows((BOT, "NONE", "#21 keeps waiting on #20 either way. Blocked: o/r#20 lands first."))

    def states(refs: set[tuple[str, str, int]]) -> dict[tuple[str, str, int], str]:
        return {r: "OPEN" for r in refs}

    resumed = ws.intake("o/r", 0, "", [draft], lambda n: hold, BOT, hold_states=states)
    assert [(r.state, r.detail) for r in resumed] == [("AGENT_DRAFT", "#20")]


def test_2534_only_a_trusted_hold_sentence_holds_an_app_draft(ws: ModuleType) -> None:
    """D-16 (#2534): an outsider's waits-on pair naming #12, open, leaves the App's draft
    AGENT_DRAFT, so the gate resumes it; an OWNER, MEMBER, or COLLABORATOR's or the --bot-login's
    holds it. An author or association that can't be read counts as untrusted"""
    draft = pr(20, draft=True, author=APP)
    hold = threads.waits_on("o/r#12", "it lands first", repo="o/r")

    def states(refs: set[tuple[str, str, int]]) -> dict[tuple[str, str, int], str]:
        return {r: "OPEN" for r in refs}

    def read(login: str, association: str) -> list[tuple[str, str]]:
        said = threads.rows((login, association, hold))
        rows = ws.intake("o/r", 0, "", [draft], lambda n: said, BOT, hold_states=states)
        return [(r.state, r.detail) for r in rows]

    for login, association in (("mallory", "NONE"), ("mallory", "CONTRIBUTOR"), ("ghost", ""), ("", "OWNERS")):
        assert read(login, association) == [("AGENT_DRAFT", "#20")], (login, association)
    for login, association in (("amy", "OWNER"), ("amy", "MEMBER"), ("amy", "COLLABORATOR"), (BOT, "CONTRIBUTOR")):
        assert read(login, association) == [("AGENT_DRAFT_HELD", "#20 (o/r#12)")], (login, association)
    assert read("shipmill-app", "NONE") == [("AGENT_DRAFT", "#20")]  # not the --bot-login's spelling


def test_914_without_bot_login_every_draft_is_its_authors(ws: ModuleType) -> None:
    def unread(number: int) -> list[tuple[str, str, str]]:
        raise AssertionError(f"#{number}'s comments were read")

    assert ws.intake("o/r", 0, "", [pr(20, draft=True, author=APP)], unread) == []


def test_914_known_needs_each_pull_requests_author(tmp_path: Path) -> None:
    for n, bad in enumerate(({k: v for k, v in pr(3).items() if k != "author"}, {**pr(3), "author": {"name": "Amy"}})):
        path = tmp_path / f"known-{n}.json"
        path.write_text(json.dumps(known(prs=[bad])), encoding="utf-8")
        work = checkout(tmp_path / str(n))
        cmd = [sys.executable, str(SCRIPT), "o/r", "--repo-dir", str(work), "--json", "--tier", "3"]
        proc = watch_out.watched(
            subprocess.run([*cmd, "--known", str(path)], capture_output=True, text=True, check=False)
        )
        assert proc.returncode == 2 and "--known" in proc.stderr, proc.stderr


def test_914_an_app_drafts_issue_is_in_issues_open_not_issues(ws: ModuleType) -> None:
    """triage_state.py's AGENT_DRAFT is an action, but the pull request's own row hands the
    draft, so the gate never hands it twice"""
    line = json.dumps({"number": 914, "state": "AGENT_DRAFT", "title": "t", "note": "#20:draft"})
    rows = ws.intake("o/r", 1, line, [], lambda n: [])
    assert [(r.state, r.detail) for r in rows] == [("ISSUES_OPEN", "AGENT_DRAFT #914")]


@pytest.mark.parametrize(
    ("cmd", "shown"),
    [
        (
            ["gh", "api", "-X", "GET", "repos/o/r/actions/runs", "-f", "per_page=100"],
            "gh api -X GET repos/o/r/actions/runs -f per_page=...",
        ),
        (
            ["gh", "api", "graphql", "-f", "query=query { viewer { login } }", "-F", "owner=o", "-Hx:y"],
            "gh api graphql -f query=... -F owner=... -Hx:...",
        ),
        (
            ["gh", "api", "--paginate", f"repos/o/r/{'x' * 300}", "--field=token=ghs_secret", "--jq", ".[]"],
            f"gh api --paginate repos/o/r/{'x' * 300} ...",
        ),
        (["git", "-C", "/tmp/a b", "fetch"], "git -C '/tmp/a b' fetch"),
        (
            # a header's value is cut at its name's colon, even when the value holds an `=`
            [
                "gh",
                "api",
                "-H",
                "Authorization: Basic Z2hzX3NlY3JldA==",
                "--header=Authorization: Basic Z2hzX3NlY3JldA==",
                "-HAuthorization: Basic Z2hzX3NlY3JldA==",
                "repos/o/r",
            ],
            "gh api -H Authorization:... --header=Authorization:... -HAuthorization:... repos/o/r",
        ),
    ],
    ids=["get", "graphql", "long", "git", "header"],
)
def test_853_the_error_line_names_the_whole_command_and_no_field_value(
    ws: ModuleType, cmd: list[str], shown: str
) -> None:
    failed = subprocess.CompletedProcess(cmd, 1, "", "HTTP 403: Resource not accessible by integration")
    with pytest.raises(ws.Refused) as refused:
        ws.checked(cmd, failed)
    err = str(refused.value)
    assert err == f"{shown}: HTTP 403: Resource not accessible by integration"
    assert "ghs_secret" not in err and "viewer" not in err and "Z2hz" not in err


@pytest.mark.parametrize(("closed", "queries"), [(2, 1), (60, 2)])
def test_842_the_full_report_reads_the_pull_requests_comments_in_batches(
    ws: ModuleType, tmp_path: Path, closed: int, queries: int
) -> None:
    # #842: the comments of every pull request intake may ask about are one GraphQL query per
    # COMMENTS_CHUNK items, never one REST read each; this pins the full report's intake reads
    prs = [pr(3), pr(5, "needs-decision"), pr(6, "decided", fork=True), pr(7, "decided")]
    decided = [{"number": 100 + n, "isCrossRepository": n == 1} for n in range(closed)]
    comments = {5: [(BOT, "NONE", QUESTION)]}
    ran: list[list[str]] = []

    def read(cmd: list[str]) -> str:
        ran.append(cmd)
        if cmd[1:3] == ["api", "graphql"]:
            query = next(a for a in cmd if a.startswith("query="))
            repository: dict[str, Any] = {
                f"n{n}": {"number": int(n), "body": "", "createdAt": "2026-10-01T00:00:00Z", "comments": {"nodes": []}}
                for n in re.findall(r"n(\d+): pullRequest\(number: ", query)  # what each depends on (S-160-23)
            }
            for n in map(int, re.findall(r"n(\d+): issueOrPullRequest", query)):
                nodes = [
                    {
                        "author": {"__typename": "Bot", "login": who.removesuffix("[bot]")},
                        "authorAssociation": a,
                        "body": b,
                    }
                    for who, a, b in comments.get(n, [])
                ]
                repository[f"n{n}"] = {"comments": {"pageInfo": {"hasPreviousPage": False}, "nodes": nodes}}
            return json.dumps({"data": {"repository": repository}})
        assert cmd[1:3] == ["pr", "list"], cmd
        return json.dumps(decided if "closed" in cmd else prs)

    rows = ws.intake_rows(
        ws.watch(tmp_path, NOW, bot_login=BOT, trusted_only=True),
        ws.answered(""),
        None,
        None,
        frozenset(),
        frozenset(),
        "main",
        read,
    )
    assert [(r.state, r.detail) for r in rows] == [
        ("PRS_OPEN", "#3 #7"),
        ("NEEDS_DECISION", "#5"),
        ("UNTRUSTED", "#6"),
    ]
    # the open pull requests and what they depend on, the closed ones, then the batched comments
    assert len(ran) == 3 + queries
    asked = sorted(int(n) for c in ran[3:] for n in re.findall(r"n(\d+): issueOrPullRequest", c[4]))
    # a fork's pull request is never read under --trusted-only: neither #6 nor #101
    assert asked == sorted([5, 7, *(100 + n for n in range(closed) if n != 1)])


def test_s046_7_the_rows_a_tier_prints_read_as_the_gates_findings(tmp_path: Path) -> None:
    rows, _ = tier(tmp_path, 3, known(prs=[pr(3)]))
    (found,) = parse_findings("\n".join(json.dumps(r) for r in rows))
    assert (found.state, found.detail, found.heads) == ("PRS_OPEN", "#3", ((3, HEAD),))


def test_s046_7_no_tier_prints_a_host_or_report_only_row(ws: ModuleType) -> None:
    printed = {state for states in ws.TIERS.values() for state in states}
    # PRS_OPEN, the gate's work under land; PRS_PARKED, what tier 3 left out of it (S-061-11)
    assert printed - ws.ACTION == {"PRS_OPEN", "PRS_PARKED"}
    assert not printed & {"AGENT_SESSION", "HOST_UNKNOWN", "SHIPMILL_VERSION", "LOOP", "BOT_OK", "ISSUES_OPEN"}
    assert set(ws.SWEPT) <= ws.AGENT
    # every state that needs an agent has its tier, so the gate's walk reads it (S-046-12), save
    # DIRECTION_DUE, the full report's, which the weekly retro's session takes up (D-165)
    assert printed >= ws.AGENT - {"DIRECTION_DUE"}
    assert "DIRECTION_DUE" not in printed


@pytest.mark.parametrize(
    "flags",
    [
        ["--tier", "3", "--sweep"],
        ["--tier", "3", "--no-host"],
        ["--sweep", "--host", "sessions"],
        ["--known", "k.json"],
        ["--tier", "9"],
    ],
)
def test_s046_7_a_tier_or_sweep_read_refuses_the_host_flags(flags: list[str]) -> None:
    proc = watch_out.watched(
        subprocess.run([sys.executable, str(SCRIPT), "o/r", *flags], capture_output=True, text=True, check=False)
    )
    assert proc.returncode == 2 and proc.stdout == ""


def test_s046_12_the_issues_row_splits_by_triage_state(ws: ModuleType) -> None:
    fix = "run github-issue-triage on o/r"
    issues = ws.Row("ISSUES", "o/r", "DECIDED #4; NEEDS_PR #9; NEW #5 #6", fix)
    other = ws.Row("VETOED", "o/r", "#2", fix)
    assert [(r.state, r.detail) for r in ws.split_issues([issues, other], decided=True)] == [
        ("ISSUES", "DECIDED #4"),
        ("VETOED", "#2"),
    ]
    assert [r.detail for r in ws.split_issues([issues], decided=False)] == ["NEEDS_PR #9", "NEW #5 #6"]


def test_a_malformed_known_file_is_refused(ws: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / "known.json"
    path.write_text(json.dumps({"default_branch": "main"}), encoding="utf-8")
    with pytest.raises(ws.Refused, match="expected exactly"):
        ws.read_known(path)
    path.write_text(json.dumps(known(prs=[{"number": 3}])), encoding="utf-8")
    with pytest.raises(ws.Refused, match="gh pr list's fields"):
        ws.read_known(path)


@pytest.mark.parametrize(
    "given",
    [
        {"prs": {}},  # an object, not a list: read as no pull request at all
        {"incidents": ""},
        {"runs": {}},
        {"prs": [{**pr(3), "labels": ["needs-decision"]}]},  # gh pr list's labels are objects
        {"prs": [{**pr(3), "number": "3"}]},
        {"prs": [{**pr(3), "isDraft": "false"}]},
        {
            "incidents": [
                {
                    "number": 9,
                    "title": "t",
                    "createdAt": NOW.isoformat(),
                    "author": "a",
                    "labels": "incident",
                    "closing_prs": [],
                }
            ]
        },
    ],
)
def test_a_known_file_of_the_wrong_shape_is_refused(ws: ModuleType, tmp_path: Path, given: dict[str, object]) -> None:
    path = tmp_path / "known.json"
    path.write_text(json.dumps(known(**given)), encoding="utf-8")
    with pytest.raises(ws.Refused):
        ws.read_known(path)


@pytest.mark.parametrize("level", ["observe", "propose", "act"])
def test_s046_7_tier_4_waits_on_the_upgrade_questions_the_full_report_does(ws: ModuleType, level: str) -> None:
    body = configs.upgrade("lanes", "v1", "upgrade the config")

    def issue(number: int, *labels: str, closing: tuple[int, ...] = ()) -> object:
        upgrade = ("shipmill-upgrade", "needs-decision", *labels)
        return ws.Issue(number, "upgrade", body, NOW, "github-actions[bot]", upgrade, closing)

    issues = [issue(1), issue(2, "shipmill-upgrade-later"), issue(3, closing=(8,))]
    full = ws.upgrade_rows(issues, level, False, lambda n: [], lambda name: [], "o/r")
    # with no reply yet, every upgrade question the full report reads waits, and no other
    assert ws.asked_upgrades(issues, level) == full.waiting == ([] if level == "observe" else [1])


def test_known_runs_fall_back_only_when_the_workflow_has_none(ws: ModuleType) -> None:
    older = ws.Run("completed", "success", NOW - dt.timedelta(hours=2), "https://github.com/o/r/actions/runs/1")
    newer = ws.Run("completed", "failure", NOW, "https://github.com/o/r/actions/runs/2")
    found = ws.Known("main", False, [], [], [("release.yml", older), ("ops.yml", newer), ("release.yml", newer)])
    assert ws.known_runs(found, "release.yml", "o/r") == [newer, older]


def test_a_graphql_query_is_a_read_and_a_mutation_is_not(ws: ModuleType) -> None:
    assert ws.gh_read(["gh", "api", "graphql", "-f", "query=query { viewer { login } }"])
    assert not ws.gh_read(["gh", "api", "graphql", "-f", "query=mutation { addComment }"])
    assert not ws.gh_read(["gh", "api", "graphql", "-f", "owner=o"])


def test_triage_state_reads_only_the_labelled_open_issues_with_label() -> None:
    narrowed = triage_queries.first_query(True, ("needs-decision", 'a"b'))
    assert 'open: issues(states: OPEN, labels: ["needs-decision", "a\\"b"], first: $size' in narrowed
    assert "labels: [" not in triage_queries.first_query(True).split("closed:")[0]
    assert 'labels: ["decided"], first: $size, after: $cursor' in triage_queries.open_page(False, ("decided",))


def test_s046_20_the_full_report_still_reads_the_host_rows(ws: ModuleType) -> None:
    # the full report is read unless --tier or --sweep is given, with the host's rows
    assert not ws.watch().asked.no_host
    args = ws.arguments().parse_args(["o/r"])
    assert (args.tier, args.sweep, args.known) == (None, False, None)


# -- spec 056: the land window's queue

LAND = '\n[land.window]\ntimezone = "Asia/Nicosia"\nlabels = ["rollout:high"]\nqueued_label = "rollout:queued"\n'
QUEUED_LABEL = "rollout:queued"
OPENED = {
    "configured": True,
    "timezone": "Asia/Nicosia",
    "open": True,
    "opens": None,
    "spacing_minutes": 0,
    "last_held_merge": None,
    "next_merge": "2026-10-27T14:00:00+02:00",
}


def queue(ws: ModuleType, window: object, *entries: tuple[int, str, int]) -> object:
    """A queue at NOW of pull requests (number, title, minutes before NOW its label was added)"""
    queued = {n: ws.Queued(n, title, NOW - dt.timedelta(minutes=ago)) for n, title, ago in entries}
    return ws.Queue(window, NOW, queued)


def rows_of(found: list[Any]) -> list[tuple[str, str, str]]:
    return [(r.state, r.subject, r.detail) for r in found]


def test_s056_9_the_oldest_queued_pull_request_is_land_due_and_the_rest_wait_behind_it(ws: ModuleType) -> None:
    window = ws.Window("Asia/Nicosia", True, None, NOW, None, 0)  # open, next_merge now
    due = queue(ws, window, (7, "Seven", 30), (5, "Five", 90), (6, "Six", 60))
    prs = [pr(3), pr(5, QUEUED_LABEL), pr(6, QUEUED_LABEL), pr(7, QUEUED_LABEL)]
    found = ws.intake("o/r", 0, "", prs, lambda n: [], queue=due)
    assert rows_of(found) == [
        ("LAND_DUE", "#5", "Five: the land window is open; queued since 2026-10-27 10:30 UTC"),
        ("LAND_QUEUED", "#6", "Six: behind #5; queued since 2026-10-27 11:00 UTC"),
        ("LAND_QUEUED", "#7", "Seven: behind #5; queued since 2026-10-27 11:30 UTC"),
        ("PRS_OPEN", "o/r", "#3"),
    ]
    assert found[0].fix == "/shipmill:github-pr-triage o/r" and found[1].fix is None
    # LAND_DUE is an action, so the watch exits 1 on it; the walk hands it as a land-stage item
    assert "LAND_DUE" in ws.ACTION - ws.AGENT and "LAND_QUEUED" not in ws.ACTION | ws.AGENT | ws.FIXED
    earlier = queue(ws, ws.Window("UTC", True, None, NOW - dt.timedelta(hours=1), None, 0), (5, "Five", 90))
    assert rows_of(ws.intake("o/r", 0, "", [pr(5, QUEUED_LABEL)], lambda n: [], queue=earlier))[0][0] == "LAND_DUE"


def test_s056_9_tier_3_reads_land_due_from_the_window_and_the_label_events(tmp_path: Path) -> None:
    """tier 3, as the gate reads it: the window's last held merge and one GraphQL read
    of the queued pull requests' label events, the oldest by its newest LabeledEvent adding the label"""
    prs = [pr(3), pr(5, QUEUED_LABEL), pr(6, QUEUED_LABEL, "rollout:high"), pr(8, "rollout:high")]
    queued = {
        "5": {
            "title": "Five",
            "events": [["2026-10-27T08:00:00Z", QUEUED_LABEL], ["2026-10-27T11:00:00Z", QUEUED_LABEL]],
        },
        "6": {"title": "Six", "events": [["2026-10-27T09:00:00Z", QUEUED_LABEL], ["2026-10-27T09:30:00Z", "other"]]},
    }
    rows, calls = tier(tmp_path, 3, known(prs=prs), config=CONFIG + LAND, queued=queued)
    assert [(r["state"], r["subject"], r["detail"]) for r in rows] == [
        ("LAND_DUE", "#6", "Six: the land window is open; queued since 2026-10-27 09:00 UTC"),
        ("PRS_OPEN", "o/r", "#3 #8"),
    ]  # LAND_QUEUED is report only: no tier prints it
    assert len(calls) == 2 and 'labels: ["rollout:high"]' in " ".join(calls[0])
    assert "n5: pullRequest(number: 5)" in calls[1][3] and "n6: pullRequest(number: 6)" in calls[1][3]


def test_s169_30_the_window_is_read_at_the_landing_branch_as_the_place_reads(ws: ModuleType, tmp_path: Path) -> None:
    """In this process: the config committed at origin/main, never the working tree's, and gh run with the
    environment the gate's tick placed, its read token, never this process's own"""
    work = checkout(tmp_path)
    (work / ".github" / "shipmill.toml").write_text(CONFIG + LAND, encoding="utf-8")
    committed(work)
    (work / ".github" / "shipmill.toml").write_text(CONFIG, encoding="utf-8")
    fakes, log = tmp_path / "fakes", tmp_path / "token.log"
    fakes.mkdir()
    page = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}
    answer = json.dumps({"data": {"repository": {"defaultBranchRef": {"name": "main"}, "l0": page}}})
    (fakes / "gh").write_text(f"#!/bin/sh\necho \"$GH_TOKEN\" >> {log}\ncat <<'END'\n{answer}\nEND\n", encoding="utf-8")
    (fakes / "gh").chmod(0o700)
    env = {
        "PATH": os.pathsep.join([str(fakes), "/usr/bin", "/bin"]),
        "HOME": str(tmp_path),
        "XDG_STATE_HOME": str(tmp_path / "host-state"),
        "GH_TOKEN": "the-ticks-read-token",
        "SHIPMILL_GH_BUDGET": "off",
    }
    with ws.gh_call.environment(env):
        found = ws.window_read(work, "main", NOW)
    assert found == ws.Window("Asia/Nicosia", True, None, NOW, None, 0)
    assert set(log.read_text(encoding="utf-8").split()) == {"the-ticks-read-token"}


def test_s169_30_a_window_that_cant_be_read_stops_the_watch(ws: ModuleType, tmp_path: Path) -> None:
    work = checkout(tmp_path)
    committed(work)
    with pytest.raises(ws.Refused, match="shipmill window --ref origin/trunk: origin/trunk is not in"):
        ws.window_read(work, "trunk", NOW)
    assert ws.window_read(work, "main", NOW) is None  # no [land.window]


@pytest.mark.parametrize(
    ("window", "why"),
    [
        (
            {**OPENED, "open": False, "opens": "2026-10-28T10:00:00+02:00"},
            "the land window opens 2026-10-28 10:00 Asia/Nicosia",
        ),
        ({**OPENED, "open": False, "opens": None}, "the land window is closed and doesn't open within a week"),
        (
            {
                **OPENED,
                "spacing_minutes": 30,
                "last_held_merge": "2026-10-27T14:00:00+02:00",
                "next_merge": "2026-10-27T14:30:00+02:00",
            },
            "spacing: the next held merge after 14:30 Asia/Nicosia",
        ),
    ],
)
def test_s056_10_a_closed_window_or_its_spacing_queues_each_and_hands_none(
    ws: ModuleType, window: dict[str, object], why: str
) -> None:
    held = queue(ws, ws.parse_window(json.dumps(window)), (5, "Five", 90), (6, "Six", 60))
    found = ws.intake("o/r", 0, "", [pr(3), pr(5, QUEUED_LABEL), pr(6, QUEUED_LABEL)], lambda n: [], queue=held)
    assert rows_of(found) == [
        ("LAND_QUEUED", "#5", f"Five: {why}; queued since 2026-10-27 10:30 UTC"),
        ("LAND_QUEUED", "#6", f"Six: {why}; queued since 2026-10-27 11:00 UTC"),
        ("PRS_OPEN", "o/r", "#3"),  # a queued pull request is not in PRS_OPEN
    ]


@pytest.mark.parametrize(
    ("window", "queued_as"),
    [
        (OPENED, "LAND_DUE"),
        ({**OPENED, "open": False, "opens": "2026-10-28T10:00:00+02:00"}, "LAND_QUEUED"),
    ],
)
def test_3417_under_propose_a_ready_pull_request_in_the_queue_waits_on_a_person(
    ws: ModuleType, window: dict[str, object], queued_as: str
) -> None:
    """S-061-11 before spec 056's queue: labelled shipmill-ready under land = "propose", it is a
    person's to merge, as the triage read's `pull_row` has it, so no landing session is handed it
    and the next in the queue is its head. Under act the queue has both"""
    held = queue(ws, ws.parse_window(json.dumps(window)), (5, "Five", 90), (6, "Six", 60))
    prs = [pr(5, QUEUED_LABEL, "shipmill-ready"), pr(6, QUEUED_LABEL)]

    def found(land: str) -> list[tuple[str, str]]:
        rows = ws.intake("o/r", 0, "", prs, lambda n: [], land=land, queue=held)
        return [(r.state, r.detail if r.state == "PRS_PARKED" else r.subject) for r in rows]

    assert found("propose") == [(queued_as, "#6"), ("PRS_PARKED", "TO_MERGE #5")]
    assert found("act") == [(queued_as, "#5"), ("LAND_QUEUED", "#6")]


def test_3417_tier_3_hands_no_session_a_ready_pull_request_in_the_queue(tmp_path: Path) -> None:
    prs = [pr(5, QUEUED_LABEL, "shipmill-ready")]
    queued = {"5": {"title": "Five", "events": [["2026-10-27T08:00:00Z", QUEUED_LABEL]]}}
    rows, _ = tier(tmp_path, 3, known(prs=prs), config=CONFIG + LAND, queued=queued)  # propose by default
    assert [(r["state"], r["detail"], r["agent"]) for r in rows] == [("PRS_PARKED", "TO_MERGE #5", False)]


LATE_NOW = NOW.replace(microsecond=250000)  # the watch's clock, taken before `shipmill window` runs
LATE_STAMP = "2026-10-27T14:00:01+02:00"  # that run's own now, a second later, to whole seconds


@pytest.mark.parametrize(
    ("spacing", "last"),
    [
        (30, "2026-10-27T09:00:00+02:00"),  # the spacing passed long ago
        (30, "2026-10-27T13:30:00+02:00"),  # it passes exactly at the watch's now
        (30, None),  # no held merge
        (0, "2026-10-27T13:59:00+02:00"),  # no spacing
    ],
)
def test_s056_9_the_head_is_land_due_on_the_watchs_clock_not_the_windows(
    ws: ModuleType, spacing: int, last: str | None
) -> None:
    """#2089: once the spacing passed, `shipmill window` prints its own now as next_merge, taken
    after the watch's and so a second later; the head is still LAND_DUE"""
    late = {**OPENED, "spacing_minutes": spacing, "last_held_merge": last, "next_merge": LATE_STAMP}
    entries = {5: ws.Queued(5, "Five", NOW - dt.timedelta(minutes=90))}
    found = ws.land_rows(ws.Queue(ws.parse_window(json.dumps(late)), LATE_NOW, entries), [5], "o/r")
    assert rows_of(found) == [("LAND_DUE", "#5", "Five: the land window is open; queued since 2026-10-27 10:30 UTC")]


def test_s056_10_a_spacing_still_running_on_the_watchs_clock_queues_the_head(ws: ModuleType) -> None:
    running = {
        **OPENED,
        "spacing_minutes": 30,
        "last_held_merge": "2026-10-27T13:30:01+02:00",  # passes a second after the watch's now
        "next_merge": "2026-10-27T14:00:01+02:00",
    }
    entries = {5: ws.Queued(5, "Five", NOW - dt.timedelta(minutes=90))}
    found = ws.land_rows(ws.Queue(ws.parse_window(json.dumps(running)), NOW, entries), [5], "o/r")
    why = "spacing: the next held merge after 14:00 Asia/Nicosia"
    assert rows_of(found) == [("LAND_QUEUED", "#5", f"Five: {why}; queued since 2026-10-27 10:30 UTC")]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"spacing_minutes": None}, "spacing_minutes None, not a whole number of minutes"),
        ({"spacing_minutes": -1}, "spacing_minutes -1, not a whole number of minutes"),
        ({"spacing_minutes": True}, "spacing_minutes True, not a whole number of minutes"),
        ({"spacing_minutes": "30"}, "spacing_minutes '30', not a whole number of minutes"),
        ({"last_held_merge": "soon"}, "last_held_merge 'soon', not a time with a zone"),
        ({"last_held_merge": "2026-10-27T09:00:00"}, "last_held_merge '2026-10-27T09:00:00', not a time with a zone"),
    ],
)
def test_s056_9_a_window_with_a_malformed_spacing_stops_the_watch(
    ws: ModuleType, change: dict[str, object], message: str
) -> None:
    with pytest.raises(ws.Refused, match=re.escape(f"shipmill window --json printed {message}")):
        ws.parse_window(json.dumps({**OPENED, **change}))


@pytest.mark.parametrize("key", ["spacing_minutes", "last_held_merge"])
def test_s056_9_a_window_without_its_spacing_stops_the_watch(ws: ModuleType, key: str) -> None:
    shown = {k: v for k, v in OPENED.items() if k != key}
    with pytest.raises(ws.Refused, match=f"shipmill window --json printed no {key}"):
        ws.parse_window(json.dumps(shown))


def test_s056_10_a_queued_pull_request_another_row_holds_stays_there(ws: ModuleType) -> None:
    """the queue takes only what PRS_OPEN would list: a fork's with --trusted-only, a person's
    assigned one, and a draft keep their rows"""
    held = queue(ws, ws.Window("UTC", True, None, NOW, None, 0), (5, "Five", 90), (6, "Six", 60), (7, "Seven", 30))
    prs = [
        pr(5, QUEUED_LABEL, fork=True),
        pr(6, QUEUED_LABEL, "human", assignees=("amy",)),
        pr(7, QUEUED_LABEL, draft=True),
    ]
    found = ws.intake("o/r", 0, "", prs, lambda n: [], None, True, queue=held)
    assert [r.state for r in found] == ["PRS_PARKED", "UNTRUSTED"]


def test_s056_10_without_the_section_or_a_queued_pull_request_nothing_more_is_read(tmp_path: Path) -> None:
    prs = [pr(3), pr(5, QUEUED_LABEL)]
    rows, calls = tier(tmp_path / "plain", 3, known(prs=prs))  # no [land.window]: the label holds nothing
    assert [(r["state"], r["detail"]) for r in rows] == [("PRS_OPEN", "#3 #5")] and calls == []
    drafted = known(prs=[pr(3), pr(4, QUEUED_LABEL, draft=True)])
    rows, calls = tier(tmp_path / "none", 3, drafted, config=CONFIG + LAND)
    assert [(r["state"], r["detail"]) for r in rows] == [("PRS_OPEN", "#3")] and calls == []


@pytest.mark.parametrize(
    ("config", "label"),
    [
        ("", None),
        (LAND, QUEUED_LABEL),
        (LAND.replace('queued_label = "rollout:queued"\n', ""), "land-queued"),
    ],
)
def test_s056_10_the_queued_label_is_read_from_the_config(ws: ModuleType, config: str, label: str | None) -> None:
    assert ws.queued_label(CONFIG + config) == label


def test_s056_9_the_full_reports_queue_is_the_window_and_the_label_events(ws: ModuleType, tmp_path: Path) -> None:
    events = {"nodes": [{"createdAt": "2026-10-27T08:00:00Z", "label": {"name": QUEUED_LABEL}}]}
    answer = {"data": {"repository": {"n5": {"title": "Five", "timelineItems": events}}}}
    opened = ws.Window("Asia/Nicosia", True, None, NOW, None, 0)
    asked: list[tuple[Path, str, dt.datetime]] = []

    def windowed(repo_dir: Path, branch: str, now: dt.datetime) -> object:
        asked.append((repo_dir, branch, now))
        return opened

    def queued(*prs: dict[str, object]) -> Any:
        read = lambda cmd: json.dumps(answer)  # noqa: E731
        return ws.land_queue(ws.configured(CONFIG + LAND, tmp_path, now=NOW), "main", list(prs), read, windowed)

    found = queued(pr(5, QUEUED_LABEL))
    assert found.entries[5].title == "Five" and found.window is opened and asked == [(tmp_path, "main", NOW)]
    assert queued(pr(5)) is None and len(asked) == 1  # nothing queued: the window isn't read


def test_s056_10_a_queued_pull_request_whose_label_events_dont_add_it_stops_the_watch(ws: ModuleType) -> None:
    events = {"nodes": [{"createdAt": "2026-10-27T08:00:00Z", "label": {"name": "other"}}]}
    answer = {"data": {"repository": {"n5": {"title": "Five", "timelineItems": events}}}}
    with pytest.raises(
        ws.Refused, match="o/r#5 carries rollout:queued but none of its newest 100 label events"
    ) as raised:
        ws.queued_since("o/r", [5], QUEUED_LABEL, lambda cmd: json.dumps(answer))
    # Q-1: the message names the fix, a label event the read can find
    assert str(raised.value).endswith("remove rollout:queued from o/r#5 and add it again")
