"""Issue 4014: every GraphQL query and mutation src/shipmill sends is valid against GitHub's public
schema, offline and with no token, so a query GitHub would refuse fails a test before it fails a
call (#1836 sent a field list as its whole query and passed every test).

- tests/fixtures/github_schema.graphql is the schema, refreshed with
  `uv run python -m tests.github_schema` (tests/github_schema.py); CI never downloads it, and
  it is parsed once per process
- tests/graphql_scan.py finds every place in src that writes or sends GraphQL, by its source
- tests/graphql_sources.py registers each place and builds its documents as sent; a place the
  registry lacks, or an entry the scan no longer finds, fails here by name"""

import datetime as dt
import textwrap
from pathlib import Path

import pytest
from graphql import GraphQLSchema

import tests.graphql_scan as graphql_scan
from tests import github_schema
from tests.github_schema import problems, schema
from tests.graphql_scan import Way, places, scan
from tests.graphql_sources import REGISTRY, Builds, Passes, Sends, documents, query_of, sent, unregistered

BUILT = sorted(key for key, entry in REGISTRY.items() if isinstance(entry, Builds))

# #1836: `link --child` sent the mutation's field list as its whole query
FIELD_LIST = "addSubIssue(input: {issueId: $one, subIssueId: $other}) { issue { id } }"
NO_FIELD = "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) { shipmillLane } }"
WRONG_TYPE = (
    "query($owner: String!, $name: String!, $number: String!) {"
    " repository(owner: $owner, name: $name) { issue(number: $number) { title } } }"
)
VALID = (
    "query($owner: String!, $name: String!, $number: Int!) {"
    " repository(owner: $owner, name: $name) { issue(number: $number) { title } } }"
)


@pytest.fixture(scope="module")
def github() -> GraphQLSchema:
    return schema()


@pytest.mark.parametrize("key", BUILT)
def test_each_query_src_sends_is_valid_against_the_schema(key: str, github: GraphQLSchema) -> None:
    found = documents(key)
    assert found, f"{key} builds no document"
    for document in found:
        assert problems(document, github) == [], f"{key} sends a query GitHub refuses:\n{document}"


@pytest.fixture(scope="module")
def found() -> dict[str, frozenset[Way]]:
    return places()


def test_every_place_the_scan_finds_is_registered(found: dict[str, frozenset[Way]]) -> None:
    missing = unregistered(found)
    assert missing == [], f"GraphQL places in src the test doesn't reach; add each to graphql_sources.py: {missing}"
    stale = sorted(set(REGISTRY) - set(found))
    assert stale == [], f"entries of tests/graphql_sources.py no place in src matches any more: {stale}"


def test_a_place_that_writes_a_query_builds_it(found: dict[str, frozenset[Way]]) -> None:
    written = sorted(key for key, ways in found.items() if Way.WRITES in ways)
    assert [key for key in written if not isinstance(REGISTRY[key], Builds)] == []


def test_a_place_that_sends_another_places_queries_names_one_that_builds() -> None:
    named = [(key, to) for key, entry in REGISTRY.items() if isinstance(entry, Sends) for to in entry.keys]
    assert named
    assert [(key, to) for key, to in named if not isinstance(REGISTRY.get(to), Builds)] == []
    assert all(entry.why for entry in REGISTRY.values() if isinstance(entry, Passes))


def test_the_validator_refuses_the_field_list_1836_sent(github: GraphQLSchema) -> None:
    assert problems(FIELD_LIST, github)
    assert problems(f"mutation($one: ID!, $other: ID!) {{ {FIELD_LIST} }}", github) == []


def test_the_validator_refuses_a_field_the_schema_lacks(github: GraphQLSchema) -> None:
    assert any("shipmillLane" in said for said in problems(NO_FIELD, github))


def test_the_validator_refuses_a_variable_of_the_wrong_type(github: GraphQLSchema) -> None:
    assert any("$number" in said for said in problems(WRONG_TYPE, github))
    assert problems(VALID, github) == []


