"""#2054: a request product intake grouped into an opportunity that has since closed reads
OPPORTUNITY_CLOSED in triage_state.py, an action whose triage closes it, and `shipmill status
--item` says it waits on that triage pass, not on a product intake pass that never runs"""

import json
import re
import subprocess
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill import item_rules
from shipmill.commands import state_triage
from shipmill.domain.items import triage_rows, triage_text
from shipmill.forge import item_facts
from shipmill.state import triage as triage_state

from . import items, verdicts
from .in_process import gh_answering, triage_run
from .moved_commands import help_of
from .test_triage_state import first_page, open_issue

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

REPO = ("o", "r")


def grouped(n: int) -> str:
    """The opportunity verdict on a request grouped into #n"""
    return verdicts.grouped(f"#{n}")


HANDED = verdicts.verdict("opportunity", ". A new capability: it goes to product intake.")


@pytest.fixture(scope="module")
def ts() -> ModuleType:
    return triage_state


def said(body: str, by: str = "MEMBER", at: str = "2026-11-03T09:00:00Z") -> dict[str, Any]:
    return {"body": body, "createdAt": at, "author": {"__typename": "User", "login": "ana"}, "authorAssociation": by}


def request(number: int, *bodies: str | dict[str, Any], labels: tuple[str, ...] = ()) -> dict[str, Any]:
    """An open request, its comments oldest first, each a trusted member's unless given whole"""
    return open_issue(number, [said(b) if isinstance(b, str) else b for b in bodies], labels)


def closed_node(reason: str, *labels: str) -> dict[str, Any]:
    return {
        "__typename": "Issue",
        "state": "CLOSED",
        "stateReason": reason,
        "closedAt": "2026-11-19T10:00:00Z",
        "labels": {"nodes": [{"name": n} for n in labels]},
    }


# -- which opportunity a request was grouped into ----------------------------------------------


def test_2054_the_newest_trusted_opportunity_verdict_names_the_opportunity() -> None:
    assert triage_text.grouped_opportunity(request(7, grouped(8)), "Triage:", None, REPO) == ("o", "r", 8)
    # a hold sentence in that verdict is prose, which names nothing (S-160-23)
    held = request(7, verdicts.verdict("opportunity", ": handed over. On hold: waits on o/r#8, its opportunity."))
    assert triage_text.grouped_opportunity(held, "Triage:", None, REPO) is None
    # the newest trusted verdict counts: a later one of another kind names none
    later = request(7, grouped(8), verdicts.verdict("clarify", ": which flag?"))
    assert triage_text.grouped_opportunity(later, "Triage:", None, REPO) is None
    # handed to intake, never grouped
    assert triage_text.grouped_opportunity(request(7, HANDED), "Triage:", None, REPO) is None
    # an opportunity issue itself is the maintainer's to accept, never a grouped request
    own = request(8, grouped(8), labels=("opportunity",))
    assert triage_text.grouped_opportunity(own, "Triage:", None, REPO) is None
    # another repo's issue is no opportunity of this one
    other = request(7, verdicts.grouped("acme/web#8"))
    assert triage_text.grouped_opportunity(other, "Triage:", None, REPO) is None


def test_3491_the_facts_name_the_opportunity_of_the_items_own_repo_as_the_text_does() -> None:
    """A verdict may name another repo's item first: the own repo's one is the opportunity"""
    for named, own in ((("acme/web#8", "#9"), 9), (("acme/web#8",), None), (("#7", "#9"), None)):
        node = request(7, verdicts.verdict("opportunity", ": grouped.", grouped=named))
        facts = item_facts.issue_facts(node, REPO)
        said_by_facts = item_rules.opportunity_rule(facts, None)
        assert said_by_facts == triage_text.grouped_opportunity(node, "Triage:", None, REPO)
        assert said_by_facts == (None if own is None else ("o", "r", own))


