"""#4027, D-267: who wrote an issue is one rule over its author and its marks, and `issue_origin.KINDS` says of each
kind of issue shipmill's own workflows open who holds it, its step and who may take it up. Each kind's issue here is
the one its operation writes; `state triage` (the gate's walk), `items show` and `status` read it alike"""

import ast
import json
import tomllib
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands.item_read import triage_rules
from shipmill.commands.status import outsiders
from shipmill.domain.author import Association, Author
from shipmill.domain.items import issue_origin, item_rules, triage_text
from shipmill.domain.items.issue_origin import KINDS, OpenedKind, Takes, WrittenBy
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.items.listing import Listed, Listing
from shipmill.domain.items.triage_shown import TriageRow
from shipmill.domain.marks import codec
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.release.lane import Lane
from shipmill.forge import item_facts
from shipmill.ops import upgrade_issue
from shipmill.ops.release_proposal import propose
from shipmill.ops.status_report import Issue, report
from shipmill.policy.autonomy import Autonomy
from tests import test_s158_triage_facts as nodes

from . import item_commands, questions
from .conftest import POLICY, FakeGitHub, Repo, at_day
from .test_breaking_hold import EVERY_BATCH as STABLE_LANE
from .test_breaking_hold import HEAD, HEADINGS, use_policy
from .test_lanes import plan
from .test_operate import FakeHttp, RefusingIssues, configure, fail_three_times, minutes, run
from .test_operate import failing as failing  # noqa: F401  (a fixture)
from .test_operate import setup as setup  # noqa: F401  (a fixture)
from .test_s158_item_cache import Forge
from .test_s158_triage_rules import Group, held_facts, rules, run_read
from .test_s169_status import Reads, host, shipmill
from .test_s169_status import checkout as status_checkout
from .test_status_picture import facts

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
    """The modules that call one of names, by any object's method or as a function"""
    for path in sorted(SRC.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                called = node.func
                name = called.attr if isinstance(called, ast.Attribute) else getattr(called, "id", None)
                if name in names:
                    yield path.relative_to(SRC).as_posix()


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
    tmp_path: Path, item: dict[str, Any], capsys: pytest.CaptureFixture[str], config: str = HEADLESS
) -> dict[str, Any]:
    """The issue's node in `items show`, in a checkout whose gate runs unattended, or as config says"""
    top = status_checkout(tmp_path / "shown", config, repo="o/r")
    forge = Forge()
    forge.put(item_facts.issue_facts(item, nodes.REPO, BOT))
    on = item_commands.host(lambda: "amy", "amy", lambda *a: "", lambda *a: None, tmp_path)  # type: ignore[arg-type]
    code = item_commands.main(
        ["items", "show", str(NUMBER), "--repo", str(top)],
        item_reads=lambda top, bot_login: forge,
        item_rules=triage_rules(on, lambda *a: BOT),
        now=nodes.T0,
        login_of=lambda *a: BOT,
    )
    said = capsys.readouterr()
    assert code == 0, said
    found = json.loads(said.out)["nodes"][f"o/r#{NUMBER}"]
    assert isinstance(found, dict)
    return found


def placed(tmp_path: Path, item: dict[str, Any], row: Mapping[str, Any]) -> tuple[str, str]:
    """Where `status` puts the issue a triage read gave row, and its step or kind"""
    bot = item["author"]["__typename"] == "Bot"
    author = Author(item["author"]["login"] + ("[bot]" if bot else ""), Association(item["authorAssociation"]), bot)
    at = nodes.stamp(str(item["updatedAt"]))
    listed = Listed(NUMBER, Kind.ISSUE, "t", at, Labels.of(n["name"] for n in item["labels"]["nodes"]), author=author)
    reads = Reads(rows=(), issues=(TriageRow.of(dict(row)),))
    root = status_checkout(tmp_path / "status", HEADLESS)
    given = host(tmp_path, reads, listing=lambda repo, top, recorded: Listing({NUMBER: listed}), mounts=lambda: "")
    ran = shipmill(given, "--repo", str(root), "status", "--json", "--limit", "all")
    for group, word in (("waits_on_you", "step"), ("next", "kind"), ("waits_on_others", "on")):
        for one in ran.answer[group]["items"]:
            if f"#{NUMBER}" in json.dumps(one):
                return group, str(one[word])
    raise AssertionError(ran.out)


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
    group, said = placed(tmp_path, item, row)
    if READS[module][1] == "maintainer":
        assert group == "waits_on_you" and written.step in said
    else:
        assert (group, said) == ("next", "triage")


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
    assert placed(tmp_path, item, row)[0] == "waits_on_you"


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


