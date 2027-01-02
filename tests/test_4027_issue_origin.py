"""#4027, D-267: who wrote an issue is one rule over its author and its marks, and `issue_origin.KINDS` says of each
kind of issue shipmill's own workflows open who holds it, its step and who may take it up. Each kind's issue here is
the one its operation writes; `state triage` (the gate's walk), `items show` and `status` read it alike"""

import ast
import datetime as dt
import json
import tomllib
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands._script_fleet.waiting import trusted_item
from shipmill.commands.item_read import triage_rules
from shipmill.commands.state_triage import Asked as TriageAsked
from shipmill.commands.state_triage import Triage
from shipmill.commands.status import outsiders
from shipmill.domain.author import Association, Author
from shipmill.domain.gate.kept_report import KeptReport
from shipmill.domain.gate.watch_facts import Issue as GhIssue
from shipmill.domain.gate.watch_issues import issue_rows
from shipmill.domain.gate.watch_operate import proposal_rows
from shipmill.domain.gate.watch_questions import Upgrades
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.gate.watch_row import made as made_row
from shipmill.domain.items import issue_origin, item_rules, triage_text
from shipmill.domain.items.issue_origin import KINDS, OpenedKind, Takes, WrittenBy
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.items.listing import Listed, Listing
from shipmill.domain.items.triage_shown import TriageRow
from shipmill.domain.marks import codec
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.release_marks import proposal as proposal_pair
from shipmill.forge import item_facts
from shipmill.ops import upgrade_issue
from shipmill.ops.release_proposal import propose
from shipmill.ops.status_report import REVIEW_INCIDENT, REVIEW_OUTSIDER
from shipmill.policy.autonomy import Autonomy
from shipmill.store.gate_snapshot import SNAPSHOT
from shipmill.store.kept_report import save_report
from tests import test_s158_triage_facts as nodes

from . import item_commands, questions
from . import triage_rules as repo_reads
from .conftest import POLICY, FakeGitHub, Repo, at_day
from .gate_world import NEW, World, Worlds
from .test_3843_status_from_kept import HOUR, gate_here, no_live
from .test_breaking_hold import EVERY_BATCH as STABLE_LANE
from .test_breaking_hold import HEAD, HEADINGS, use_policy
from .test_lanes import plan
from .test_operate import FakeHttp, RefusingIssues, configure, fail_three_times, minutes, run
from .test_operate import failing as failing  # noqa: F401  (a fixture)
from .test_operate import setup as setup  # noqa: F401  (a fixture)
from .test_s158_item_cache import Forge
from .test_s158_triage_rules import RETRY, Group, held_facts, rules, run_read
from .test_s165_self_found_hold import Hub
from .test_s169_status import NOW, Reads, host, shipmill
from .test_s169_status import checkout as status_checkout
from .test_triage_patch import LONG_AGO

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "shipmill"
WORKFLOW = {"__typename": "Bot", "login": "github-actions"}
APP = {"__typename": "Bot", "login": "shipmill-app"}
BOT = nodes.BOT
HEADLESS = 'name = "web"\nmode = "off"\n\n[agents]\nprompt = "/t"\nmode = "headless"\napp_id = 7\n'


# -- each operation's own issue ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Written:
    """The issue an operation opened: its body as GitHub holds it, and its labels"""

    body: str
    labels: tuple[str, ...]


PROPOSAL = marked(
    "Proposes a release on stable.\n<!-- shipmill:propose lane=stable -->\n"
    "Tag v1.0.0.\n<!-- shipmill:tag name=v1.0.0 -->"
)
INCIDENT = marked(
    "Incident in production at v1.1.0, state failing.\n"
    "<!-- shipmill:incident env=production tag=v1.1.0 state=failing -->"
)
"""The opening of a release proposal and of an incident, for a test that runs no operation"""


def opened(github: FakeGitHub) -> Written:
    [number] = github.issues
    return Written(github.issues[number].body, github.labels[number])


def upgrade(request: pytest.FixtureRequest) -> Written:
    github = FakeGitHub()
    upgrade_issue.propose(tomllib.loads(POLICY), Autonomy.PROPOSE, github, "")
    first = min(github.issues)
    return Written(github.issues[first].body, github.labels[first])


def release(request: pytest.FixtureRequest) -> Written:
    repo: Repo = request.getfixturevalue("repo")
    repo.at(at_day(0, 6))
    use_policy(repo, HEAD + HEADINGS + STABLE_LANE)
    repo.merge(1, "Breaking", "Drop the old API")
    [done] = propose(repo.files, repo.policy, repo.github, plan(repo, at_day(0, 7)).proposals)
    return opened(repo.github)


def deploy(request: pytest.FixtureRequest) -> Written:
    repo, http = request.getfixturevalue("setup")
    configure(repo, 'deploy.production = "propose"\n')
    run(repo, http, minutes(61))
    return opened(repo.github)


def incident(request: pytest.FixtureRequest) -> Written:
    repo, http = request.getfixturevalue("failing")
    fail_three_times(repo, http)
    return opened(repo.github)


