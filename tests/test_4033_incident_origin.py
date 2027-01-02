"""#4033, D-16, D-267: the gate's INCIDENT_OPEN row takes who holds an open issue with the incident label from the
rule every other reader asks, `issue_origin.origin` and the question rule (`item_rules.gate_rule`), with no check of
its own for incidents. shipmill's incident and a trusted person's keep their row, which a session takes up; an
outsider's is the maintainer's to read, an unknown author's nobody's, and one with an open question the maintainer's
until a trusted answer. The change check's one query (D-58) and the watch's own read carry what that rule reads"""

import datetime as dt
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands import state_watch
from shipmill.domain import author
from shipmill.domain.gate import watch_facts
from shipmill.forge import change_check, watch_reads
from tests import test_s158_triage_facts as nodes

from .gate_world import NEW, World, Worlds, of_repo, page
from .test_4027_issue_origin import INCIDENT, NUMBER, placed, shown, walked
from .test_s169_watch_tiers import repo_with

NOW = dt.datetime(2026, 12, 24, 1, 0, tzinfo=dt.UTC)
BOT = nodes.BOT
APP = {"__typename": "Bot", "login": "shipmill-app"}
WORKFLOW = {"__typename": "Bot", "login": "github-actions"}
AMY = {"__typename": "User", "login": "amy"}
EVE = {"__typename": "User", "login": "eve"}
KIM = {"__typename": "User", "login": "kim"}  # a person with write access whose association reads CONTRIBUTOR
OTHER_APP = {"__typename": "Bot", "login": "another-app"}
DOWN = "The site is down since the last deploy"
CONFIG = """name = "app"
mode = "off"

[lanes.stable]

[environments.staging]
lane = "stable"
workflow = "deploy.yml"

[agents]
prompt = "/t"
mode = "headless"
app_id = 7
"""


def incident(
    *said: dict[str, Any],
    by: Mapping[str, str] | None = AMY,
    association: str = "OWNER",
    body: str = DOWN,
    labels: tuple[str, ...] = ("incident",),
) -> dict[str, Any]:
    """An open issue with the incident label as a read of its author, body and comments gives it"""
    return nodes.issue(*said, labels=labels, by=by, association=association, body=body, number=NUMBER)  # type: ignore[arg-type]


def known(node: Mapping[str, Any]) -> watch_facts.Known:
    """What the change check read, the incident among it as its one query gave it"""
    author_login = (node.get("author") or {}).get("login", "ghost")
    listed = {
        "number": node["number"],
        "title": "staging is down",
        "createdAt": node["createdAt"],
        "author": author_login,
        "labels": sorted(n["name"] for n in node["labels"]["nodes"]),
        "closing_prs": [],
        "node": dict(node),
    }
    data = {"default_branch": "main", "held": False, "prs": [], "incidents": [listed], "runs": [], "base_read": False}
    return watch_facts.known_of(data, "known.json")


def tier_one(
    tmp_path: Path, node: Mapping[str, Any], trusted_only: bool = True, bot_login: str | None = BOT
) -> list[str]:
    """The states of tier 1's rows about the incident, as the gate's walk reads them (--trusted-only when unattended)"""
    root = tmp_path / "checkout"
    root.mkdir(parents=True)
    asked = state_watch.Asked("o/r", tier=1, trusted_only=trusted_only, bot_login=bot_login)
    w = state_watch.Watch(asked, repo_with(root, CONFIG), NOW, state_watch.config_of(root), known(node))
    return [r.state for r in state_watch.tier_rows(w, 1) if r.subject == f"#{NUMBER}"]


def question_asked() -> dict[str, Any]:
    return nodes.said(nodes.QUESTION, BOT, "NONE", 1)


def answered_by_amy() -> dict[str, Any]:
    return nodes.said("--x, please", "amy", "OWNER", 2)