def test_2054_an_untrusted_authors_grouped_into_comment_is_ignored() -> None:
    """D-16: an outsider's triage comment neither groups a request nor names its opportunity"""
    spoofed = request(7, HANDED, said(grouped(8), by="NONE", at="2026-11-04T09:00:00Z"))
    assert triage_text.grouped_opportunity(spoofed, "Triage:", None, REPO) is None
    alone = request(7, said(grouped(8), by="CONTRIBUTOR"))
    assert triage_text.grouped_opportunity(alone, "Triage:", None, REPO) is None
    bot = request(7, {**said(grouped(8), by="NONE"), "author": {"__typename": "Bot", "login": "app"}})
    assert triage_text.grouped_opportunity(bot, "Triage:", "app[bot]", REPO) == ("o", "r", 8)


# -- the state it reads --------------------------------------------------------------------------


OPPORTUNITY = ("o", "r", 8)
SHIPPED = ("OPPORTUNITY_CLOSED", "opportunity #8 closed planned")
DECLINED = ("OPPORTUNITY_CLOSED", "opportunity #8 closed declined")


@pytest.mark.parametrize(
    ("found", "state", "planned", "expected"),
    [
        (("TRIAGED", ""), "CLOSED", {OPPORTUNITY}, SHIPPED),
        (("TRIAGED", ""), "NOT_PLANNED", set(), DECLINED),
        (("TRIAGED", ""), "CLOSED", set(), DECLINED),
        # accepted, then closed as not planned with the label left on: nothing shipped
        (("TRIAGED", ""), "NOT_PLANNED", {OPPORTUNITY}, DECLINED),
        # a hold on it that closed reads UNBLOCKED today: the request's end is triage's close
        (("UNBLOCKED", "o/r#8:closed"), "CLOSED", {OPPORTUNITY}, SHIPPED),
        # open: as before
        (("TRIAGED", ""), "OPEN", set(), ("TRIAGED", "")),
        (("BLOCKED", "o/r#8:open"), "OPEN", set(), ("BLOCKED", "o/r#8:open")),
        # a postponed label still wins, as do a question and a pull request in flight
        (("POSTPONED", ""), "CLOSED", {OPPORTUNITY}, ("POSTPONED", "")),
        (("NEEDS_DECISION", ""), "CLOSED", set(), ("NEEDS_DECISION", "")),
        (("IN_PROGRESS", "#9:open"), "CLOSED", set(), ("IN_PROGRESS", "#9:open")),
    ],
)
def test_2054_a_request_whose_opportunity_closed_reads_opportunity_closed(
    found: tuple[str, str], state: str, planned: set[Any], expected: tuple[str, str]
) -> None:
    assert item_rules.opportunity_closed(found, OPPORTUNITY, {OPPORTUNITY: state}, frozenset(planned)) == expected


def test_2054_a_request_never_grouped_reads_as_before() -> None:
    assert item_rules.opportunity_closed(("TRIAGED", ""), None, {OPPORTUNITY: "CLOSED"}, frozenset()) == ("TRIAGED", "")
    # an opportunity whose state wasn't read (no node) holds its reading
    assert item_rules.opportunity_closed(("TRIAGED", ""), OPPORTUNITY, {}, frozenset()) == ("TRIAGED", "")


def test_2054_it_is_an_action_named_in_the_help_and_the_docstring() -> None:
    assert "OPPORTUNITY_CLOSED" in triage_rows.ACTION
    assert "OPPORTUNITY_CLOSED" in str(state_triage.__doc__)
    assert "OPPORTUNITY_CLOSED" in help_of("state", "triage")


def test_2054_the_states_read_asks_labels_only_of_the_opportunities(ts: ModuleType) -> None:
    held, opportunity = ("other", "lib", 5), ("o", "r", 8)
    query = ts.states_query([held, opportunity], labelled=frozenset({opportunity}))
    parts = query.split("r1:")
    assert "labels" not in parts[0] and "labels(first:" in parts[1]
    assert ts.states_query([held]) == ts.states_query([held], labelled=frozenset())


# -- the script, end to end over a fake gh -------------------------------------------------------