def late_incident(request: pytest.FixtureRequest) -> Written:
    """The incident GitHub refused before its rollback, opened by a later pass"""
    repo, http = request.getfixturevalue("failing")
    repo.github = RefusingIssues(envs=repo.github.envs, statuses=repo.github.statuses)
    for at in (0, 10, 20):
        run(repo, http, minutes(at))
    assert repo.github.issues == {}
    run(repo, http, minutes(30))
    return opened(repo.github)


WORKFLOWS: dict[str, tuple[str, Callable[[pytest.FixtureRequest], Written]]] = {
    "ops/upgrade_issue.py": ("config upgrade", upgrade),
    "ops/release_proposal.py": ("release proposal", release),
    "ops/deploy_proposal.py": ("deploy proposal", deploy),
    "ops/incident_opening.py": ("incident", incident),
    "ops/incident_late.py": ("incident", late_incident),
}
"""The operations release.yml and operate.yml run that open an issue, each with the kind it opens"""
SESSIONS = {
    "ops/decision_ask.py": "`decision ask --new`, run by a session, writes as the App",
    "ops/permission_issue.py": "the gate's own, written as the App",
    "ops/pool_record.py": "`pool review`, written as the App",
    "ops/project_check.py": "`project check`, run by a session, writes as the App",
}
"""The operations a session or the gate runs: their issues are the App's, trusted by its login (D-16)"""
CLIENTS = {"forge/pool_hub.py", "forge/upgrade_issues.py"}  # a client's own method over another's


def kind(name: str) -> OpenedKind:
    [found] = [k for k in KINDS if k.name == name]
    return found


def callers(names: set[str]) -> Iterator[str]:
    """The modules that use one of names, called or handed on under another name"""
    for path in sorted(SRC.rglob("*.py")):
        if names & set(used(path.read_text(encoding="utf-8"))):
            yield path.relative_to(SRC).as_posix()


def used(text: str) -> Iterator[str]:
    """Every name a module reads: a name, an attribute, an import, or a string getattr could take"""
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Attribute):
            yield node.attr
        elif isinstance(node, ast.Name):
            yield node.id
        elif isinstance(node, ast.alias):
            yield node.name
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.value


@pytest.mark.parametrize(
    "text",
    [
        "github.create_issue()",
        "make = github.create_issue",
        "from x import create_issue as c",
        "getattr(g, 'create_issue')",
    ],
)
def test_an_opener_is_found_under_any_name(text: str) -> None:
    assert "create_issue" in set(used(text))


def test_every_operation_that_opens_an_issue_is_named_here_with_its_kind() -> None:
    """A new caller fails here until it is given a kind of the table, or is said to write as the App"""
    found = set(callers({"create_issue", "upsert"})) - CLIENTS
    assert found == WORKFLOWS.keys() | SESSIONS.keys()
    assert {name for name, _ in WORKFLOWS.values()} == {k.name for k in KINDS}


@pytest.mark.parametrize("module", WORKFLOWS)
def test_the_issue_an_operation_opens_reads_as_its_row(module: str, request: pytest.FixtureRequest) -> None:
    name, write = WORKFLOWS[module]
    made = write(request)
    for bot_login in (None, BOT):  # with no App, and with one (D-62)
        by_text = item_facts.written_node(node(made), bot_login)
        by_facts = item_rules.written_rule(item_facts.issue_facts(node(made), nodes.REPO, bot_login), bot_login)
        assert by_text == by_facts
        assert (by_text.origin, by_text.kind) == (WrittenBy.SHIPMILL, kind(name))
        assert by_text.step


def test_the_lanes_are_the_release_areas() -> None:
    assert {lane.value for lane in Lane} == issue_origin.LANES


def test_no_two_rows_are_opened_alike() -> None:
    assert len({(k.mark, k.key) for k in KINDS}) == len(KINDS) == len({k.name for k in KINDS})


# -- the three commands -----------------------------------------------------------------------------------


def node(
    made: Written, by: Mapping[str, str] | None = WORKFLOW, association: str = "NONE", *said: dict[str, Any]
) -> dict[str, Any]:
    return nodes.issue(*said, labels=made.labels, by=by, association=association, body=made.body)  # type: ignore[arg-type]


NUMBER = 7
OLDER_ROW: dict[str, object] = {"tier": None, "place": None, "holder": "maintainer", "step": None}


def walked(tmp_path: Path, item: dict[str, Any], unattended: bool = True) -> dict[str, Any]:
    """The issue's line of `state triage`, as the gate's walk asks for it, and the same of its facts"""
    group = Group([item], flags=("--trusted-only",) if unattended else ())
    top = tmp_path / ("walk" if unattended else "attended")
    top.mkdir()
    row = run_read(top, group)[NUMBER]
    facts = held_facts(group, nodes.T0, None)
    [read] = rules(group).triaged({f.ref: f for f in facts}, nodes.T0).values()
    assert (read.state, str(read.held_by)) == (row["state"], row["holder"])
    return row


