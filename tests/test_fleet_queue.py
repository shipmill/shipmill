"""github-ship-watch's maintainer queue (spec S-069): fleet.py queue, from a fake gh"""

import datetime as dt
import importlib.util
import json
import re
import subprocess
import sys
import threading
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.scripts import chains
from shipmill.scripts import fleet as package_fleet

from . import intake_out, items, plans, questions, threads, watch_out
from .triage_out import answering

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "github-ship-watch" / "scripts"
NOW = dt.datetime(2026, 11, 19, 12, 0, tzinfo=dt.timezone.utc)  # noqa: UP017 (runs under 3.10 too)
MARKER = "<!-- shipmill:needs-decision -->"
BOT = "shipmill-app[bot]"

# each script a fleet read ran as a child, by its file's name, and the shipmill command it runs as
# in a child since spec 148 (S-148-9): the package's own commands, no path to a script
CHILDREN = {
    "watch_state.py": package_fleet.WATCH_STATE,
    "metrics.py": package_fleet.METRICS,
    "triage_state.py": package_fleet.TRIAGE_STATE,
    "intake_state.py": package_fleet.INTAKE_STATE,
    "chains.py": package_fleet.CHAINS,
}


def child(cmd: Sequence[str]) -> tuple[str, list[str]]:
    """The script a fleet child command runs, by its file's name, and its arguments; ("", []) for
    any other command, such as gh's"""
    for name, prefix in CHILDREN.items():
        if tuple(cmd[: len(prefix)]) == prefix:
            return name, list(cmd[len(prefix) :])
    return "", []


def runs(cmd: Sequence[str], name: str, *first: str) -> bool:
    """Whether cmd runs the script name, its arguments starting with first"""
    step, args = child(cmd)
    return step == name and args[: len(first)] == list(first)