def test_status_gives_no_agent_an_issue_the_gates_own_read_leaves_to_a_person() -> None:
    """An attended read placed it with triage; the gate's newer readings say UNTRUSTED (D-16)"""
    attended = facts(issues=[Issue(NUMBER, "NEW")])
    assert [w.kind for w in report(attended).next.items] == ["triage"]
    found = report(replace(attended, untrusted=frozenset({NUMBER})))
    assert found.next.items == () and [s.action for s in found.waits_on_you.items] == ["do"]


def test_status_calls_only_the_workflow_bots_registered_issue_no_outsiders() -> None:
    def by(login: str, bot: bool) -> Listed:
        return Listed(NUMBER, Kind.ISSUE, "t", nodes.T0, Labels(), author=Author(login, Association.NONE, bot))

    own = frozenset({NUMBER})
    assert outsiders({NUMBER: by("github-actions[bot]", True)}, BOT, (), own) == {NUMBER: False}
    assert outsiders({NUMBER: by("github-actions[bot]", True)}, BOT, ()) == {NUMBER: True}
    assert outsiders({NUMBER: by("github-actions[bot]", False)}, BOT, (), own) == {NUMBER: True}
    assert outsiders({NUMBER: by("eve", False)}, BOT, (), own) == {NUMBER: True}


# -- no session gets a right it lacked --------------------------------------------------------------------


def test_only_the_config_upgrade_is_an_unattended_sessions_as_d30_had_it() -> None:
    assert [k.name for k in KINDS if k.takes is Takes.SESSION] == ["config upgrade"]
    assert all(k.state is not None for k in KINDS if k.takes is not Takes.SESSION)


@pytest.mark.parametrize("module", [m for m, (name, _) in WORKFLOWS.items() if name != "config upgrade"])
def test_nothing_said_on_the_issue_hands_it_to_an_unattended_session(
    tmp_path: Path, module: str, request: pytest.FixtureRequest
) -> None:
    """A question's label, its answer, a veto and a build verdict each leave the kind's state as it is"""
    made = WORKFLOWS[module][1](request)
    labelled = replace(made, labels=(*made.labels, "needs-decision", "planned"))
    said = (
        nodes.said(nodes.QUESTION, BOT, "NONE", 1),
        nodes.said("--x, please", minute=2),
        nodes.said(marked("Triage: **implement**."), BOT, "NONE", 3),
    )
    row = walked(tmp_path, node(labelled, WORKFLOW, "NONE", *said))
    assert (row["state"], row["holder"]) == READS[module]
    assert item_rules.STATE_ROWS[row["state"]].tier is None  # no tier of the walk hands it
    if kind(WORKFLOWS[module][0]).takes is Takes.PERSON:
        attended = walked(tmp_path, node(labelled, WORKFLOW, "NONE", *said), unattended=False)
        assert attended["state"] == "PROPOSED"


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


def test_the_facts_of_the_workflow_bots_issue_keep_its_opening_pairs_alone(request: pytest.FixtureRequest) -> None:
    """D-62: where the App is set nothing else the Bot's body holds is shipmill's"""
    made = release(request)
    made = replace(made, body=f"{made.body}\n\nWaits on #9.\n<!-- shipmill:link blocked-by=#9 -->")
    body = item_facts.issue_facts(node(made), nodes.REPO, BOT).body
    assert body is not None
    assert [m.kind for m in body.marks] == ["propose", "tag", "agent"]


def test_the_state_table_names_each_state_a_kind_gives() -> None:
    assert {"PROPOSED", "INCIDENT"} == issue_origin.STATES
    for k in KINDS:
        if k.state is not None:
            assert item_rules.STATE_ROWS[k.state].holder == k.holder