def shown(
    tmp_path: Path,
    item: dict[str, Any],
    capsys: pytest.CaptureFixture[str],
    config: str = HEADLESS,
    bot: str | None = BOT,
) -> dict[str, Any]:
    """The issue's node in `items show`, in a checkout whose gate runs unattended, or as config says. bot: the App's
    login, None on a host without its key"""
    top = status_checkout(tmp_path / "shown", config, repo="o/r")
    forge = Forge()
    forge.put(item_facts.issue_facts(item, nodes.REPO, bot))
    on = item_commands.host(lambda: "amy", "amy", lambda *a: "", lambda *a: None, tmp_path)  # type: ignore[arg-type]
    code = item_commands.main(
        ["items", "show", str(NUMBER), "--repo", str(top)],
        item_reads=lambda top, bot_login: forge,
        item_rules=triage_rules(on, lambda *a: bot),
        now=nodes.T0,
        login_of=lambda *a: bot,
    )
    said = capsys.readouterr()
    assert code == 0, said
    found = json.loads(said.out)["nodes"][f"o/r#{NUMBER}"]
    assert isinstance(found, dict)
    return found


def placed(tmp_path: Path, item: dict[str, Any], *rows: WatchRow, config: str = HEADLESS) -> dict[str, Any]:
    return in_answer(answered(tmp_path, item, *rows, config=config))


def answered(tmp_path: Path, item: dict[str, Any], *rows: WatchRow, config: str = HEADLESS) -> dict[str, Any]:
    """Where a live `status` puts the issue, triage read by the setup status asks with, beside the watch's rows.
    Its host has no App key, so the App's login isn't known there"""
    bot = item["author"]["__typename"] == "Bot"
    author = Author(item["author"]["login"] + ("[bot]" if bot else ""), Association(item["authorAssociation"]), bot)
    at = nodes.stamp(str(item["updatedAt"]))
    listed = Listed(NUMBER, Kind.ISSUE, "t", at, Labels.of(n["name"] for n in item["labels"]["nodes"]), author=author)

    def triage(asked: TriageAsked, top: Path, now: dt.datetime) -> Triage:
        facts = item_facts.issue_facts(item, nodes.REPO, asked.setup.bot_login)
        read_by = item_rules.TriageRules(asked.setup, repo_reads.Answers(), RETRY)
        [read] = read_by.triaged({facts.ref: facts}, nodes.T0).values()
        said = {"state": read.state, "title": "t", "note": read.note or "", "holder": str(read.held_by)}
        row = TriageRow.of({**OLDER_ROW, **said, "number": NUMBER})
        return Triage("state triage", "o/r", False, (row,), None, ())

    root = status_checkout(tmp_path / "status", config)
    listing = lambda repo, top, recorded: Listing({NUMBER: listed})  # noqa: E731
    given = host(tmp_path, Reads(rows=rows), listing=listing, mounts=lambda: "", triage=triage)
    return shipmill(given, "--repo", str(root), "status", "--json", "--limit", "all").answer


def in_answer(answer: Mapping[str, Any]) -> dict[str, Any]:
    """The issue's entry of a `status --json` answer, with its group as `group` and its step or kind as `said`"""
    for group, word in (("waits_on_you", "step"), ("next", "kind"), ("waits_on_others", "on")):
        for one in answer[group]["items"]:
            if f"#{NUMBER}" in json.dumps(one):
                return {**one, "group": group, "said": str(one[word])}
    raise AssertionError(json.dumps(answer))


APPROVE = "gh workflow run operate.yml -R acme/web -f approve=production -f dry-run=false"
READS = {
    "ops/upgrade_issue.py": ("NEW", "agent"),
    "ops/release_proposal.py": ("PROPOSED", "maintainer"),
    "ops/deploy_proposal.py": ("PROPOSED", "maintainer"),
    "ops/incident_opening.py": ("INCIDENT", "agent"),
    "ops/incident_late.py": ("INCIDENT", "agent"),
}


@pytest.mark.parametrize("module", WORKFLOWS)
def test_each_kind_reads_as_its_row_in_the_three_commands(
    tmp_path: Path, module: str, request: pytest.FixtureRequest, capsys: pytest.CaptureFixture[str]
) -> None:
    item = node(WORKFLOWS[module][1](request))
    row = walked(tmp_path, item)
    assert (row["state"], row["holder"]) == READS[module]
    found = shown(tmp_path, item, capsys)
    assert (found["state"], found["holder"]) == READS[module]
    written = item_facts.written_node(item, BOT)
    if written.kind is not None and written.kind.state is not None:
        assert written.step in row["note"]
    where = placed(tmp_path, item)
    assert where["outsider"] is False
    if READS[module][1] == "maintainer":
        assert where["group"] == "waits_on_you" and written.step in where["said"]
    else:
        assert (where["group"], where["said"]) == ("next", "triage")


NAMING = tuple(
    made_row(state, "production", f"#{NUMBER} v1.0.0: {APPROVE}", APPROVE, named=(NUMBER,))
    for state in ("PROMOTION_DUE", "UPGRADE_PENDING", "INCIDENT_OPEN")
)
"""Rows of the watch that name the issue, each picked by a label or a title"""