def load_script(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"queue_{name}", SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def fl() -> ModuleType:
    return load_script("fleet")


def proc(code: int, out: str = "", err: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, out, err)


def ago(**delta: int) -> str:
    return (NOW - dt.timedelta(**delta)).strftime("%Y-%m-%dT%H:%M:%SZ")


def comment(body: str, author: str = "amy", association: str = "OWNER", at: str = "") -> dict[str, Any]:
    bot = author.endswith("[bot]")
    who = {"__typename": "Bot" if bot else "User", "login": author.removesuffix("[bot]")}
    return {"author": who, "authorAssociation": association, "body": body, "createdAt": at or ago(days=9)}


def item(
    number: int,
    title: str,
    *,
    pr: bool = False,
    author: str = "amy",
    association: str = "OWNER",
    labels: Sequence[str] = (),
    comments: Sequence[dict[str, Any]] = (),
    labelled: Sequence[tuple[str, str]] = (),
    created: str = "",
    state: str = "OPEN",
    closed: str | None = None,
) -> dict[str, Any]:
    """An open item as GitHub's GraphQL gives it, each person's typed comment read by the App as a
    session reads it (threads.read_typed, spec 160 section 3)"""
    bot = author.endswith("[bot]")
    node = {
        "__typename": "PullRequest" if pr else "Issue",
        "number": number,
        "title": title,
        "url": f"https://github.com/o/r/{'pull' if pr else 'issues'}/{number}",
        "state": state,
        "createdAt": created or ago(days=30),
        "closedAt": closed,
        "body": "",
        "authorAssociation": association,
        "author": {"__typename": "Bot" if bot else "User", "login": author.removesuffix("[bot]")},
        "labels": {"nodes": [{"name": n} for n in labels]},
        "comments": {"nodes": list(comments)},
        "timelineItems": {"nodes": [{"createdAt": at, "label": {"name": n}} for n, at in labelled]},
    }
    return threads.read_typed(node, BOT, repo="o/r")


def watch_row(state: str, subject: str, detail: str) -> dict[str, Any]:
    return {"state": state, "subject": subject, "detail": detail, "agent": False, "fix": None}


def asked(number: int, title: str, at: str, **kw: Any) -> dict[str, Any]:
    """An item whose bot question has no reply"""
    question = comment(questions.question("Which one?"), BOT, "NONE", at)
    return item(number, title, labels=["needs-decision"], comments=[question], **kw)


ANSWERING = {
    "watch_state.py": watch_out.answering,
    "triage_state.py": answering,
    "intake_state.py": intake_out.answering,
}


@dataclass
class FakeGh:
    """Answers the clone, watch_state.py, triage_state.py, intake_state.py, gh api user, and gh
    api graphql, recording each call and the folder it ran in. The clone of a repo not in
    undirected holds docs/product.md; intake_state.py --plans fails without it, as
    `shipmill product show` does"""

    watch: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    triage: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    intake: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    github: dict[str, dict[int, dict[str, Any]]] = field(default_factory=dict)
    failing: dict[str, tuple[str, str]] = field(default_factory=dict)  # repo: (step, stderr)
    calls: list[list[str]] = field(default_factory=list)
    folders: dict[tuple[str, str], Path | None] = field(default_factory=dict)  # (script, repo): its cwd
    undirected: set[str] = field(default_factory=set)  # repos with no docs/product.md
    roles: dict[str, str] = field(default_factory=dict)  # repo: what `shipmill roles --flags` prints in its clone
    relayed: dict[str, set[int]] = field(default_factory=dict)  # repo: plans a relayed maintainer answer accepted
    pulls: dict[str, list[dict[str, Any]]] = field(default_factory=dict)  # repo: its open pull requests
    page: int = 0  # pull requests per page of the open pull requests' read; 0 for one page
    configs: dict[str, str] = field(default_factory=dict)  # repo: its clone's .github/shipmill.toml

    def cli(self, cmd: list[str], cwd: Path | None) -> subprocess.CompletedProcess[str]:
        """The pinned CLI's `--repo <clone> roles --flags`, the repo read from the clone's path"""
        assert cmd[-2:] == ["roles", "--flags"], cmd
        clone = Path(cmd[cmd.index("--repo") + 1])
        repo = f"{clone.parent.name}/{clone.name}"
        self.folders["roles", repo] = cwd
        failing = self.failing.get(repo)
        if failing is not None and failing[0] == "roles":
            return proc(2, err=failing[1])
        return proc(0, self.roles.get(repo, "--role maintainer=maint\n"))

    def __call__(self, cmd: Sequence[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        cmd = list(cmd)
        self.calls.append(cmd)
        if cmd[0] == "uvx":
            return self.cli(cmd, cwd)
        if cmd[0] != "gh":
            self.folders[child(cmd)[0], child(cmd)[1][0]] = cwd
        if cmd[:3] == ["gh", "api", "user"]:
            return proc(0, "maint\n")
        if cmd[:3] == ["gh", "repo", "clone"]:
            step, repo = "clone", cmd[3]
        elif cmd[:3] == ["gh", "api", "graphql"]:
            fields = dict(arg.split("=", 1) for arg in cmd[4::2])
            step, repo = "graphql", f"{fields['owner']}/{fields['name']}"
        else:
            step, (repo, *_) = child(cmd)
        failing = self.failing.get(repo)
        if failing is not None and failing[0] == step:
            failed = proc(2 if step != "graphql" else 1, err=failing[1])
            return ANSWERING.get(step, lambda ran: ran)(failed)
        if step == "clone":
            if repo not in self.undirected:
                (Path(cmd[4]) / "docs").mkdir(parents=True)
                (Path(cmd[4]) / "docs" / "product.md").write_text("# Product\n", encoding="utf-8")
            if repo in self.configs:
                (Path(cmd[4]) / ".github").mkdir(parents=True)
                (Path(cmd[4]) / ".github" / "shipmill.toml").write_text(self.configs[repo], encoding="utf-8")
            return proc(0)
        if step == "intake_state.py" and "--plans" in cmd and not (cwd and (cwd / "docs" / "product.md").is_file()):
            return intake_out.answering(proc(2, err="docs/product.md: no such file"))
        scripted = {"watch_state.py": self.watch, "triage_state.py": self.triage, "intake_state.py": self.intake}
        if step in scripted:
            rows = scripted[step].get(repo, [])
            if step == "intake_state.py" and any(a.startswith("maintainer=") for a in cmd):
                # D-68: a relayed answer counts only when the --role flags name the maintainer
                accepted = self.relayed.get(repo, set())
                rows = [{**r, "state": "PLAN_ACCEPTED"} if r.get("number") in accepted else r for r in rows]
            said = proc(0, "".join(json.dumps(r) + "\n" for r in rows))
            return ANSWERING[step](said)
        if "pullRequests(" in fields["query"]:
            pulls = self.pulls.get(repo, [])
            start = int(fields.get("cursor", "0"))
            end = start + self.page if self.page else len(pulls)
            more = {"hasNextPage": end < len(pulls), "endCursor": str(end)}
            found_pulls = {"pullRequests": {"pageInfo": more, "nodes": pulls[start:end]}}
            return proc(0, json.dumps({"data": {"repository": found_pulls}}))
        numbers = [int(n) for n in re.findall(r"\bi(\d+): issueOrPullRequest", fields["query"])]
        found = {f"i{n}": self.github[repo].get(n) for n in numbers}
        return proc(0, json.dumps({"data": {"repository": found}}))


FLEET = """\
[[repos]]
repo = "o/r"

[[repos]]
repo = "o/s"
"""


def run_queue(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str], fake: FakeGh, *flags: str
) -> tuple[int, str]:
    path = tmp_path / "fleet.toml"
    path.write_text(FLEET, encoding="utf-8")
    code = fl.main(["queue", "--fleet", str(path), *flags], runner=fake, clock=lambda: NOW)
    return code, capsys.readouterr().out


def test_s069_1_an_unanswered_question_is_a_row_and_an_answered_one_is_none(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    question = comment(questions.question("Which one?"), BOT, "NONE", ago(days=3))
    reply = comment("Take option 1", "amy", "OWNER", ago(days=1))
    answered = item(6, "Answered", labels=["needs-decision"], comments=[question, reply])  # its reply read
    fake = FakeGh(
        watch={"o/r": [watch_row("NEEDS_DECISION", "o/r", "#5 #6")]},  # #6 answered since the watch read it
        github={"o/r": {5: asked(5, "Pick a name", ago(days=2, hours=3)), 6: answered}},
    )
    code, out = run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT)
    assert code == 1
    assert out.splitlines() == ["o/r QUESTION      #5     answer the needs-decision question: Pick a name (2d 3h)"]
    watch = next(c for c in fake.calls if runs(c, "watch_state.py"))
    assert {"--trusted-only", "--no-host"} <= set(watch) and watch[watch.index("--bot-login") + 1] == BOT


def test_s069_1_an_outsiders_marker_never_times_the_question(fl: ModuleType) -> None:
    node = asked(5, "Pick", ago(days=2))
    node["comments"]["nodes"].append(comment(MARKER, "stranger", "NONE", ago(hours=1)))
    found = fl.queue_item("o/r", fl.QUESTION, node, BOT)
    assert found is not None and found.since == NOW - dt.timedelta(days=2)


def test_s069_1_a_question_with_no_marker_waits_since_its_label(fl: ModuleType) -> None:
    node = item(5, "Parked", labels=["needs-decision"], labelled=[("needs-decision", ago(hours=5))])
    found = fl.queue_item("o/r", fl.QUESTION, node, BOT)
    assert found is not None and found.since == NOW - dt.timedelta(hours=5)


def person(number: int, state: str, people: Sequence[str], since: str, teams: Sequence[str] = ()) -> dict[str, Any]:
    """A triage_state.py --json line of a person's item"""
    line = {"number": number, "state": state, "title": f"Item {number}", "note": f"with @x since {since}"}
    line["assignees"] = list(people)
    if teams:
        line["teams"] = list(teams)
    return line


def persons_fake() -> FakeGh:
    triage = [
        person(7, "WITH_PERSON", ["Maint", "bob"], ago(days=2)),  # the reader, spelled in another case
        person(8, "WITH_PERSON", ["bob"], ago(days=3)),  # only another login
        person(9, "WITH_PERSON", [], ago(days=4), teams=["@o/ops"]),  # only a team
        person(10, "HANDOFF_DUE", ["maint"], ago(days=5)),  # not handed off yet: not with the person
        {"number": 11, "state": "NEW", "title": "New", "note": ""},
    ]
    return FakeGh(
        triage={"o/r": triage},
        github={"o/r": {n: item(n, f"Item {n}") for n in (7, 8, 9, 10, 11)}},
    )


def test_s069_2_a_with_person_item_assigned_to_the_reader_is_your_item(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = persons_fake()
    code, out = run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT)
    assert code == 1
    assert out.splitlines() == ["o/r YOUR_ITEM     #7     do your item: Item 7 (2d 0h)"]  # since the hand-off
    assert sum(c[:3] == ["gh", "api", "user"] for c in fake.calls) == 1  # the reader: gh api user's login, once
    triage = next(c for c in fake.calls if runs(c, "triage_state.py"))
    assert {"--json", "--trusted-only"} <= set(triage) and triage[triage.index("--bot-login") + 1] == BOT
    graphql = next(c for c in fake.calls if c[:3] == ["gh", "api", "graphql"])
    assert re.findall(r"\bi(\d+): issueOrPullRequest", graphql[4]) == ["7"]  # the others are never read


def test_s069_2_the_reader_is_the_login_flag_before_gh(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = persons_fake()
    code, out = run_queue(fl, tmp_path, capsys, fake, "--login", "bob")
    assert code == 1
    assert out.splitlines() == [
        "o/r YOUR_ITEM     #8     do your item: Item 8 (3d 0h)",
        "o/r YOUR_ITEM     #7     do your item: Item 7 (2d 0h)",
    ]
    assert not any(c[:3] == ["gh", "api", "user"] for c in fake.calls)


def test_s069_2_a_with_person_line_without_assignees_or_since_stops_the_run(fl: ModuleType) -> None:
    with pytest.raises(fl.Refused, match="without its assignees"):
        fl.person_items(json.dumps({"number": 7, "state": "WITH_PERSON", "note": "with @a since x"}), "o/r", "a")
    line = {"number": 7, "state": "WITH_PERSON", "note": "with @a", "assignees": ["a"]}
    with pytest.raises(fl.Refused, match="without its since"):
        fl.person_items(json.dumps(line), "o/r", "a")


def intake_line(number: int | None, state: str, kind: str = "opportunity") -> dict[str, Any]:
    """An intake_state.py --json line: an opportunity's, or a plan or goal row's"""
    if kind == "opportunity":
        return {"number": number, "kind": kind, "state": state, "title": "t", "thumbs": 0, "members": [], "note": ""}
    return {"goal": "G-1", "kind": kind, "number": number, "state": state, "title": "t", "note": "", "author": BOT}


def test_s069_3_open_opportunities_plans_and_unreasoned_declines_are_rows_and_no_other_state(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    revisions = [
        comment(plans.revised(1, "new plan"), BOT, "NONE", ago(days=6)),
        comment(plans.revised(2, "not the App's"), "stranger", "NONE", ago(days=1)),
    ]
    fake = FakeGh(
        intake={
            "o/r": [
                {"autonomy": "propose"},
                intake_line(20, "OPPORTUNITY_OPEN"),
                intake_line(21, "ACCEPTED"),
                intake_line(22, "HANDED_OFF"),
                intake_line(23, "DECLINED"),
                intake_line(24, "NO_REASON"),
                intake_line(25, "OPPORTUNITY_OPEN"),  # an outsider's opportunity
                {"number": 26, "kind": "issue", "state": "NEW_FEEDBACK", "title": "t", "thumbs": 0, "members": []},
                intake_line(None, "PLAN_DUE", "goal"),
                intake_line(30, "PLAN_OPEN", "plan"),
                intake_line(31, "PLAN_ACCEPTED", "plan"),
            ]
        },
        github={
            "o/r": {
                20: item(20, "Export to CSV", created=ago(days=9)),
                24: item(24, "Dark mode", state="CLOSED", created=ago(days=20), closed=ago(hours=7)),
                25: item(25, "Stranger's", author="stranger", association="NONE", created=ago(days=12)),
                30: item(30, "Plan for G-1", author=BOT, association="NONE", comments=revisions, created=ago(days=8)),
            }
        },
    )
    code, out = run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT)
    assert code == 1
    assert out.splitlines() == [
        "o/r OPPORTUNITY   #20    accept or decline the opportunity: Export to CSV (9d 0h)",
        "o/r PLAN          #30    answer the goal plan: Plan for G-1 (6d 0h)",  # since the App's newest revision
        "o/r NO_REASON     #24    record why the opportunity was declined: Dark mode (7h)",  # since the close
    ]
    intake = next(c for c in fake.calls if runs(c, "intake_state.py"))
    assert {"--plans", "--json"} <= set(intake) and intake[intake.index("--bot-login") + 1] == BOT
    clone = next(c for c in fake.calls if c[:3] == ["gh", "repo", "clone"] and c[3] == "o/r")
    assert fake.folders["intake_state.py", "o/r"] == Path(clone[4])  # in the clone, where it reads the direction
    graphql = next(c for c in fake.calls if c[:3] == ["gh", "api", "graphql"])
    assert re.findall(r"\bi(\d+): issueOrPullRequest", graphql[4]) == ["20", "24", "25", "30"]


def test_s069_3_a_repo_with_no_direction_reads_its_opportunities_without_plans(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeGh(
        watch={"o/r": [watch_row("NEEDS_DECISION", "o/r", "#5")]},
        intake={"o/r": [intake_line(20, "OPPORTUNITY_OPEN")]},
        github={"o/r": {5: asked(5, "Pick", ago(hours=2)), 20: item(20, "Export to CSV", created=ago(days=9))}},
        undirected={"o/r", "o/s"},
    )
    code, out = run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT)
    assert code == 1
    assert out.splitlines() == [
        "o/r OPPORTUNITY   #20    accept or decline the opportunity: Export to CSV (9d 0h)",
        "o/r QUESTION      #5     answer the needs-decision question: Pick (2h)",
    ]
    intake = [c for c in fake.calls if runs(c, "intake_state.py")]
    assert len(intake) == 2 and not any("--plans" in c for c in intake)  # as the watch: plans only with a direction


def test_the_items_query_asks_github_for_every_field_a_row_reads(fl: ModuleType) -> None:
    asked = set(fl.FIELDS.splitlines()[0].split())
    assert {*fl.ITEM_KEYS, "closedAt"} - {"labels"} <= asked


def test_s069_3_an_unreasoned_decline_reopened_since_is_no_row(fl: ModuleType) -> None:
    assert fl.queue_item("o/r", fl.NO_REASON, item(24, "Reopened"), BOT) is None
    assert fl.queue_item("o/r", fl.OPPORTUNITY, item(20, "Closed", state="CLOSED", closed=ago(hours=1)), BOT) is None


def test_s069_6_an_opportunity_or_person_item_in_question_is_only_a_question(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeGh(
        watch={"o/r": [watch_row("NEEDS_DECISION", "o/r", "#20 #7")]},
        triage={"o/r": [person(7, "WITH_PERSON", ["maint"], ago(days=2))]},
        intake={"o/r": [intake_line(20, "OPPORTUNITY_OPEN")]},
        github={"o/r": {20: asked(20, "Opportunity", ago(hours=2)), 7: asked(7, "Item", ago(hours=1))}},
    )
    _, out = run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT)
    assert [line.split()[1] for line in out.splitlines()] == ["QUESTION", "QUESTION"]


def test_s096_13_a_partially_accepted_plan_is_no_row_and_an_asked_unclear_accept_is_only_a_question(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    partial = {**intake_line(30, "PLAN_ACCEPTED", "plan"), "note": "dropped: W-2", "kept": ["W-1"], "dropped": ["W-2"]}
    filed = {**intake_line(31, "PLAN_FILED", "plan"), "note": "dropped: W-2", "kept": ["W-1"], "dropped": ["W-2"]}
    unclear = {**intake_line(32, "PLAN_OPEN", "plan"), "note": "unclear accept asked"}
    fake = FakeGh(
        watch={"o/r": [watch_row("NEEDS_DECISION", "o/r", "#32")]},
        intake={"o/r": [{"autonomy": "propose"}, partial, filed, unclear]},
        github={"o/r": {32: asked(32, "Plan for G-1", ago(hours=4), author=BOT, association="NONE")}},
    )
    code, out = run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT)
    assert code == 1
    assert out.splitlines() == ["o/r QUESTION      #32    answer the needs-decision question: Plan for G-1 (4h)"]
    assert fl.intake_items("\n".join(json.dumps(r) for r in (partial, filed)), "o/r") == {}
    graphql = next(c for c in fake.calls if c[:3] == ["gh", "api", "graphql"])
    assert re.findall(r"\bi(\d+): issueOrPullRequest", graphql[4]) == ["32"]  # the accepted plans are never read


SPEC_QUESTION = questions.question(
    "approve this spec?",
    ("Take every recommendation: merge it as it stands", "Change some: say which"),
    to="maint",
)


def pull(
    number: int,
    title: str,
    *,
    body: str = items.spec_pull("#3", "## Decisions for you\n"),  # as spec open writes it
    draft: bool = False,
    comments: Sequence[dict[str, Any]] = (),
    files: Sequence[str] = ("docs/specs/090-a-spec.md",),
    more_files: bool = False,
    ready: str | None = None,
    author: str = BOT,
    association: str = "NONE",
) -> dict[str, Any]:
    """An open pull request as the open pull requests' read gives it, the App's by default"""
    node = item(number, title, pr=True, author=author, association=association, comments=comments)
    node["body"] = body
    node["isDraft"] = draft
    node["comments"]["pageInfo"] = {"hasPreviousPage": False}
    node["files"] = {"pageInfo": {"hasNextPage": more_files}, "nodes": [{"path": p} for p in files]}
    node["timelineItems"] = {"nodes": [{"createdAt": ready}] if ready else []}
    del node["labels"]
    return node


def spec_question(at: str, *answers: dict[str, Any]) -> list[dict[str, Any]]:
    """The App's approval question on a spec pull request, then the replies"""
    return [comment(SPEC_QUESTION, BOT, "NONE", at), *answers]


def decided_comment(zone: str, author: str = BOT, association: str = "NONE") -> dict[str, Any]:
    body = questions.decided(zone, dt.datetime(2026, 11, 20, tzinfo=dt.UTC), "approved the spec", head="a" * 40)
    return comment(body, author, association, ago(days=1))


def test_s069_4_an_open_spec_pull_request_nothing_lands_is_a_row(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    takes = comment("1", "amy", "OWNER", ago(days=2))
    pulls = [
        pull(40, "Spec 090: export", ready=ago(days=4)),  # waiting since it was marked ready
        pull(41, "Draft spec", draft=True),
        pull(42, "Not a spec", body="Fixes #3\n\nSpec for #3"),  # no `item spec_for=` pair: prose names nothing
        pull(43, "Asked, unanswered", comments=spec_question(ago(days=3))),  # a question holds it
        pull(44, "Approved by an answer", comments=spec_question(ago(days=3), takes)),
        pull(45, "Approved at notify", comments=[decided_comment("accepted-spec")]),
        pull(
            46, "Decided, edits the direction", comments=[decided_comment("accepted-spec")], files=("docs/product.md",)
        ),
        pull(
            47,
            "Answered, edits a moved section",
            comments=spec_question(ago(days=3), takes),
            files=("docs/product/u.md",),
        ),
        pull(
            48,
            "Relayed approval",
            comments=spec_question(
                ago(days=3), comment(questions.relay(1, by="maint", asked_body=SPEC_QUESTION), BOT, "NONE")
            ),
        ),
        pull(49, "Too many files to rule out", comments=[decided_comment("accepted-spec")], more_files=True),
        pull(50, "A stranger's spec", author="stranger", association="NONE"),
    ]
    fake = FakeGh(pulls={"o/r": pulls}, page=4)
    code, out = run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT)
    assert code == 1
    asked = "merge the spec pull request"
    assert out.splitlines() == [
        f"o/r SPEC_TO_MERGE #46    {asked}: Decided, edits the direction (30d 0h)",  # since its opening
        f"o/r SPEC_TO_MERGE #47    {asked}: Answered, edits a moved section (30d 0h)",
        f"o/r SPEC_TO_MERGE #49    {asked}: Too many files to rule out (30d 0h)",
        f"o/r SPEC_TO_MERGE #40    {asked}: Spec 090: export (4d 0h)",
    ]
    reads = [c for c in fake.calls if c[:3] == ["gh", "api", "graphql"] and "pullRequests(" in c[4]]
    assert [c[10] if len(c) > 9 else None for c in reads if "owner=o" in c and "name=r" in c] == [
        None,
        "cursor=4",
        "cursor=8",
    ]  # every page of the open pull requests


def test_s069_4_an_untrusted_answer_or_decided_comment_never_lands_a_spec(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    changes = comment("2", "amy", "OWNER", ago(days=2))  # the maintainer changes a recommendation
    stranger = comment("1", "stranger", "NONE", ago(days=1))  # an outsider takes it after
    pulls = [
        pull(60, "Changed, then a stranger's 1", comments=spec_question(ago(days=3), changes, stranger)),
        pull(61, "A person's decided comment", comments=[decided_comment("accepted-spec", "amy", "OWNER")]),
        pull(62, "The App decided another zone", comments=[decided_comment("scope")]),
        pull(
            63,
            "A relay naming no maintainer",
            comments=spec_question(
                ago(days=3), changes, comment(questions.relay(1, by="bob", asked_body=SPEC_QUESTION), BOT, "NONE")
            ),
        ),
    ]
    fake = FakeGh(pulls={"o/r": pulls})
    code, out = run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT)
    assert code == 1
    assert [line.split()[2] for line in out.splitlines()] == ["#60", "#61", "#62", "#63"]


def test_s069_4_a_spec_pull_request_in_question_is_only_a_question(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    held = asked(70, "Spec 091", ago(hours=2), pr=True)
    fake = FakeGh(
        watch={"o/r": [watch_row("NEEDS_DECISION", "o/r", "#70")]},
        github={"o/r": {70: held}},
        pulls={"o/r": [pull(70, "Spec 091", author="amy", association="OWNER")]},
    )
    _, out = run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT)
    assert [line.split()[1:3] for line in out.splitlines()] == [["QUESTION", "#70"]]


def test_s069_4_without_a_bot_login_no_decided_comment_counts(fl: ModuleType) -> None:
    node = pull(80, "Decided", author="amy", association="OWNER", comments=[decided_comment("accepted-spec")])
    assert fl.spec_item("o/r", node, BOT, frozenset({"maint"})) is None
    found = fl.spec_item("o/r", node, None, frozenset({"maint"}))
    assert found is not None and found.kind == fl.SPEC_TO_MERGE


def test_s069_4_a_failed_pull_requests_read_is_a_repo_error(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeGh(pulls={"o/r": [pull(40, "Spec")]}, failing={"o/s": ("graphql", "error: HTTP 502\nmore")})
    code, out = run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT)
    assert code == 2
    assert out.splitlines()[-1] == "o/s REPO_ERROR gh api graphql: error: HTTP 502"


def test_s069_5_a_pull_request_to_merge_and_a_proposal_are_rows(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeGh(
        watch={
            "o/r": [
                watch_row("PRS_PARKED", "o/r", "WITH_PERSON #4 (@a); TO_MERGE #12"),
                watch_row("PROMOTION_DUE", "production", "#20 v1.2.0: gh workflow run operate.yml -f approve=prod"),
                watch_row("PROMOTION_DUE", "staging", "would promote v1.2.0, but operate.yml has no schedule; x"),
            ]
        },
        github={
            "o/r": {
                12: item(
                    12,
                    "Fix the thing",
                    pr=True,
                    labels=["shipmill-ready"],
                    labelled=[("shipmill-ready", ago(days=4)), ("shipmill-ready", ago(minutes=12))],
                ),
                20: item(20, "Ready to promote v1.2.0 to production", created=ago(hours=5)),
            }
        },
    )
    code, out = run_queue(fl, tmp_path, capsys, fake)
    assert code == 1
    assert out.splitlines() == [
        "o/r PROMOTION     #20    approve the promotion: Ready to promote v1.2.0 to production (5h)",
        "o/r TO_MERGE      #12    merge the pull request: Fix the thing (12m)",
    ]
    graphql = [c for c in fake.calls if c[:3] == ["gh", "api", "graphql"] and "issueOrPullRequest" in c[4]]
    assert len(graphql) == 1  # one batched read for the repo's items


def test_s069_6_an_item_in_question_is_in_no_other_row(fl: ModuleType) -> None:
    rows = [
        fl.Row("PRS_PARKED", "o/r", "TO_MERGE #12 #13"),
        fl.Row("NEEDS_DECISION", "o/r", "#12 #3"),
        fl.Row("PROMOTION_DUE", "prod", "#3 v1: approve"),
    ]
    assert fl.wanted(rows) == {12: fl.QUESTION, 13: fl.TO_MERGE, 3: fl.QUESTION}


def test_s069_7_rows_from_several_repos_print_in_one_list_oldest_first(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeGh(
        watch={
            "o/r": [watch_row("NEEDS_DECISION", "o/r", "#1 #2")],
            "o/s": [watch_row("NEEDS_DECISION", "o/s", "#9")],
        },
        github={
            "o/r": {1: asked(1, "Newest", ago(minutes=40)), 2: asked(2, "Tied", ago(days=1))},
            "o/s": {9: asked(9, "Oldest", ago(days=3, hours=4))},
        },
    )
    fake.github["o/s"][8] = asked(8, "Tied too", ago(days=1))
    fake.watch["o/s"][0]["detail"] = "#8 #9"
    code, out = run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT)
    assert code == 1
    assert out.splitlines() == [
        "o/s QUESTION      #9     answer the needs-decision question: Oldest (3d 4h)",
        "o/r QUESTION      #2     answer the needs-decision question: Tied (1d 0h)",  # a tie: the fleet file's order
        "o/s QUESTION      #8     answer the needs-decision question: Tied too (1d 0h)",
        "o/r QUESTION      #1     answer the needs-decision question: Newest (40m)",
    ]


def test_s069_8_json_is_one_object_in_the_tables_order(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeGh(
        watch={"o/r": [watch_row("NEEDS_DECISION", "o/r", "#1 #2")]},
        github={"o/r": {1: asked(1, "New", ago(minutes=5)), 2: asked(2, "Old", ago(hours=2))}},
        failing={"o/s": ("clone", "GraphQL: Could not resolve to a Repository\nmore")},
    )
    code, out = run_queue(fl, tmp_path, capsys, fake, "--json", "--bot-login", BOT)
    assert code == 2
    found = json.loads(out)
    assert found["login"] == "maint"
    assert [i["number"] for i in found["items"]] == [2, 1]
    assert found["items"][0] == {
        "repo": "o/r",
        "kind": "QUESTION",
        "number": 2,
        "url": "https://github.com/o/r/issues/2",
        "asked": "answer the needs-decision question",
        "title": "Old",
        "since": ago(hours=2),
        "waited_minutes": 120,
    }
    assert found["errors"] == [
        {"repo": "o/s", "step": "gh repo clone", "error": "GraphQL: Could not resolve to a Repository"}
    ]


def test_s069_8_login_comes_from_the_flag_before_gh(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeGh()
    code, out = run_queue(fl, tmp_path, capsys, fake, "--json", "--login", "amy")
    assert code == 0 and json.loads(out) == {"login": "amy", "items": [], "errors": []}
    assert ["gh", "api", "user", "--jq", ".login"] not in fake.calls


def test_s069_9_an_outsiders_item_is_in_no_row(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeGh(
        watch={
            "o/r": [
                watch_row("NEEDS_DECISION", "o/r", "#1 #2 #3"),
                watch_row("PROMOTION_DUE", "prod", "#4 v1: approve"),
            ]
        },
        github={
            "o/r": {
                1: asked(1, "Outsider", ago(hours=1), author="stranger", association="CONTRIBUTOR"),
                2: asked(2, "The App's", ago(hours=2), author=BOT, association="NONE"),
                3: asked(3, "A member's", ago(hours=3), author="bob", association="MEMBER"),
                4: item(4, "Ready to promote v1 to prod", author="stranger", association="NONE"),
            }
        },
    )
    _, out = run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT)
    assert [line.split()[2] for line in out.splitlines()] == ["#3", "#2"]
    _, out = run_queue(fl, tmp_path, capsys, fake)  # without --bot-login, the App's item is an outsider's
    assert [line.split()[2] for line in out.splitlines()] == ["#3"]


def test_s069_5_a_promotion_the_app_opened_is_a_row(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """#1371: operate.yml opens its "Ready to promote" issue as the App when the caller passes
    its key, so the proposal is the --bot-login's and a PROMOTION row; one the workflow token
    opened stays out, as S-069-9 and D-30 keep github-actions[bot] untrusted"""
    fake = FakeGh(
        watch={
            "o/r": [
                watch_row("PROMOTION_DUE", "production", "#20 v1.2.0: gh workflow run operate.yml -f approve=prod"),
                watch_row("PROMOTION_DUE", "staging", "#21 v1.2.0rc1: gh workflow run operate.yml -f approve=staging"),
            ]
        },
        github={
            "o/r": {
                20: item(20, "Ready to promote v1.2.0 to production", author=BOT, association="NONE"),
                21: item(21, "Ready to deploy v1.2.0rc1 to staging", author="github-actions[bot]", association="NONE"),
            }
        },
    )
    code, out = run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT)
    assert code == 1
    assert [line.split()[1:3] for line in out.splitlines()] == [["PROMOTION", "#20"]]


def test_s069_10_a_failed_repo_is_one_repo_error_line_and_the_rest_print(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    steps = ["watch_state.py", "triage_state.py", "intake_state.py", "graphql"]
    for step, named in [(s, "gh api graphql" if s == "graphql" else s) for s in steps]:
        fake = FakeGh(
            watch={
                "o/r": [watch_row("NEEDS_DECISION", "o/r", "#1")],
                "o/s": [watch_row("NEEDS_DECISION", "o/s", "#2")],
            },
            github={"o/r": {1: asked(1, "Fine", ago(hours=1))}, "o/s": {2: asked(2, "Unread", ago(hours=2))}},
            failing={"o/s": (step, "error: HTTP 502\nsecond line")},
        )
        code, out = run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT)
        assert code == 2
        assert out.splitlines() == [
            "o/r QUESTION      #1     answer the needs-decision question: Fine (1h)",
            f"o/s REPO_ERROR {named}: error: HTTP 502",
        ]


def test_s069_11_exit_0_on_an_empty_queue_and_1_with_a_row(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeGh(watch={"o/r": [watch_row("PRS_OPEN", "o/r", "#4")]})
    code, out = run_queue(fl, tmp_path, capsys, fake)
    assert (code, out) == (0, "nothing waits on the maintainer\n")
    fake.watch["o/r"].append(watch_row("NEEDS_DECISION", "o/r", "#1"))
    fake.github["o/r"] = {1: asked(1, "Asked", ago(hours=1))}
    assert run_queue(fl, tmp_path, capsys, fake)[0] == 1


@pytest.mark.parametrize("text", ["# nothing yet\n", '[[repos]]\nrepo = "o/r"\n\n[[repos]]\nrepo = "O/R"\n'])
def test_s069_11_a_fleet_file_report_refuses_queue_refuses_alike(fl: ModuleType, tmp_path: Path, text: str) -> None:
    path = tmp_path / "fleet.toml"
    path.write_text(text, encoding="utf-8")
    messages = []
    for command in ("report", "queue"):
        fake = FakeGh()
        with pytest.raises(SystemExit) as refused:
            fl.main([command, "--fleet", str(path)], runner=fake, clock=lambda: NOW)
        assert refused.value.code == 2 and fake.calls == []
        messages.append(str(refused.value))
    assert messages[0] == messages[1]


def test_s069_12_queue_makes_only_reads_on_github(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeGh(
        watch={"o/r": [watch_row("NEEDS_DECISION", "o/r", "#1"), watch_row("PRS_PARKED", "o/r", "TO_MERGE #2")]},
        github={"o/r": {1: asked(1, "A", ago(hours=1)), 2: item(2, "B", pr=True, labels=["shipmill-ready"])}},
    )
    run_queue(fl, tmp_path, capsys, fake)
    gh = [c for c in fake.calls if c[0] == "gh"]
    assert {tuple(c[:3]) for c in gh} == {("gh", "api", "user"), ("gh", "repo", "clone"), ("gh", "api", "graphql")}
    for call in gh:
        assert not {"-X", "--method", "--input"} & set(call)
        assert not any(arg.startswith("query=mutation") for arg in call)
        if call[:3] == ["gh", "api", "graphql"]:
            assert next(a for a in call if a.startswith("query=")).startswith("query=query(")
    others = [c for c in fake.calls if c[0] not in ("gh", "uvx")]
    scripts = {"watch_state.py", "triage_state.py", "intake_state.py"}  # each reads only (D-55)
    assert {child(c)[0] for c in others} == scripts
    assert all(c[-2:] == ["roles", "--flags"] for c in fake.calls if c[0] == "uvx")  # the CLI only reads the roles


def role_values(cmd: list[str]) -> list[str]:
    return [cmd[i + 1] for i, arg in enumerate(cmd) if arg == "--role"]


def test_1409_both_state_scripts_carry_the_clones_roles(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeGh(roles={"o/r": "--role maintainer=amy,@o/core --role reviewer=bob\n"}, undirected={"o/s"})
    code, _ = run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT)
    assert code == 0
    clone = next(c for c in fake.calls if c[:3] == ["gh", "repo", "clone"] and c[3] == "o/r")
    cli = [c for c in fake.calls if c[0] == "uvx"]
    assert len(cli) == 2  # one roles read per repo
    assert cli[0] == [*fl.shipmill_cli(), "--repo", clone[4], "roles", "--flags"]  # the pinned CLI, as the watch's
    assert fake.folders["roles", "o/r"] == Path(clone[4])  # in the clone, whose [agents.roles] it reads

    def script(name: str, repo: str) -> list[str]:
        return next(c for c in fake.calls if runs(c, name, repo))

    assert role_values(script("triage_state.py", "o/r")) == ["maintainer=amy,@o/core", "reviewer=bob"]
    assert role_values(script("intake_state.py", "o/r")) == ["maintainer=amy,@o/core", "reviewer=bob"]
    assert role_values(script("triage_state.py", "o/s")) == ["maintainer=maint"]
    assert role_values(script("intake_state.py", "o/s")) == []  # no --plans: intake_state.py takes --role only with it


def test_1409_a_roles_read_that_fails_is_a_repo_error_and_never_a_queue_without_roles(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    unread = "error: [agents.roles] maintainer lists nobody, so the maintainer is the host's gh login: HTTP 401"
    fake = FakeGh(
        watch={"o/r": [watch_row("NEEDS_DECISION", "o/r", "#1")], "o/s": [watch_row("NEEDS_DECISION", "o/s", "#2")]},
        github={"o/r": {1: asked(1, "Fine", ago(hours=1))}, "o/s": {2: asked(2, "Unread", ago(hours=2))}},
        failing={"o/s": ("roles", f"{unread}\nsecond line")},
    )
    code, out = run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT)
    assert code == 2
    assert out.splitlines() == [
        "o/r QUESTION      #1     answer the needs-decision question: Fine (1h)",
        f"o/s REPO_ERROR shipmill roles --flags: {unread}",
    ]
    assert not [
        c for c in fake.calls if c[0] not in ("gh", "uvx") and child(c)[1][:1] == ["o/s"]
    ]  # no script ran without roles


def test_1409_a_plan_the_maintainer_answered_through_a_relay_leaves_the_queue(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plan = item(30, "Plan for G-1", author=BOT, association="NONE", created=ago(days=8))
    fake = FakeGh(intake={"o/r": [intake_line(30, "PLAN_OPEN", "plan")]}, github={"o/r": {30: plan}})
    assert run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT)[0] == 1  # unanswered: a PLAN row
    fake.relayed["o/r"] = {30}  # the session relayed the maintainer's accept (D-68)
    assert run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT) == (0, "nothing waits on the maintainer\n")


@pytest.mark.parametrize("text", ["", "\n", "maintainer=amy\n", "--role\n", "--role maintainer=amy --flag x\n"])
def test_1409_roles_output_that_isnt_role_flags_stops_the_run(fl: ModuleType, text: str) -> None:
    assert fl.role_values("--role maintainer=amy --role reviewer=@o/core\n", "o/r") == [
        "maintainer=amy",
        "reviewer=@o/core",
    ]
    with pytest.raises(fl.Refused, match="shipmill roles --flags for o/r printed"):
        fl.role_values(text, "o/r")


def test_s069_13_the_fleet_section_documents_the_queue_its_rows_and_a_routine(fl: ModuleType) -> None:
    skill = (SCRIPTS.parent / "SKILL.md").read_text(encoding="utf-8")
    fleet = re.search(r"^## Fleet\n(.*?)^## ", skill, re.MULTILINE | re.DOTALL)
    assert fleet is not None
    section = fleet.group(1)
    assert "`scripts/fleet.py queue --fleet <file>" in section
    for kind in fl.ASKED:
        assert f"- `{kind}`: " in section, kind
    routine = re.findall(r"```text\n(.*?)```", section, re.DOTALL)
    assert any("script fleet queue --fleet" in block and "oldest first" in block for block in routine)  # S-148-3


def test_waited_text_reads_days_hours_and_minutes(fl: ModuleType) -> None:
    assert [fl.waited_text(m) for m in (0, 12, 59, 60, 5 * 60 + 59, 24 * 60, 3 * 24 * 60 + 4 * 60 + 7)] == [
        "0m",
        "12m",
        "59m",
        "1h",
        "5h",
        "1d 0h",
        "3d 4h",
    ]


def test_a_closed_item_or_one_whose_label_came_off_is_no_row(fl: ModuleType) -> None:
    assert fl.queue_item("o/r", fl.QUESTION, asked(1, "Closed", ago(hours=1), state="CLOSED"), None) is None
    assert fl.queue_item("o/r", fl.TO_MERGE, item(2, "Unlabelled", pr=True), None) is None
    assert fl.queue_item("o/r", fl.QUESTION, item(3, "No label"), None) is None


def upstream_line(number: int, state: str) -> dict[str, Any]:
    """A triage_state.py --json line of an upstream report"""
    return {"number": number, "state": state, "title": f"Report {number}", "note": "no coordinator"}


# proves: S-069-14
def test_1487_an_unowned_upstream_report_waits_on_the_maintainer_until_linked_or_assigned(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    unowned = item(5, "Index missing upstream", labels=["upstream"], labelled=[("upstream", ago(days=6))])
    fake = FakeGh(
        triage={"o/r": [upstream_line(5, "UPSTREAM_UNOWNED"), upstream_line(6, "UPSTREAM")]},  # #6 linked or assigned
        github={"o/r": {5: unowned, 6: item(6, "Routed", labels=["upstream"])}},
    )
    code, out = run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT)
    assert code == 1
    assert out.splitlines() == ["o/r UPSTREAM      #5     report it where it belongs: Index missing upstream (6d 0h)"]
    graphql = next(c for c in fake.calls if c[:3] == ["gh", "api", "graphql"])
    assert re.findall(r"\bi(\d+): issueOrPullRequest", graphql[4]) == ["5"]  # the routed one is never read
    # once linked or assigned, triage reads it UPSTREAM: no row
    fake.triage["o/r"] = [upstream_line(5, "UPSTREAM")]
    assert run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT) == (0, "nothing waits on the maintainer\n")


# proves: S-069-14
def test_1487_an_unowned_report_whose_label_came_off_is_no_row(fl: ModuleType) -> None:
    assert fl.queue_item("o/r", fl.UPSTREAM, item(5, "Relabelled"), BOT) is None
    found = fl.queue_item("o/r", fl.UPSTREAM, item(5, "No label event", labels=["upstream"], created=ago(days=2)), BOT)
    assert found is not None and found.since == NOW - dt.timedelta(days=2)  # since its opening


# proves: S-069-14
def test_1487_in_a_component_triage_reads_with_the_clones_home(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeGh(configs={"o/r": '[product]\nhome = "acme/product"\n'})
    run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT)

    def triage(repo: str) -> list[str]:
        return next(c for c in fake.calls if runs(c, "triage_state.py", repo))

    cmd = triage("o/r")
    assert cmd[cmd.index("--home") + 1] == "acme/product"  # the coordinator's ROUTE_DUE takes its reports up
    assert "--home" not in triage("o/s")  # no [product] home: none


# proves: S-069-14
def test_1487_in_a_home_repo_triage_reads_with_the_repo_itself_as_home(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # the home repo's config sets [product] repos, not home: its coordinator routes its own
    # reports (upstream_state.py's ROUTE_DUE), so none is the maintainer's UPSTREAM row
    fake = FakeGh(configs={"o/r": '[product]\nrepos = ["o/s"]\n', "o/s": "[product]\nstandalone = true\n"})
    run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT)

    def triage(repo: str) -> list[str]:
        return next(c for c in fake.calls if runs(c, "triage_state.py", repo))

    cmd = triage("o/r")
    assert cmd[cmd.index("--home") + 1] == "o/r"
    assert "--home" not in triage("o/s")  # a repo that stands alone: no coordinator


@dataclass
class Garbled(FakeGh):
    """A FakeGh whose given step, for one repo, exits 0 printing what fleet can't read (#3446)"""

    garbled: tuple[str, str, str] = ("", "", "")  # (step, repo, what it prints)

    def __call__(self, cmd: Sequence[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        cmd = list(cmd)
        found = super().__call__(cmd, cwd)
        step, repo, text = self.garbled
        return proc(0, text) if self.step_of(cmd) == (step, repo) else found

    @staticmethod
    def step_of(cmd: list[str]) -> tuple[str, str]:
        if cmd[0] == "uvx":
            clone = Path(cmd[cmd.index("--repo") + 1])
            return "roles", f"{clone.parent.name}/{clone.name}"
        if cmd[:3] == ["gh", "api", "graphql"]:
            fields = dict(arg.split("=", 1) for arg in cmd[4::2])
            return "graphql", f"{fields['owner']}/{fields['name']}"
        if cmd[0] == "gh":
            return "", ""
        script, args = child(cmd)
        return script, args[0]


THREE = FLEET + '\n[[repos]]\nrepo = "o/t"\n'


def garbled_fake(step: str, text: str) -> Garbled:
    """Three repos, each with a question; o/s's step prints text"""
    return Garbled(
        watch={repo: [watch_row("NEEDS_DECISION", repo, f"#{n}")] for n, repo in enumerate(("o/r", "o/s", "o/t"), 1)},
        github={
            "o/r": {1: asked(1, "Pick a name", ago(hours=5))},
            "o/s": {2: asked(2, "Pick a port", ago(hours=4))},
            "o/t": {3: asked(3, "Pick a host", ago(hours=3))},
        },
        garbled=(step, "o/s", text),
    )


@pytest.mark.parametrize(
    ("step", "text", "error"),
    [
        ("watch_state.py", "not json", "watch_state.py: error: it printed 'not json', not its result"),
        ("triage_state.py", "not json", "triage_state.py: it printed no result"),
        (
            "intake_state.py",
            "[1]\n",
            "intake_state.py: it printed no result",
        ),
        ("roles", "maintainer=amy\n", "shipmill roles --flags: error: shipmill roles --flags for o/s printed"),
        ("graphql", "not json", "gh api graphql: error: gh api graphql for o/s printed 'not json', not JSON"),
    ],
)
def test_3446_a_repo_whose_check_prints_what_fleet_cant_read_is_one_repo_error_line_in_the_queue(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str], step: str, text: str, error: str
) -> None:
    path = tmp_path / "fleet.toml"
    path.write_text(THREE, encoding="utf-8")
    fake = garbled_fake(step, text)
    code = fl.main(["queue", "--fleet", str(path), "--bot-login", BOT], runner=fake, clock=lambda: NOW)
    lines = capsys.readouterr().out.splitlines()
    assert code == 2
    assert lines[:2] == [
        "o/r QUESTION      #1     answer the needs-decision question: Pick a name (5h)",
        "o/t QUESTION      #3     answer the needs-decision question: Pick a host (3h)",
    ]
    assert len(lines) == 3 and lines[2].startswith(f"o/s REPO_ERROR {error}")
    assert any(runs(c, "watch_state.py", "o/t") for c in fake.calls)  # the repo after it is still read


@pytest.mark.parametrize(
    ("step", "line", "error"),
    [
        (
            "triage_state.py",
            person(7, "WITH_PERSON", ["maint"], "soon"),
            "triage_state.py: error: triage_state.py for o/s printed a time that isn't ISO 8601: 'soon'",
        ),
        (
            "intake_state.py",
            {**intake_line(9, "PLAN_OPEN", "plan"), "hold": {"until": "release", "met_at": "soon"}},
            "intake_state.py: error: intake_state.py for o/s printed a time that isn't ISO 8601: 'soon'",
        ),
    ],
)
def test_3446_a_time_a_repos_check_prints_that_fleet_cant_read_is_its_repo_error_line(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str], step: str, line: dict[str, Any], error: str
) -> None:
    path = tmp_path / "fleet.toml"
    path.write_text(THREE, encoding="utf-8")
    text = json.dumps(line) + "\n"
    printed = answering if step == "triage_state.py" else intake_out.answering
    fake = garbled_fake(step, printed(proc(0, text)).stdout)
    code = fl.main(["queue", "--fleet", str(path), "--bot-login", BOT], runner=fake, clock=lambda: NOW)
    lines = capsys.readouterr().out.splitlines()
    assert code == 2
    assert [line.split()[:2] for line in lines[:2]] == [["o/r", "QUESTION"], ["o/t", "QUESTION"]]
    assert len(lines) == 3 and lines[2].startswith(f"o/s REPO_ERROR {error}")


def test_3446_a_repo_whose_check_prints_what_fleet_cant_read_is_its_repo_error_in_the_overview(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "fleet.toml"
    path.write_text(THREE, encoding="utf-8")
    fake = garbled_fake("watch_state.py", "not json")
    code = fl.main(["overview", "--fleet", str(path), "--bot-login", BOT], runner=fake, clock=lambda: NOW)
    unread = "error: it printed 'not json', not its result"
    assert code == 2  # report and queue each would exit 2
    assert capsys.readouterr().out.splitlines() == [
        "o/r NEEDS_DECISION o/r              #1",
        f"o/s REPO_ERROR     watch_state.py   {unread}",
        "o/t NEEDS_DECISION o/t              #3",
        "",
        "o/r QUESTION      #1     answer the needs-decision question: Pick a name (5h)",
        "o/t QUESTION      #3     answer the needs-decision question: Pick a host (3h)",
        f"o/s REPO_ERROR watch_state.py: {unread}",
    ]
    fl.main(["overview", "--fleet", str(path), "--bot-login", BOT, "--json"], runner=fake, clock=lambda: NOW)
    found = json.loads(capsys.readouterr().out)
    assert found["queue"]["errors"] == [{"repo": "o/s", "step": "watch_state.py", "error": unread}]
    assert found["report"]["repos"][1] == {
        "repo": "o/s",
        "rows": [{"state": "REPO_ERROR", "subject": "watch_state.py", "detail": unread}],
    }


def test_3446_a_bad_login_still_stops_the_whole_run(fl: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / "fleet.toml"
    path.write_text(THREE, encoding="utf-8")
    fake = garbled_fake("watch_state.py", "not json")
    with pytest.raises(SystemExit) as refused:
        fl.main(["queue", "--fleet", str(path), "--login", "not a login"], runner=fake, clock=lambda: NOW)
    assert refused.value.code == 2 and str(refused.value) == "error: 'not a login' is not a GitHub login"
    assert not isinstance(refused.value, fl.Unreadable)


def test_a_bot_login_that_isnt_a_login_is_refused(fl: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / "fleet.toml"
    path.write_text(FLEET, encoding="utf-8")
    with pytest.raises(SystemExit) as refused:
        fl.main(["queue", "--fleet", str(path), "--bot-login", "not a login"], runner=FakeGh(), clock=lambda: NOW)
    assert refused.value.code == 2


# -- fleet.py overview (#1479): the report and the queue in one pass, one clone per repo ----------


def overview_fake(**kw: Any) -> FakeGh:
    """Two repos with an action row, a report-only row, two questions, and a person's item"""
    return FakeGh(
        watch={
            "o/r": [watch_row("NEEDS_DECISION", "o/r", "#1"), watch_row("PRS_OPEN", "o/r", "#4")],
            "o/s": [watch_row("NEEDS_DECISION", "o/s", "#2")],
        },
        triage={"o/s": [person(7, "WITH_PERSON", ["maint"], ago(days=2))]},
        github={
            "o/r": {1: asked(1, "Pick a name", ago(hours=5))},
            "o/s": {2: asked(2, "Pick a port", ago(days=1)), 7: item(7, "Item 7")},
        },
        **kw,
    )


def run_overview(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str], fake: FakeGh, *flags: str
) -> tuple[int, str]:
    path = tmp_path / "fleet.toml"
    path.write_text(FLEET, encoding="utf-8")
    code = fl.main(["overview", "--fleet", str(path), "--bot-login", BOT, *flags], runner=fake, clock=lambda: NOW)
    return code, capsys.readouterr().out


def test_1479_overview_prints_the_reports_rows_and_the_queues_items_as_the_two_commands_apart(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "fleet.toml"
    path.write_text(FLEET, encoding="utf-8")
    fl.main(["report", "--fleet", str(path), "--json"], runner=overview_fake(), clock=lambda: NOW)
    report = json.loads(capsys.readouterr().out)
    _, queue = run_queue(fl, tmp_path, capsys, overview_fake(), "--json", "--bot-login", BOT)
    code, both = run_overview(fl, tmp_path, capsys, overview_fake(), "--json")
    assert json.loads(both) == {"report": report, "queue": json.loads(queue)}
    assert code == 1
    assert [i["number"] for i in json.loads(queue)["items"]] == [7, 2, 1]  # oldest first across repos
    assert [r["repo"] for r in report["repos"]] == ["o/r", "o/s"]


def test_1479_overview_clones_each_repo_once_and_runs_both_watches_on_that_clone(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = overview_fake()
    code, out = run_overview(fl, tmp_path, capsys, fake)
    assert code == 1
    clones = [c for c in fake.calls if c[:3] == ["gh", "repo", "clone"]]
    assert sorted(c[3] for c in clones) == ["o/r", "o/s"]
    for clone in clones:
        watches = [c for c in fake.calls if runs(c, "watch_state.py", clone[3])]
        assert len(watches) == 2  # the report's full watch and the queue's trusted one: the PR's open point
        assert all(w[w.index("--repo-dir") + 1] == clone[4] for w in watches)
        assert sum("--trusted-only" in w for w in watches) == 1
    assert out.splitlines() == [
        "o/r NEEDS_DECISION o/r              #1",
        "o/s NEEDS_DECISION o/s              #2",
        "o/r PRS_OPEN       o/r              #4",
        "",
        "o/s YOUR_ITEM     #7     do your item: Item 7 (2d 0h)",
        "o/s QUESTION      #2     answer the needs-decision question: Pick a port (1d 0h)",
        "o/r QUESTION      #1     answer the needs-decision question: Pick a name (5h)",
    ]


def test_1479_a_repo_whose_read_fails_gets_its_error_rows_and_the_others_print(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = overview_fake(failing={"o/s": ("clone", "GraphQL: Could not resolve to a Repository\nmore")})
    code, out = run_overview(fl, tmp_path, capsys, fake)
    assert code == 2
    assert out.splitlines() == [
        "o/r NEEDS_DECISION o/r              #1",
        "o/s REPO_ERROR     gh repo clone    GraphQL: Could not resolve to a Repository",
        "o/r PRS_OPEN       o/r              #4",
        "",
        "o/r QUESTION      #1     answer the needs-decision question: Pick a name (5h)",
        "o/s REPO_ERROR gh repo clone: GraphQL: Could not resolve to a Repository",
    ]
    assert sorted(c[3] for c in fake.calls if c[:3] == ["gh", "repo", "clone"]) == ["o/r", "o/s"]  # o/s's once


@dataclass
class Gated(FakeGh):
    """o/r's clone waits until o/s's last read has ended: o/s is read first, yet o/r prints first"""

    later: threading.Event = field(default_factory=threading.Event)

    def __call__(self, cmd: Sequence[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        cmd = list(cmd)
        if cmd[:4] == ["gh", "repo", "clone", "o/r"]:
            assert self.later.wait(10), "o/s was never read while o/r waited: the repos aren't read concurrently"
        found = super().__call__(cmd, cwd)
        if cmd[:3] == ["gh", "api", "graphql"] and "name=s" in cmd and "pullRequests(" in cmd[4]:
            self.later.set()  # o/s's open pull requests: its last read
        return found


def test_1479_repos_are_read_concurrently_and_printed_in_the_fleet_files_order(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = overview_fake()
    fake = Gated(watch=base.watch, triage=base.triage, github=base.github)
    code, out = run_overview(fl, tmp_path, capsys, fake, "--jobs", "2", "--json")
    assert code == 1
    assert [c[3] for c in fake.calls if c[:3] == ["gh", "repo", "clone"]] == ["o/s", "o/r"]  # o/r's waited for o/s
    found = json.loads(out)
    assert [r["repo"] for r in found["report"]["repos"]] == ["o/r", "o/s"]
    assert [i["number"] for i in found["queue"]["items"]] == [7, 2, 1]


def test_1479_the_fleet_section_documents_the_overview(fl: ModuleType) -> None:
    skill = (SCRIPTS.parent / "SKILL.md").read_text(encoding="utf-8")
    assert "`scripts/fleet.py overview --fleet <file>" in skill
    assert "--jobs" in skill


# -- --order impact (spec 086): the queue by what each item holds back ---------------------------


@dataclass
class Walked(FakeGh):
    """Also answers github-issue-triage's chains.py impact: its rows, or a failure"""

    impact: list[dict[str, Any]] = field(default_factory=list)
    walk_fails: str | None = None  # the walk's stderr when it exits 2
    printed: str | None = None  # what the walk prints in place of its rows

    def __call__(self, cmd: Sequence[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        cmd = list(cmd)
        if runs(cmd, "chains.py"):
            self.calls.append(cmd)
            if self.walk_fails is not None:
                return proc(2, err=self.walk_fails)
            return proc(0, self.printed if self.printed is not None else json.dumps({"rows": self.impact}) + "\n")
        return super().__call__(cmd, cwd)


def impact_row(ref: str, held: int) -> dict[str, Any]:
    return {"ref": ref, "held": held, "held_direct": 1, "waiting_for": "decision", "idle_days": 2, "milestones": []}


def impact_fake(**kw: Any) -> Walked:
    """o/r#1 the oldest and o/r#2 next, o/s#9 the newest; o/s#9 holds 3, o/r#2 holds 1, o/r#1 none"""
    return Walked(
        watch={"o/r": [watch_row("NEEDS_DECISION", "o/r", "#1 #2")], "o/s": [watch_row("NEEDS_DECISION", "o/s", "#9")]},
        github={
            "o/r": {1: asked(1, "Oldest", ago(days=3)), 2: asked(2, "Older", ago(days=2))},
            "o/s": {9: asked(9, "Newest", ago(hours=5))},
        },
        impact=[impact_row("o/s#9", 3), impact_row("O/R#2", 1), impact_row("o/r#50", 7)],  # #50 is no row of the queue
        **kw,
    )


def chains_calls(fl: ModuleType, fake: FakeGh) -> list[list[str]]:
    return [c for c in fake.calls if runs(c, "chains.py")]


def test_s086_13_order_impact_sorts_by_holds_then_oldest_and_prints_holds(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = impact_fake()
    code, out = run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT, "--order", "impact")
    assert code == 1
    assert out.splitlines() == [
        "o/s QUESTION      #9     answer the needs-decision question: Newest holds 3 (5h)",
        "o/r QUESTION      #2     answer the needs-decision question: Older holds 1 (2d 0h)",
        "o/r QUESTION      #1     answer the needs-decision question: Oldest holds 0 (3d 0h)",
    ]
    walks = chains_calls(fl, fake)
    assert walks == [
        [*fl.CHAINS, "impact", "--json", "--trusted-only", "--bot-login", BOT] + ["--repo", "o/r", "--repo", "o/s"]
    ]
    assert fake.calls[-1] == walks[0]  # after the repos' reads


def test_s086_13_a_tie_in_holds_keeps_the_oldest_first(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = impact_fake()
    fake.impact = [impact_row("o/r#1", 2), impact_row("o/r#2", 2)]
    code, out = run_queue(fl, tmp_path, capsys, fake, "--order", "impact")
    assert code == 1
    assert [line.split()[2] for line in out.splitlines()] == ["#1", "#2", "#9"]
    assert "--bot-login" not in chains_calls(fl, fake)[0]


def test_s086_13_json_gains_holds_and_order(fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    fake = impact_fake()
    code, out = run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT, "--order", "impact", "--json")
    assert code == 1
    found = json.loads(out)
    assert found["order"] == "impact" and "impact_error" not in found
    assert [(i["repo"], i["number"], i["holds"]) for i in found["items"]] == [
        ("o/s", 9, 3),
        ("o/r", 2, 1),
        ("o/r", 1, 0),
    ]


@pytest.mark.parametrize("order", [(), ("--order", "age")])
@pytest.mark.parametrize("as_json", [(), ("--json",)])
def test_s086_13_without_order_impact_the_queue_and_its_commands_are_spec_069s(
    fl: ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    order: tuple[str, ...],
    as_json: tuple[str, ...],
) -> None:
    plain = impact_fake()
    expected = run_queue(fl, tmp_path, capsys, plain, "--bot-login", BOT, *as_json)
    fake = impact_fake()
    assert run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT, *as_json, *order) == expected
    assert chains_calls(fl, fake) == []
    assert [c[:3] for c in fake.calls] == [c[:3] for c in plain.calls]
    if as_json:
        found = json.loads(expected[1])
        assert set(found) == {"login", "items", "errors"} and all("holds" not in i for i in found["items"])
    else:
        assert "holds" not in expected[1]


def test_s086_13_a_failed_walk_prints_impact_error_keeps_the_oldest_first_and_exits_2(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = impact_fake(walk_fails="error: reading the open issues of o/s: HTTP 502\nsecond line")
    code, out = run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT, "--order", "impact")
    assert code == 2
    assert out.splitlines() == [
        "o/r QUESTION      #1     answer the needs-decision question: Oldest (3d 0h)",
        "o/r QUESTION      #2     answer the needs-decision question: Older (2d 0h)",
        "o/s QUESTION      #9     answer the needs-decision question: Newest (5h)",
        "IMPACT_ERROR chains.py impact: error: reading the open issues of o/s: HTTP 502",
    ]
    code, out = run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT, "--order", "impact", "--json")
    found = json.loads(out)
    assert code == 2 and found["order"] == "age"
    assert found["impact_error"] == "error: reading the open issues of o/s: HTTP 502"
    assert [i["number"] for i in found["items"]] == [1, 2, 9] and all("holds" not in i for i in found["items"])


@pytest.mark.parametrize(
    "printed",
    [
        "Traceback (most recent call last)\n",
        '{"rows": {}}\n',
        json.dumps({"rows": [{"ref": "not a ref", "held": 1}]}),
        json.dumps({"rows": [{"ref": "o/r#1", "held": 0}]}),
        json.dumps({"rows": [{"ref": "o/r#1", "held": True}]}),
    ],
)
def test_s086_13_a_walk_that_prints_no_rows_is_an_impact_error(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str], printed: str
) -> None:
    fake = impact_fake(printed=printed)
    code, out = run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT, "--order", "impact")
    assert code == 2
    lines = out.splitlines()
    assert [line.split()[2] for line in lines[:3]] == ["#1", "#2", "#9"]
    assert lines[3].startswith("IMPACT_ERROR chains.py impact: chains.py impact printed ")


def test_s086_13_the_walk_runs_when_a_repo_failed_and_keeps_its_repo_error(
    fl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = impact_fake(failing={"o/r": ("clone", "error: HTTP 502")})
    code, out = run_queue(fl, tmp_path, capsys, fake, "--bot-login", BOT, "--order", "impact")
    assert code == 2
    assert out.splitlines() == [
        "o/s QUESTION      #9     answer the needs-decision question: Newest holds 3 (5h)",
        "o/r REPO_ERROR gh repo clone: error: HTTP 502",
    ]
    assert len(chains_calls(fl, fake)) == 1


def test_s086_13_chains_py_takes_the_walk_the_queue_runs(fl: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    """The arguments impact_command gives are chains.py impact's own: run over a fleet with no
    open issue, it reads each repo's open issues and prints {"rows": []}"""
    asked_for: list[dict[str, Any]] = []

    def run(query: str, variables: dict[str, Any]) -> dict[str, Any]:
        asked_for.append(dict(variables))
        empty = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}
        return {"data": {"repository": {"issues": empty}}}

    cmd = fl.impact_command([fl.Entry("o/r", None), fl.Entry("o/s", None)], BOT)
    step, words = child(cmd)
    assert step == "chains.py"
    assert chains.main(words, run=run, now=NOW) == 0
    assert json.loads(capsys.readouterr().out) == {"rows": []}
    assert [(v["owner"], v["name"]) for v in asked_for] == [("o", "r"), ("o", "s")]
    assert fl.impact_counts(json.dumps({"rows": [impact_row("O/R#2", 4)]})) == {("o/r", 2): 4}


def test_s086_14_the_skills_document_order_impact_and_the_chain_views() -> None:
    # proves: S-086-14
    skill = (SCRIPTS.parent / "SKILL.md").read_text(encoding="utf-8")
    fleet = re.search(r"^## Fleet\n(.*?)^## ", skill, re.MULTILINE | re.DOTALL)
    assert fleet is not None
    assert "--order impact" in fleet.group(1) and "IMPACT_ERROR" in fleet.group(1)
    chains = (SCRIPTS.parents[1] / "github-issue-triage" / "references" / "chains.md").read_text(encoding="utf-8")
    for view in ("chains.py impact", "chains.py stalled", "chains.py path"):
        assert view in chains, view