PERMISSION_READ = re.compile(r"repos/o/r/collaborators/([^/]+)/permission")  # D-223


def run(
    tmp_path: Path,
    issues: list[dict[str, Any]],
    nodes: dict[str, Any],
    *args: str,
    asked: list[str] | None = None,
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    """triage_state.py --json in this process (#3141) over a stand-in gh that answers the states
    read alias by alias from nodes and every other query with the first page, and logs each
    GraphQL query so a test sees what was read. D-223's permission read of an author whose
    association reads NONE or CONTRIBUTOR answers `read`, an outsider's, its login logged in
    asked rather than among the queries"""
    data = json.dumps({"data": {"repository": first_page(issues)}})
    given = json.loads(json.dumps(nodes))
    queries: list[str] = []

    def answer(args: list[str]) -> str:
        permission = PERMISSION_READ.fullmatch(args[1]) if args[:1] == ["api"] and len(args) > 1 else None
        if permission is not None:
            if asked is not None:
                asked.append(permission.group(1))
            return json.dumps({"permission": "read"})
        query = next((a[len("query=") :] for a in args if a.startswith("query=")), "")
        queries.append(query)
        if "issueOrPullRequest" not in query:
            return data
        prefix = r'(r\d+): repository\(owner: "o", name: "r"\) '
        found = re.findall(prefix + r"\{ issueOrPullRequest\(number: (\d+)\)", query)
        return json.dumps({"data": {alias: {"issueOrPullRequest": given.get(n)} for alias, n in found}})

    proc = triage_run(tmp_path, gh_answering(answer), "o/r", "--json", *args)
    return proc, queries


def test_2054_the_script_reads_each_closed_opportunity_in_one_states_read(tmp_path: Path) -> None:
    open_opportunity = request(
        12, verdicts.verdict("opportunity", ": proposed to the maintainer."), labels=("opportunity",)
    )
    open_opportunity["body"] = items.opportunity(["#11"], rest="## Outcome\n\nFaster")
    open_opportunity["createdAt"] = "2026-09-01T09:00:00Z"  # as the read asks: the body's facts hold its item pair
    issues = [
        request(7, HANDED, grouped(8)),  # grouped into #8, closed planned
        request(9, grouped(10)),  # grouped into #10, closed not planned
        request(11, grouped(12)),  # grouped into #12, open
        request(13, HANDED),  # never grouped
        request(14, HANDED, said(grouped(8), by="NONE", at="2026-11-05T09:00:00Z")),  # an outsider's
        open_opportunity,
    ]
    nodes = {"8": closed_node("COMPLETED", "opportunity", "planned"), "10": closed_node("NOT_PLANNED", "opportunity")}
    proc, queries = run(tmp_path, issues, nodes)
    assert proc.returncode == 1, proc.stderr  # an action
    rows = {r["number"]: r for r in map(json.loads, proc.stdout.splitlines())}
    assert {n: (r["state"], r["note"]) for n, r in rows.items()} == {
        7: ("OPPORTUNITY_CLOSED", "opportunity #8 closed planned"),
        9: ("OPPORTUNITY_CLOSED", "opportunity #10 closed declined"),
        11: ("TRIAGED", ""),
        12: ("TRIAGED", ""),
        13: ("TRIAGED", ""),
        14: ("TRIAGED", ""),
    }
    assert rows[11]["grouped"] == [12] and "grouped" not in rows[13]  # #1643's rows as before
    reads = [q for q in queries if "issueOrPullRequest" in q]
    assert len(reads) == 1  # one read, the open #12 never asked
    asked = re.findall(r"issueOrPullRequest\(number: (\d+)\)", reads[0])
    assert sorted(map(int, asked)) == [8, 10]


def test_2054_without_a_grouped_request_no_states_read_runs(tmp_path: Path) -> None:
    proc, queries = run(tmp_path, [request(13, HANDED)], {})
    assert proc.returncode == 0, proc.stderr
    assert not any("issueOrPullRequest" in q for q in queries)