def less_label(made: Written) -> Written:
    return replace(made, labels=("bug",))


def less_marker(made: Written) -> Written:
    return replace(made, body=marked("\n".join(line for line in made.body.splitlines() if "<!-- shipmill" not in line)))


def marker_below(made: Written) -> Written:
    """The pairs under a line of text, as an issue that quotes them has them"""
    return replace(made, body=f"See below\n\n{made.body}")


def other_kind(made: Written) -> Written:
    """A pair of shipmill's grammar that no row of the table names"""
    return replace(made, body=questions.question("which flag?", ("--x", "--y"), to="amy"))


@pytest.mark.parametrize("module", WORKFLOWS)
@pytest.mark.parametrize("less", [less_label, less_marker, marker_below, other_kind])
def test_the_workflow_bots_issue_less_any_mark_is_an_outsiders_in_the_three_commands(
    tmp_path: Path,
    module: str,
    less: Callable[[Written], Written],
    request: pytest.FixtureRequest,
    capsys: pytest.CaptureFixture[str],
) -> None:
    item = node(less(WORKFLOWS[module][1](request)))
    for bot_login in (None, BOT):
        assert item_facts.written_node(item, bot_login).origin is WrittenBy.OUTSIDER
    row = walked(tmp_path, item)
    assert (row["state"], row["holder"]) == ("UNTRUSTED", "maintainer")
    found = shown(tmp_path, item, capsys)
    assert (found["state"], found["holder"]) == ("UNTRUSTED", "maintainer")
    where = placed(tmp_path, item, *NAMING)  # F-1, F-3, F-4: whatever a row of the watch names it for
    # #4033: one with the incident label is said so, so a real incident isn't lost
    labelled = any(found["name"] == "incident" for found in item["labels"]["nodes"])
    review = REVIEW_INCIDENT if labelled else REVIEW_OUTSIDER
    assert (where["group"], where["said"]) == ("waits_on_you", review)
    assert (where["action"], where["outsider"]) == ("do", True)


STRANGERS: Sequence[Mapping[str, str] | None] = (
    {"__typename": "User", "login": "github-actions"},
    {"__typename": "User", "login": "github-actions[bot]"},
    {"__typename": "Bot", "login": "github-actions-x"},
    {"__typename": "Bot", "login": "another-app"},
    {"__typename": "User", "login": "eve"},
    None,
)


@pytest.mark.parametrize("module", WORKFLOWS)
def test_another_authors_issue_with_every_mark_is_an_outsiders(
    tmp_path: Path, module: str, request: pytest.FixtureRequest
) -> None:
    made = WORKFLOWS[module][1](request)
    for who in STRANGERS:
        item = node(made, who)
        facts = item_facts.issue_facts(item, nodes.REPO, BOT)
        assert item_facts.written_node(item, BOT).origin is WrittenBy.OUTSIDER
        assert item_rules.written_rule(facts, BOT).origin is WrittenBy.OUTSIDER
        assert (triage_text.gated(item, BOT, True) or ("",))[0] == "UNTRUSTED"


def test_items_show_reads_an_outsiders_issue_as_triage_does_where_a_person_is_at_the_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D-16 is the unattended gate's rule: with a person at it the same issue is triage's"""
    item = nodes.issue(by={"__typename": "User", "login": "eve"}, association="NONE", body="Crash on start")
    found = shown(tmp_path, item, capsys, HEADLESS.replace('mode = "headless"\n', ""))
    assert (found["state"], found["holder"]) == ("NEW", "agent")


@pytest.mark.parametrize("config", [HEADLESS, HEADLESS.replace('mode = "headless"\n', "")])
def test_status_and_items_show_read_an_outsiders_issue_alike(
    tmp_path: Path, config: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Both take [agents] mode from one place, so away from the gate's host they agree too"""
    item = nodes.issue(by={"__typename": "User", "login": "eve"}, association="NONE", body="Crash on start")
    found, where = shown(tmp_path, item, capsys, config), placed(tmp_path, item, config=config)
    headless = config == HEADLESS
    assert (found["state"] == "UNTRUSTED") is headless and where["outsider"] is True
    assert (found["holder"], where["group"]) == (("maintainer", "waits_on_you") if headless else ("agent", "next"))


def test_status_gives_a_real_deploy_proposal_its_approve_command(
    tmp_path: Path, request: pytest.FixtureRequest
) -> None:
    where = placed(tmp_path, node(deploy(request)), NAMING[0])
    assert (where["action"], where["said"], where["outsider"]) == ("approve_promotion", APPROVE, False)