def test_the_validator_reads_mutually_exclusive_leaves_as_github_does(github: GraphQLSchema) -> None:
    """GitHub answers an Issue's and a PullRequest's `state` side by side (relation.ITEM, triage's
    states_query), which graphql-core's shape rule refuses; only that reason is let through"""
    both = '{ repository(owner: "o", name: "r") { issueOrPullRequest(number: 1) {'
    assert problems(f"{both} ... on Issue {{ state }} ... on PullRequest {{ state }} }} }} }}", github) == []
    assert problems(f"{both} ... on Issue {{ state: title }} ... on Issue {{ state }} }} }} }}", github)


def test_the_validator_lets_through_only_one_field_under_one_key(github: GraphQLSchema) -> None:
    """The relaxation above is for one field, asked alike, whose leaf types differ by the parent's
    type; two different fields under one key, at any depth, are refused as graphql-core refuses them"""
    both = '{ repository(owner: "o", name: "r") { issueOrPullRequest(number: 1) {'
    assert problems(f"{both} ... on Issue {{ x: state }} ... on PullRequest {{ x: state }} }} }} }}", github) == []
    assert problems(f"{both} ... on Issue {{ x: title }} ... on PullRequest {{ x: number }} }} }} }}", github)
    nested = "... on Issue { m: milestone { n: number } } ... on PullRequest { m: milestone { n: title } }"
    assert problems(f"{both} {nested} }} }} }}", github)


def test_the_scan_finds_a_bare_query_sent_through_a_sender_by_name(tmp_path: Path) -> None:
    package = tmp_path / "shipmill"
    package.mkdir()
    (package / "bare.py").write_text(
        textwrap.dedent(
            """
            from shipmill.forge.intake_runs import graphql_or_unreadable


            def viewer(execute):
                return graphql_or_unreadable(execute, "{ viewer { login } }", {})
            """
        ),
        encoding="utf-8",
    )
    # a module holding none of the words query, mutation, subscription or graphql
    (package / "pieces.py").write_text(
        textwrap.dedent(
            """
            HEAD = "{ viewer { "


            def login(run, fields):
                return run.repository(run, '{ repository(owner: "o", name: "r") { ' + fields + " } }", {})


            def named(run, fields):
                return run(HEAD + fields + " } }", {})
            """
        ),
        encoding="utf-8",
    )
    found = {(p.key, p.way) for p in scan(package, tmp_path)}
    assert {
        ("shipmill.bare:viewer", Way.WRITES),
        ("shipmill.pieces:login", Way.WRITES),
        ("shipmill.pieces:named", Way.WRITES),
    } <= found
    assert "shipmill.bare:viewer" in unregistered(p.key for p in scan(package, tmp_path))


def test_the_scan_finds_a_whole_shorthand_query_and_no_braces_that_arent_one(tmp_path: Path) -> None:
    package = tmp_path / "shipmill"
    package.mkdir()
    (package / "braces.py").write_text(
        textwrap.dedent(
            """
            VIEWER = "{ viewer { login } }"
            REPO = "{owner}/{repo}"
            FIELDS = " { pageInfo { hasNextPage endCursor } nodes { "


            def said(run, owner, name):
                run("{owner}/{repo}".format(owner=owner, repo=name))
                run('{"query": "x", "variables": {}}')
                run(f"{owner}/{name} {{ x }}")
                marker = f"{{{owner}}}"  # a placeholder, not a query, though its braces balance
                return read(REPO, {"a": {"b": 1}})


            def listed(run, fields):
                return run(FIELDS + fields, {})
            """
        ),
        encoding="utf-8",
    )
    # a selection handed to a sender as the whole query, as #1836 sent one, is a place the registry builds
    assert {(p.key, p.way) for p in scan(package, tmp_path)} == {
        ("shipmill.braces:VIEWER", Way.WRITES),
        ("shipmill.braces:listed", Way.WRITES),
    }