# -- who wrote it ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("by", "association", "body"),
    [
        (APP, "NONE", INCIDENT),  # operate.yml with the App's token
        (WORKFLOW, "NONE", INCIDENT),  # operate.yml with the workflow's own token, the incident pair and label
        (AMY, "OWNER", DOWN),  # a maintainer who opened it by hand
        (AMY, "MEMBER", DOWN),
        (AMY, "COLLABORATOR", DOWN),
    ],
    ids=["app", "workflow-bot", "owner", "member", "collaborator"],
)
def test_shipmills_and_a_trusted_persons_incident_keep_their_row(
    tmp_path: Path, by: Mapping[str, str], association: str, body: str
) -> None:
    assert tier_one(tmp_path, incident(by=by, association=association, body=body)) == ["INCIDENT_OPEN"]


def test_a_person_with_write_access_whose_association_reads_as_an_outsider_keeps_the_row(tmp_path: Path) -> None:
    """D-223: the repo's permission read trusts them, as it does everywhere else"""
    with author.permissions(lambda login: "write" if login == "kim" else "none"):
        assert tier_one(tmp_path, incident(by=KIM, association="CONTRIBUTOR")) == ["INCIDENT_OPEN"]


@pytest.mark.parametrize(
    ("by", "association", "body"),
    [
        (EVE, "NONE", DOWN),
        (EVE, "CONTRIBUTOR", DOWN),
        (EVE, "NONE", INCIDENT),  # the incident pair in an outsider's body proves nothing
        (WORKFLOW, "NONE", DOWN),  # any workflow writes as the workflows' Bot: without the pair it is an outsider's
        (None, "NONE", DOWN),  # a deleted account
    ],
    ids=["outsider", "contributor", "outsider-with-pair", "workflow-bot-without-pair", "ghost"],
)
def test_an_outsiders_issue_with_the_incident_label_gives_no_session_a_row(
    tmp_path: Path, by: Mapping[str, str] | None, association: str, body: str
) -> None:
    """Someone with triage access, a template or a labelling workflow put the label on it"""
    node = incident(by=by, association=association, body=body)
    assert tier_one(tmp_path, node) == []
    # an attended gate reads it as before: a person at the gate reads what the session reads (D-16)
    assert tier_one(tmp_path / "attended", node, trusted_only=False) == ["INCIDENT_OPEN"]


def test_an_incident_whose_author_is_not_known_is_nobodys(tmp_path: Path) -> None:
    """The config names an App whose login this host doesn't know, and a Bot opened the issue"""
    assert tier_one(tmp_path, incident(by=OTHER_APP, association="NONE"), bot_login=None) == []


def test_a_trusted_bots_incident_is_known_without_the_apps_login(tmp_path: Path) -> None:
    assert tier_one(tmp_path, incident(by=OTHER_APP, association="MEMBER"), bot_login=None) == ["INCIDENT_OPEN"]


# -- an open question -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("by", "association", "body"),
    [(APP, "NONE", INCIDENT), (WORKFLOW, "NONE", INCIDENT), (AMY, "OWNER", DOWN)],
    ids=["app", "workflow-bot", "owner"],
)
def test_an_incident_with_an_open_question_is_the_maintainers_until_a_trusted_answer(
    tmp_path: Path, by: Mapping[str, str], association: str, body: str
) -> None:
    labels = ("incident", "needs-decision")
    asked = incident(question_asked(), by=by, association=association, body=body, labels=labels)
    assert tier_one(tmp_path / "asked", asked) == []
    done = incident(question_asked(), answered_by_amy(), by=by, association=association, body=body, labels=labels)
    assert tier_one(tmp_path / "answered", done) == ["INCIDENT_OPEN"]


def test_an_outsiders_answer_leaves_the_question_open(tmp_path: Path) -> None:
    labels = ("incident", "needs-decision")
    eve = nodes.said("--x, please", "eve", "NONE", 2)
    assert tier_one(tmp_path, incident(question_asked(), eve, labels=labels)) == []


# -- the three commands agree -----------------------------------------------------------------------------------------