def test_status_says_who_wrote_an_issue_by_the_read_that_applied_the_rule() -> None:
    def by(login: str, bot: bool, kind: Kind = Kind.ISSUE) -> dict[int, Listed]:
        return {NUMBER: Listed(NUMBER, kind, "t", nodes.T0, Labels(), author=Author(login, Association.NONE, bot))}

    workflow, eve = by("github-actions[bot]", True), by("eve", False)
    for state, outsider in (("UNTRUSTED", True), ("PROPOSED", False), ("INCIDENT", False), ("NEW", False)):
        assert outsiders(workflow, BOT, (), {NUMBER: state}, True) == {NUMBER: outsider}
        assert outsiders(eve, BOT, (), {NUMBER: state}, True) == {NUMBER: outsider}
    # a read with no --trusted-only says nothing of an outsider's, and the list has no body to read a kind from
    assert outsiders(workflow, BOT, (), {NUMBER: "NEW"}) == {} == outsiders(workflow, BOT, ())
    assert outsiders(eve, BOT, (), {NUMBER: "NEW"}) == {NUMBER: True}
    assert outsiders(by("github-actions[bot]", True, Kind.PULL), BOT, ()) == {NUMBER: True}
    for told in (True, False):
        assert outsiders(by("shipmill-app[bot]", True), None, (), {NUMBER: "AUTHOR_UNKNOWN"}, told) == {}


@pytest.mark.parametrize("flags", [["--trusted-only"], []])
def test_a_kept_reading_of_an_attended_gate_proves_no_trusted_author(tmp_path: Path, flags: list[str]) -> None:
    """F-10: the gate turned headless since, and the kept NEW says nothing of who wrote it"""
    root = status_checkout(tmp_path / "repo", HEADLESS, repo="o/r")
    state, at = gate_here(root), NOW.isoformat()
    row = {"number": NUMBER, "state": "NEW", "title": "t", "note": "", "tier": 6, "place": 1, "holder": "agent"}
    kept = {"read": at, "reconciled": at, "flags": flags, "triage": {str(NUMBER): {**row, "step": "triage"}}}
    (state / SNAPSHOT).write_text(json.dumps(kept), encoding="utf-8")
    save_report(state, KeptReport(NOW - HOUR, (), (), (), None))
    eve = Author("eve", Association.NONE)
    listing = Listing({NUMBER: Listed(NUMBER, Kind.ISSUE, "t", nodes.T0, Labels(), author=eve)})
    given, _ = no_live(tmp_path, listing=lambda repo, top, recorded: listing)
    where = in_answer(shipmill(given, "--repo", str(root), "status", "--json", "--limit", "all").answer)
    assert (where["group"], where["outsider"]) == ("next", not flags)


# -- the watch's row of a proposal, and the fleet's queue ---------------------------------------------------


def gh_printed(made: Written, login: str) -> GhIssue:
    """An issue as `gh issue list` prints it: an App's or the workflows' Bot as `app/<slug>`"""
    return GhIssue(NUMBER, "Ready to promote v1.0.0", made.body, nodes.T0, login, made.labels, ())


def promotions(issue: GhIssue, bot_login: str | None = BOT) -> list[int]:
    rows = proposal_rows([issue], "operate.yml", False, "o/r", proposal_pair, bot_login)
    return [number for row in rows for number in row.named]


def test_only_shipmills_own_deploy_proposal_gives_the_approve_command(request: pytest.FixtureRequest) -> None:
    made = deploy(request)
    assert promotions(gh_printed(made, "app/github-actions")) == [NUMBER]
    assert promotions(gh_printed(made, "app/shipmill-app")) == [NUMBER]
    for stranger in ("eve", "github-actions", "github-actions[bot]", "app/another-app", "ghost"):
        assert promotions(gh_printed(made, stranger)) == []
    for less in (less_label, less_marker, marker_below, other_kind):
        assert promotions(gh_printed(less(made), "app/github-actions")) == []


@pytest.mark.parametrize("module", WORKFLOWS)
def test_the_fleets_queue_keeps_an_issue_of_a_kind_whoever_of_shipmill_opened_it(
    module: str, request: pytest.FixtureRequest
) -> None:
    def queued(made: Written, by: Mapping[str, str], kind: str = "Issue") -> bool:
        return trusted_item({**node(made, by), "__typename": kind}, BOT)

    made = WORKFLOWS[module][1](request)
    assert queued(made, WORKFLOW) and queued(made, APP)
    assert not queued(less_label(made), WORKFLOW) and not queued(made, {"__typename": "User", "login": "eve"})
    assert not queued(made, WORKFLOW, "PullRequest") and queued(made, APP, "PullRequest")


# the digest of the inputs release 0.471.0 kept for the hub below: START_READ was 3
BEFORE_D_267 = "9edfce94a102093b"
WORKFLOW_BOT = Author("github-actions[bot]", Association.NONE, True)


# -- a reading an older release kept ------------------------------------------------------------------------