def test_every_sender_in_src_is_one_the_scan_knows(found: dict[str, frozenset[Way]]) -> None:
    named = graphql_scan.senders(found_places=found)
    unknown = {name: key for name, key in named.items() if name not in graphql_scan.SENDERS}
    assert unknown == {}, f"senders in src the scan doesn't know; add each to SENDERS in graphql_scan.py: {unknown}"
    assert sorted(graphql_scan.SENDERS - set(named)) == [], "names in SENDERS no sender in src has any more"


def test_a_sender_added_to_src_is_found(tmp_path: Path) -> None:
    package = tmp_path / "shipmill"
    package.mkdir()
    (package / "new_sender.py").write_text(
        textwrap.dedent(
            """
            def ask_github(execute, query, variables):
                return execute(["gh", "api", "graphql", "-f", f"query={query}"])


            def relay(execute, query):
                return ask_github(execute, query, {})


            def keyed(query):
                return len(query)
            """
        ),
        encoding="utf-8",
    )
    found = graphql_scan.senders(package, tmp_path)
    assert found == {"ask_github": "shipmill.new_sender:ask_github", "relay": "shipmill.new_sender:relay"}
    assert set(found) - graphql_scan.SENDERS == {"ask_github", "relay"}


def test_a_query_added_to_src_that_no_entry_builds_fails_by_name(tmp_path: Path) -> None:
    package = tmp_path / "shipmill" / "forge"
    package.mkdir(parents=True)
    (package / "budget.py").write_text('RATE_QUERY = "query { rateLimit { cost } }"\n', encoding="utf-8")
    (package / "new_reads.py").write_text('NEW = "query { viewer { login } }"\n', encoding="utf-8")
    assert unregistered(p.key for p in scan(tmp_path / "shipmill", tmp_path)) == ["shipmill.forge.new_reads:NEW"]


def test_the_scan_finds_a_query_a_module_writes_or_sends(tmp_path: Path) -> None:
    package = tmp_path / "shipmill"
    package.mkdir()
    (package / "added.py").write_text(
        textwrap.dedent(
            '''
            """A module whose docstring says query($a: Int) { x } without writing one"""

            LIST = "query($owner: String!) { repository(owner: $owner, name: \\"r\\") { id } }"
            PROSE = "the query (#754) reads one page; mutation { } is prose here"
            SAID = "query (spec 094) reads the record"
            ASKED = f"query {PROSE} failed"


            def build(n):
                return f"mutation($id: ID!) {{ closeIssue(input: {{issueId: $id}}) {{ clientMutationId }} }}"


            def send(run, fields):
                return run(["gh", "api", "graphql", "-f", f"query={fields}"])


            def viewer(run):
                return run(["api", "graphql", "-f", "query={viewer{login}}"])
            '''
        ),
        encoding="utf-8",
    )
    found = {(p.key, p.way) for p in scan(package, tmp_path)}
    assert found == {
        ("shipmill.added:LIST", Way.WRITES),
        ("shipmill.added:build", Way.WRITES),
        ("shipmill.added:send", Way.SENDS),
        ("shipmill.added:viewer", Way.SENDS),
        ("shipmill.added:viewer", Way.WRITES),
    }


def test_the_recorder_takes_the_query_as_the_call_carries_it() -> None:
    assert query_of([["gh", "api", "graphql", "-f", "owner=o", "-f", "query={ viewer { login } }"]]) == (
        "{ viewer { login } }"
    )
    body = '{"query": "mutation { x }", "variables": {}}'
    assert query_of(["api", "graphql", "--input", "-", body]) == "mutation { x }"
    assert query_of(["o/r", "query { viewer { login } }", {"owner": "o"}, "a step"]) == "query { viewer { login } }"
    assert query_of(["gh", "pr", "list"]) is None
    assert sent(lambda run: run("query { viewer { login } }", {})) == "query { viewer { login } }"


def test_the_saved_schema_names_its_source_and_day() -> None:
    first = github_schema.SAVED.read_text(encoding="utf-8").partition("\n")[0] + "\n"
    day = first.rstrip().rpartition(" ")[2]
    assert first == github_schema.header(dt.date.fromisoformat(day))