def rows_of(tmp_path: Path, node: dict[str, Any]) -> tuple[Any, ...]:
    root = tmp_path / "rows"
    root.mkdir()
    asked = state_watch.Asked("o/r", tier=1, trusted_only=True, bot_login=BOT)
    w = state_watch.Watch(asked, repo_with(root, CONFIG), NOW, state_watch.config_of(root), known(node))
    return tuple(state_watch.tier_rows(w, 1))


def test_an_outsiders_incident_is_the_maintainers_in_the_walk_items_show_and_status(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    node = incident(by=EVE, association="NONE")
    rows = rows_of(tmp_path, node)
    assert [r for r in rows if r.agent] == []  # no session gets it
    row = walked(tmp_path, node)
    assert (row["state"], row["holder"]) == ("UNTRUSTED", "maintainer")
    found = shown(tmp_path, node, capsys)
    assert (found["state"], found["holder"]) == ("UNTRUSTED", "maintainer")
    where = placed(tmp_path, node, *rows)
    assert (where["group"], where["action"], where["outsider"]) == ("waits_on_you", "do", True)
    assert "incident label" in where["said"]  # a real incident isn't lost: the maintainer is told to read it


def test_an_incident_with_an_open_question_is_the_maintainers_in_the_walk_items_show_and_status(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    node = incident(question_asked(), labels=("incident", "needs-decision"))
    rows = rows_of(tmp_path, node)
    assert [r for r in rows if r.agent] == []
    row = walked(tmp_path, node)
    assert (row["state"], row["holder"]) == ("NEEDS_DECISION", "maintainer")
    assert shown(tmp_path, node, capsys)["state"] == "NEEDS_DECISION"
    where = placed(tmp_path, node, *rows)
    assert (where["group"], where["action"]) == ("waits_on_you", "answer")


def test_a_trusted_persons_incident_is_a_sessions_in_the_walk_items_show_and_status(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    node = incident()
    rows = rows_of(tmp_path, node)
    assert [r.state for r in rows if r.agent] == ["INCIDENT_OPEN"]
    assert walked(tmp_path, node)["holder"] == "agent"
    assert shown(tmp_path, node, capsys)["holder"] == "agent"
    where = placed(tmp_path, node, *rows)
    assert (where["group"], where["said"]) == ("next", "triage")


# -- what the reads carry -------------------------------------------------------------------------------------------


def test_the_change_checks_one_query_carries_what_the_rule_reads(tmp_path: Path) -> None:
    """D-58: each incident's author, association, body and comments are fields of the same query, and the known
    incidents the tier reads hold them"""
    asked: list[str] = []
    node = incident(by=EVE, association="NONE")
    listed = {**node, "closedByPullRequestsReferences": {"nodes": []}}

    def graphql(query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        asked.append(query)
        target: dict[str, Any] = {"oid": "h1", "statusCheckRollup": None, "history": {"nodes": []}}
        branch = {"defaultBranchRef": {"name": "main", "target": target}, "latestRelease": None}
        none = page()
        return of_repo(**branch, updated=none, pulls=none, incidents=page(listed), closed=none)

    def rest(path: str) -> Any:
        raise AssertionError(path)

    found = change_check.check("o/r", NOW, "incident", (), graphql, rest, NOW, BOT, True)
    [query] = asked
    incidents = query[query.index("incidents:") : query.index("closed:")]
    for field in ("authorAssociation", "author { __typename login }", "body", "comments("):
        assert field in incidents, field
    read = watch_facts.known_of(json.loads(json.dumps(found.known)), "known.json")
    root = tmp_path / "checkout"
    root.mkdir()
    w = state_watch.Watch(
        state_watch.Asked("o/r", tier=1, trusted_only=True, bot_login=BOT),
        repo_with(root, CONFIG),
        NOW,
        state_watch.config_of(root),
        read,
    )
    assert [r.state for r in state_watch.tier_rows(w, 1)] == []


def test_the_watchs_own_read_of_the_incidents_carries_what_the_rule_reads() -> None:
    """Without the change check's read, tier 1 and the full report read the incidents themselves"""
    calls: list[list[str]] = []
    eve = incident(by=EVE, association="NONE")
    listed = {
        "number": NUMBER,
        "title": "staging is down",
        "body": DOWN,
        "createdAt": nodes.OPENED,
        "closedAt": None,
        "stateReason": None,
        "author": {"login": "eve", "is_bot": False},
        "labels": [{"name": "incident"}],
        "closedByPullRequestsReferences": [],
    }

    def read(cmd: list[str]) -> str:
        calls.append(cmd)
        if cmd[:2] == ["gh", "issue"]:
            return json.dumps([listed])
        assert cmd[:3] == ["gh", "api", "graphql"]
        return json.dumps({"data": {"repository": {f"n{NUMBER}": eve}}})

    [issue] = watch_reads.fetch_incidents(read, "o/r", "incident")
    assert issue.node is not None and issue.node["authorAssociation"] == "NONE"
    assert [c[:3] for c in calls] == [["gh", "issue", "list"], ["gh", "api", "graphql"]]


# -- the gate's walk ------------------------------------------------------------------------------------------------

WORLD = """name = "web"
mode = "release"
branch = "main"
version_files = "pyproject"

[changelog]
style = "keep-a-changelog"

[bump]
from = "headings"
major = ["Breaking"]
minor = ["Added", "Changed"]
patch = ["Fixed"]

[lanes.stable]
schedule = ["Mon 07:00 UTC"]
github_release = true

[environments.production]
lane = "stable"
workflow = "deploy.yml"

[agents]
identity = "host"
mode = "headless"
prompt = "/t"
"""


def labelled_world(world: World, by: Mapping[str, str], association: str) -> None:
    """The repo's open issue #9 carries the incident label, written by `by`, in every read of the tick, and the
    change check's incidents list it"""

    def put(found: Any) -> Any:
        if isinstance(found, list):
            return [put(one) for one in found]
        if not isinstance(found, dict):
            return found
        found = {key: put(value) for key, value in found.items()}
        if found.get("number") == NEW and "authorAssociation" in found:
            labels = {**found["labels"], "nodes": [{"name": "incident"}]}
            found |= {"author": dict(by), "authorAssociation": association, "body": DOWN, "labels": labels}
        return found

    path = world.root / "answers.json"
    answers = put(json.loads(path.read_text(encoding="utf-8")))
    issue = next(
        node
        for value in answers.values()
        if isinstance(value, dict)
        for node in value.get("data", {}).get("repository", {}).get("updated", {}).get("nodes", [])
    )
    listed = {**issue, "closedByPullRequestsReferences": {"nodes": []}}
    for key, value in answers.items():
        repository = value.get("data", {}).get("repository") if isinstance(value, dict) else None
        if isinstance(repository, dict) and "incidents" in repository:
            repository["incidents"] = page(listed)
        answers[key] = value
    world.answer(answers)


@pytest.mark.parametrize(
    ("by", "association", "handed"),
    [(EVE, "NONE", False), (AMY, "OWNER", True)],
    ids=["outsider", "owner"],
)
def test_the_gates_walk_hands_an_incident_by_who_wrote_it(
    worlds: Worlds, by: Mapping[str, str], association: str, handed: bool
) -> None:
    world = worlds.made(WORLD, under="world")
    labelled_world(world, by, association)
    ran = world.gate("--dry-run", "--walk", "--json")
    assert ran.returncode == 0, ran.stderr
    said = json.loads(ran.stdout)
    hands = [one for one in said["items"] if one.get("walk") == "hand" and f"#{NEW}" in json.dumps(one)]
    assert bool(hands) is handed, json.dumps(said["items"])
    if not handed:
        [found] = [one for one in said["items"] if one.get("number") == NEW]
        assert (found["state"], found["holder"]) == ("UNTRUSTED", "maintainer")