@pytest.mark.usefixtures("tmp_checkout")
def test_a_proposal_an_older_release_kept_as_an_outsiders_is_read_again_and_status_gives_its_step(
    tmp_path: Path, request: pytest.FixtureRequest
) -> None:
    """#4026: release 0.471.0 kept UNTRUSTED under START_READ 3, and no update of the issue follows"""
    made = release(request)
    hub = Hub(tmp_path, {**node(made), "number": NUMBER, "updatedAt": LONG_AGO, "createdAt": LONG_AGO})
    assert hub.run("--trusted-only", patch=True)[NUMBER]["state"] == "PROPOSED"
    now = json.loads(hub.snapshot.read_text(encoding="utf-8"))
    older = {**now["triage"][str(NUMBER)], "state": "UNTRUSTED", "note": "opened by @github-actions[bot] (none)"}
    kept = {**now, "triage": {str(NUMBER): older}, "inputs": BEFORE_D_267}
    assert now["inputs"] != BEFORE_D_267

    root = status_checkout(tmp_path / "repo", HEADLESS, repo="o/r")
    state = gate_here(root)
    row = made_row("UNTRUSTED", "o/r", f"#{NUMBER}", "review them", named=(NUMBER,))
    read = TriageRow.of({**OLDER_ROW, "number": NUMBER, "state": "UNTRUSTED", "title": "t", "note": older["note"]})
    save_report(state, KeptReport(NOW - HOUR, (row,), (read,), (), None))
    listing = Listing({NUMBER: Listed(NUMBER, Kind.ISSUE, "t", nodes.T0, Labels.of(made.labels), author=WORKFLOW_BOT)})
    given, _ = no_live(tmp_path, listing=lambda repo, top, recorded: listing)

    def status(snapshot: Mapping[str, Any]) -> dict[str, Any]:
        at = NOW.isoformat()
        text = json.dumps({**snapshot, "read": at, "reconciled": at})
        (state / SNAPSHOT).write_text(text, encoding="utf-8")
        return in_answer(shipmill(given, "--repo", str(root), "status", "--json", "--limit", "all").answer)

    assert status(kept)["said"] == REVIEW_OUTSIDER  # as the older release's gate left it
    hub.snapshot.write_text(json.dumps(kept), encoding="utf-8")
    assert hub.run("--trusted-only", patch=True)[NUMBER]["state"] == "PROPOSED"  # the first tick of this release
    where = status(json.loads(hub.snapshot.read_text(encoding="utf-8")))
    assert where["group"] == "waits_on_you" and "gh workflow run release.yml -f lane=stable" in where["said"]
    assert where["outsider"] is False


# -- no session gets a right it lacked --------------------------------------------------------------------


def test_only_the_config_upgrade_is_an_unattended_sessions_as_d30_had_it() -> None:
    assert [k.name for k in KINDS if k.takes is Takes.SESSION] == ["config upgrade"]
    assert all(k.state is not None for k in KINDS if k.takes is not Takes.SESSION)


KEPT = [m for m, (name, _) in WORKFLOWS.items() if name != "config upgrade"]
"""The operations whose issue no unattended session takes from triage"""


@pytest.mark.parametrize("module", KEPT)
def test_nothing_said_on_the_issue_hands_it_to_an_unattended_session(
    tmp_path: Path, module: str, request: pytest.FixtureRequest
) -> None:
    """A question's answer, one no reading covers yet, a veto and a build verdict each leave the kind's state"""
    made = WORKFLOWS[module][1](request)
    labelled = replace(made, labels=(*made.labels, "needs-decision", "planned"))
    asked = nodes.said(nodes.QUESTION, BOT, "NONE", 1)
    relay = nodes.said(questions.relay(1), BOT, "NONE", 2)
    for n, said in enumerate(
        (
            (asked, relay, nodes.said(marked("Triage: **implement**."), BOT, "NONE", 3)),
            (asked, nodes.said("--x, please", minute=2)),
        )
    ):
        folder = tmp_path / str(n)
        folder.mkdir()
        row = walked(folder, node(labelled, WORKFLOW, "NONE", *said))
        assert (row["state"], row["holder"]) == READS[module]
        assert item_rules.STATE_ROWS[row["state"]].tier is None  # no tier of the walk hands it
        if kind(WORKFLOWS[module][0]).takes is Takes.PERSON:
            attended = walked(folder, node(labelled, WORKFLOW, "NONE", *said), unattended=False)
            assert attended["state"] == "PROPOSED"


@pytest.mark.parametrize("module", KEPT)
def test_a_question_waiting_on_the_issue_is_the_maintainers_in_the_three_commands(
    tmp_path: Path, module: str, request: pytest.FixtureRequest, capsys: pytest.CaptureFixture[str]
) -> None:
    made = WORKFLOWS[module][1](request)
    labelled = replace(made, labels=(*made.labels, "needs-decision"))
    item = node(labelled, WORKFLOW, "NONE", nodes.said(nodes.QUESTION, BOT, "NONE", 1))
    row = walked(tmp_path, item)
    assert (row["state"], row["holder"]) == ("NEEDS_DECISION", "maintainer")
    assert (triage_text.gated(item, BOT, True) or ("",))[0] == "NEEDS_DECISION"
    assert shown(tmp_path, item, capsys)["state"] == "NEEDS_DECISION"
    where = placed(tmp_path, item)
    assert (where["group"], where["action"]) == ("waits_on_you", "answer")


@pytest.mark.parametrize("module", KEPT)
def test_a_question_label_with_no_question_leaves_the_kinds_step(
    tmp_path: Path, module: str, request: pytest.FixtureRequest, capsys: pytest.CaptureFixture[str]
) -> None:
    """F-11: there is nothing to answer, so the row's state and step stay"""
    made = WORKFLOWS[module][1](request)
    item = node(replace(made, labels=(*made.labels, "needs-decision")))
    row = walked(tmp_path, item)
    assert (row["state"], row["holder"]) == READS[module]
    assert (triage_text.gated(item, BOT, True) or ("",))[0] == READS[module][0]
    assert shown(tmp_path, item, capsys)["state"] == READS[module][0]
    # where the App's login isn't known its question can't be read, so the label stands for one
    assert placed(tmp_path, item)["action"] == "answer"


# -- a host that doesn't know the App's login ---------------------------------------------------------------

ATTENDED = HEADLESS.replace('mode = "headless"\n', "")
BUG = Written(marked("Crash on start"), ("bug",))


def unknown(tmp_path: Path, item: dict[str, Any], capsys: pytest.CaptureFixture[str], config: str = HEADLESS) -> None:
    """Both commands say that the author isn't known, name nobody who holds the issue, and say why"""
    found = shown(tmp_path, item, capsys, config, None)
    # spec 162 section 9 (#4046): not ready, its one condition a read that knows the App's login
    assert (found["state"], found["holder"], found["ready"]) == ("AUTHOR_UNKNOWN", "nobody", False)
    [why] = found["conditions"]
    assert "login" in why["missing"] and why["who"] == "nobody" and why["on"] is None
    answer = answered(tmp_path, item, *NAMING, config=config)
    for group in ("waits_on_you", "waits_on_others", "next"):
        assert answer[group]["items"] == [], group
    [gap] = [gap for gap in answer["unread"] if gap["part"] == "issue_authors"]
    assert gap["count"] == 1 and "login" in gap["what"]
    assert (answer["unplaced"]["total"], answer["complete"]) == (1, False)


@pytest.mark.parametrize("by", [APP, {"__typename": "Bot", "login": "another-app"}])
def test_an_apps_issue_has_no_known_author_where_the_apps_login_is_not_known(
    tmp_path: Path, by: Mapping[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    """F-9: app_id is set and this host has no key, as on a person's own checkout"""
    unknown(tmp_path, node(BUG, by), capsys)


@pytest.mark.parametrize("config", [HEADLESS, ATTENDED])
def test_a_proposal_an_app_opened_has_no_known_author_there_either(
    tmp_path: Path, config: str, request: pytest.FixtureRequest, capsys: pytest.CaptureFixture[str]
) -> None:
    item = node(deploy(request), APP)
    unknown(tmp_path, item, capsys, config)
    written = item_rules.written_rule(item_facts.issue_facts(item, nodes.REPO, None), None, app_unread=True)
    assert (written.origin, written.any_session) == (WrittenBy.UNKNOWN, False)
    assert triage_text.gated(item, None, True, app_unread=True) == item_rules.gate_rule(
        item_facts.issue_facts(item, nodes.REPO, None), None, True, app_unread=True
    )
    assert item_rules.STATE_ROWS["AUTHOR_UNKNOWN"].tier is None


def test_nothing_said_on_an_issue_of_an_unknown_author_gives_it_a_holder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A question label is still the maintainer's there (#4032): tests/test_4032_author_unknown.py"""
    made = replace(BUG, labels=("bug", "planned"))
    asked = nodes.said(nodes.QUESTION, BOT, "NONE", 1)
    unknown(tmp_path, node(made, APP, "NONE", asked, nodes.said("--x, please", minute=2)), capsys)


def test_the_other_authors_are_known_without_the_apps_login(
    tmp_path: Path, request: pytest.FixtureRequest, capsys: pytest.CaptureFixture[str]
) -> None:
    amy, eve = {"__typename": "User", "login": "amy"}, {"__typename": "User", "login": "eve"}
    for n, (item, state) in enumerate(
        (
            (node(BUG, amy, "OWNER"), "NEW"),
            (node(BUG, eve), "UNTRUSTED"),
            (node(BUG), "UNTRUSTED"),
            (node(release(request)), "PROPOSED"),
        )
    ):
        folder = tmp_path / str(n)
        folder.mkdir()
        assert shown(folder, item, capsys, bot=None)["state"] == state
        answer = answered(folder, item)
        assert in_answer(answer)["outsider"] is (state == "UNTRUSTED")
        assert "issue_authors" not in [gap["part"] for gap in answer["unread"]]


def test_an_app_less_config_has_no_unknown_author(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config = HEADLESS.replace("app_id = 7\n", "")
    assert shown(tmp_path, node(BUG, APP), capsys, config, None)["state"] == "UNTRUSTED"


def test_an_upgrade_issue_of_an_unknown_author_gives_no_session_a_row(request: pytest.FixtureRequest) -> None:
    row = made_row("UPGRADE_PENDING", f"#{NUMBER}", "offered", "apply it", named=(NUMBER,))
    for state in ("UNTRUSTED", "AUTHOR_UNKNOWN"):
        read = TriageRow.of({**OLDER_ROW, "number": NUMBER, "state": state, "title": "t", "note": ""})
        found = issue_rows("o/r", [read], False, Upgrades([row], [], frozenset({NUMBER})))
        assert [r.state for r in found.rows if r.action] == []


@pytest.mark.parametrize("module", ["ops/release_proposal.py", "ops/deploy_proposal.py"])
def test_a_proposal_the_app_opened_is_the_maintainers_too(
    tmp_path: Path, module: str, request: pytest.FixtureRequest
) -> None:
    """operate.yml opens a deploy proposal with the App's token where it has one (#1371)"""
    row = walked(tmp_path, node(WORKFLOWS[module][1](request), APP))
    assert (row["state"], row["holder"]) == ("PROPOSED", "maintainer")


def test_a_proposal_whose_pair_names_no_lane_or_two_targets_is_none() -> None:
    def read(tag: str | None, **target: str) -> str | None:
        pairs = [codec.Marker.of("propose", "o/r", **target)]
        pairs += [] if tag is None else [codec.Marker.of("tag", "o/r", name=tag)]
        found, _ = issue_origin.kind_of(issue_origin.Opened(("shipmill-proposal",), pairs), "incident")
        return None if found is None else found.name

    assert read("v1.0.0", lane="stable") == "release proposal"
    assert read("v1.0.0", deploy="production") == "deploy proposal"
    assert read("v1.0.0", lane="nightly") is None
    assert read(None, lane="stable") is None  # no tag under it
    assert read("v1.0.0", lane="stable", deploy="production") is None


def test_an_incident_carries_the_label_the_config_names(failing: tuple[Repo, FakeHttp]) -> None:  # noqa: F811
    repo, http = failing
    fail_three_times(repo, http)
    made = replace(opened(repo.github), labels=("outage",))
    assert item_facts.written_node(node(made), BOT, "outage").kind == kind("incident")
    assert item_facts.written_node(node(made), BOT).origin is WrittenBy.OUTSIDER
    queued = {**node(made), "__typename": "Issue"}
    assert trusted_item(queued, BOT, "outage") and not trusted_item(queued, BOT)


def test_the_facts_of_the_workflow_bots_issue_keep_its_opening_pairs_alone(request: pytest.FixtureRequest) -> None:
    """D-62: where the App is set nothing else the Bot's body holds is shipmill's"""
    made = release(request)
    made = replace(made, body=f"{made.body}\n\nWaits on #9.\n<!-- shipmill:link blocked-by=#9 -->")
    body = item_facts.issue_facts(node(made), nodes.REPO, BOT).body
    assert body is not None
    assert [m.kind for m in body.marks] == ["propose", "tag", "agent"]


@pytest.mark.parametrize("module", WORKFLOWS)
def test_the_facts_of_an_unlabelled_issue_of_the_workflow_bot_are_nobodys(
    module: str, request: pytest.FixtureRequest
) -> None:
    made = WORKFLOWS[module][1](request)
    for labels, own in ((made.labels, True), ((), False)):
        body = item_facts.issue_facts(node(replace(made, labels=labels)), nodes.REPO, BOT).body
        assert body is not None
        assert (body.own, bool(body.marks)) == (own, own)


# -- the gate's walk itself ---------------------------------------------------------------------------------


def in_world(world: World, made: Written) -> None:
    """The repo's open issue, as every read of the walk gives it, is the operation's"""

    def put(found: Any) -> Any:
        if isinstance(found, list):
            return [put(one) for one in found]
        if not isinstance(found, dict):
            return found
        found = {key: put(value) for key, value in found.items()}
        if found.get("number") == NEW and "authorAssociation" in found:
            labels = {**found["labels"], "nodes": [{"name": name} for name in made.labels]}
            found |= {"author": WORKFLOW, "authorAssociation": "NONE", "body": made.body, "labels": labels}
        return found

    path = world.root / "answers.json"
    world.answer(put(json.loads(path.read_text(encoding="utf-8"))))


@pytest.mark.parametrize("module", ["ops/upgrade_issue.py", "ops/release_proposal.py", "ops/incident_late.py"])
@pytest.mark.parametrize("labelled", [True, False])
def test_the_gates_walk_lists_the_issue_as_its_row(
    worlds: Worlds, module: str, labelled: bool, request: pytest.FixtureRequest
) -> None:
    made = WORKFLOWS[module][1](request)
    world = worlds.made(under="world")
    in_world(world, made if labelled else less_label(made))
    ran = world.gate("--dry-run", "--walk", "--json")
    assert ran.returncode == 0, ran.stderr
    [found] = [one for one in json.loads(ran.stdout)["items"] if one["number"] == NEW]
    want = READS[module] if labelled else ("UNTRUSTED", "maintainer")
    assert (found["state"], found["holder"]) == want
    assert (found["walk"] == "hand") is (labelled and module == "ops/upgrade_issue.py"), found


def test_the_state_table_names_each_state_a_kind_gives() -> None:
    assert {"PROPOSED", "INCIDENT"} == issue_origin.STATES
    for k in KINDS:
        if k.state is not None:
            assert item_rules.STATE_ROWS[k.state].holder == k.holder
