"""The registry of every place in src/shipmill that writes or sends GraphQL (issue 4014), each with
how the schema test gets the documents it sends. tests/graphql_scan.py finds the places; a place
found here by no entry, or an entry the scan no longer finds, fails the test by name.

An entry is one of:

- Builds: the documents the place sends, built as sent. A constant is read as it is, by its
  attribute, so the test map selects the schema test when only the constant changes; a builder is
  called with representative arguments; a function or method that assembles its query inside is
  run against a Recorder, which stands in for the transport it is handed (a `run`, a `read`, a
  `graphql`, a gh argv runner) and stops it at its first GraphQL call with the document that call
  carries: the query as the code sends it, never a fragment of it
- Sends: the place sends the documents of other places, named by their keys, which have Builds
- Passes: the place carries, or only inspects, a query its caller hands it (a transport), so the
  caller's entry is where that query is checked

A place that writes a query needs Builds"""

import datetime as dt
import importlib
import json
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from shipmill.commands import script_pr__gate
from shipmill.domain.grammar import RepoName
from shipmill.domain.items import label_registry
from shipmill.domain.reference import ItemRef
from shipmill.forge import (
    agent_as_person,
    area_reads,
    budget,
    chain_reads,
    change_check,
    claim_refs,
    credit_reads,
    finding_reads,
    fleet_reads,
    gate_gh,
    gate_threads,
    goal_plan,
    goal_reads,
    held_merges,
    intake_queries,
    intake_reads,
    item_facts,
    item_hub,
    item_list,
    item_texts,
    measure_reads,
    merge_reads,
    move_hub,
    operate_gh,
    plan_filing,
    pool_hub,
    pool_reads,
    product_counts,
    pull_gh,
    reads,
    relation,
    release_reads,
    repo_reads,
    retro_reads,
    revert_hub,
    run_reads,
    shipped_reads,
    triage_answers,
    triage_facts,
    triage_queries,
    triage_reads,
    upstream_reads,
    watch_reads,
    worktree_pulls,
    writer,
)

FORGE = "shipmill.forge."
NOW = dt.datetime(2027, 1, 1, tzinfo=dt.UTC)
SHA = "a" * 40
REFS = [("o", "r", 1), ("o", "s", 2)]
BOTH = (True, False)
LABELS: tuple[tuple[str, ...], ...] = ((), ("a",))


class Sent(BaseException):
    """A Recorder's stop at the first GraphQL call, with the document it carries. A BaseException, so
    no `except Exception` on the way swallows it"""

    def __init__(self, document: str) -> None:
        super().__init__(document[:80])
        self.document = document


def _words(given: object) -> Iterator[object]:
    if isinstance(given, (list, tuple)):
        for each in given:
            yield from _words(each)
    else:
        yield given


def query_of(args: Sequence[object], kwargs: Mapping[str, object] | None = None) -> str | None:
    """The GraphQL document one call carries: a gh argv's `query=` field, the `query` of a JSON body
    it sends on stdin (`--input -`), else the first text argument holding a `{`, as a `graphql(query,
    variables)` runner takes it; None for a call that carries none"""
    words = [*_words(list(args)), *(kwargs or {}).values()]
    texts = [w for w in words if isinstance(w, str)]
    for text in texts:
        if text.startswith("query="):
            return text.removeprefix("query=")
    for text in texts:
        if text.lstrip().startswith("{") and '"query"' in text:
            body = json.loads(text)
            if isinstance(body, dict) and isinstance(body.get("query"), str):
                return str(body["query"])
    return next((text for text in texts if "{" in text), None)


class Recorder:
    """Any transport a read is handed: called, or any of its methods called, with a GraphQL query, it
    raises Sent with the query; a call without one is answered by `other` (a `gh pr list` before the
    query, say), or fails the recipe"""

    def __init__(self, other: Callable[[Sequence[object]], object] | None = None) -> None:
        self._other = other

    def __call__(self, *args: object, **kwargs: object) -> object:
        document = query_of(args, kwargs)
        if document is not None:
            raise Sent(document)
        if self._other is None:
            raise AssertionError(f"the recorder was called without a GraphQL query: {args!r:.200}")
        return self._other(args)

    def __getattr__(self, name: str) -> Recorder:
        return self


def sent(call: Callable[[Any], object], other: Callable[[Sequence[object]], object] | None = None) -> str:
    """The document `call` sends first, when handed a Recorder as its transport"""
    try:
        call(Recorder(other))
    except Sent as stop:
        return stop.document
    raise AssertionError("the call sent no GraphQL query")


def argv(words: Sequence[str]) -> str:
    """The document a gh argv carries"""
    found = query_of(words)
    if found is None:
        raise AssertionError(f"no query in {words!r:.200}")
    return found


def metered(document: str) -> str:
    """A pool read's query as Meter sends it, with GitHub's rateLimit asked for its cost"""
    return sent(lambda rec: pool_reads.Meter(rec)(document, {}))


def constant(key: str) -> object:
    module, _, name = key.partition(":")
    return getattr(importlib.import_module(module), name)


@dataclass(frozen=True)
class Builds:
    make: Callable[[], Iterable[str]]


@dataclass(frozen=True)
class Sends:
    keys: tuple[str, ...]


@dataclass(frozen=True)
class Passes:
    why: str


type Entry = Builds | Sends | Passes


def same(*texts: str) -> Builds:
    """The module-level constants of one place, read as they are"""
    return Builds(lambda: list(texts))


def sends(*keys: str) -> Sends:
    return Sends(tuple(FORGE + key for key in keys))


def _forge(entries: Mapping[str, Entry]) -> dict[str, Entry]:
    return {FORGE + key: entry for key, entry in entries.items()}


def _constants(found: Mapping[str, str]) -> dict[str, Entry]:
    """Each module-level query constant by its key, read as it is. The registry reads each by its
    attribute (`budget.RATE_QUERY`), so the test map selects the schema test when one changes; the
    key must name the constant it reads"""
    wrong = sorted(key for key, text in found.items() if constant(FORGE + key) is not text)
    if wrong:
        raise ValueError(f"keys of tests/graphql_sources.py naming another constant than they read: {wrong}")
    return {FORGE + key: same(text) for key, text in found.items()}


TRANSPORT = "the transport every read of the module sends its caller's query through"


def _expedite_issue() -> dict[str, Any]:
    names = (label_registry.OPPORTUNITY, label_registry.PLANNED, label_registry.EXPEDITE)
    return {"number": 1, "labels": {"nodes": [{"name": n} for n in names]}}


def _pull_list(args: Sequence[object]) -> str:
    return '[{"number": 1}]'


def _incident_list(args: Sequence[object]) -> str:
    """gh issue list's answer of one open incident, for fetch_incidents to read its node of"""
    issue = {
        "number": 1,
        "title": "t",
        "body": "",
        "createdAt": "2026-01-01T00:00:00Z",
        "closedAt": None,
        "stateReason": None,
        "author": {"login": "a"},
        "labels": [{"name": "incident"}],
        "closedByPullRequestsReferences": [],
    }
    return json.dumps([issue])


def _watch_graphql() -> list[str]:
    """watch_reads.graphql as each of its callers sends it"""
    return [
        sent(lambda rec: watch_reads.comments_chunk(rec, "o/r", [1, 2], None)),
        sent(lambda rec: watch_reads.listed_prs(rec, "o/r", None, False), _pull_list),
        sent(lambda rec: watch_reads.upgrade_untrusted(rec, "o/r", [1, 2], None)),
        sent(lambda rec: watch_reads.fetch_incidents(rec, "o/r", "incident"), _incident_list),
    ]


def _area_reads() -> list[str]:
    """area_reads' head, as each read of GhReads completes it"""
    return [
        sent(lambda rec: area_reads.GhReads(area_reads.Gh(rec)).repository()),
        sent(lambda rec: area_reads.GhReads(area_reads.Gh(rec)).pulls([1, 2])),
        sent(lambda rec: area_reads.GhReads(area_reads.Gh(rec))._comments(1, "cursor")),
        sent(lambda rec: area_reads.GhReads(area_reads.Gh(rec)).incidents("incident")),
    ]


def _pool_reads_full() -> list[str]:
    return [
        metered(pool_reads.full_query(connection, fields, after, pool_reads.PAGE))
        for connection, fields in (("issues", pool_reads.ISSUE_FIELDS), ("pullRequests", pool_reads.PULL_FIELDS))
        for after in (None, "cursor")
    ]


def _claims() -> list[str]:
    def refs(rec: Any) -> claim_refs.ClaimRefs:
        return claim_refs.ClaimRefs("o/r", rec, lambda: rec, rec)

    return [
        sent(lambda rec: refs(rec).commit_messages([SHA])),
        sent(lambda rec: refs(rec).closed([1, 2])),
        sent(lambda rec: refs(rec)._repository_id()),
    ]


REGISTRY: dict[str, Entry] = {
    "shipmill.commands.state_triage:Run.triage": sends("triage_queries:DECLINED_QUERY", "repo_reads:DECIDED_PRS_PAGE"),
    **_constants(
        {
            "agent_as_person:QUERY": agent_as_person.QUERY,
            "budget:RATE_QUERY": budget.RATE_QUERY,
            "chain_reads:OPEN_ISSUES": chain_reads.OPEN_ISSUES,
            "chain_reads:OPEN_MILESTONES": chain_reads.OPEN_MILESTONES,
            "chain_reads:MILESTONE_ISSUES": chain_reads.MILESTONE_ISSUES,
            "claim_refs:MOVE": claim_refs.MOVE,
            "credit_reads:CLOSES_QUERY": credit_reads.CLOSES_QUERY,
            "credit_reads:ISSUE_QUERY": credit_reads.ISSUE_QUERY,
            "fleet_reads:PULLS_QUERY": fleet_reads.PULLS_QUERY,
            "goal_plan:PLAN_QUERY": goal_plan.PLAN_QUERY,
            "goal_plan:FILED_QUERY": goal_plan.FILED_QUERY,
            "intake_queries:OPEN_ISSUES": intake_queries.OPEN_ISSUES,
            "intake_queries:OPPORTUNITIES": intake_queries.OPPORTUNITIES,
            "intake_queries:DISCUSSIONS": intake_queries.DISCUSSIONS,
            "intake_queries:OLDER_COMMENTS": intake_queries.OLDER_COMMENTS,
            "intake_queries:TAGS": intake_queries.TAGS,
            "intake_queries:HELD_ITEM": intake_queries.HELD_ITEM,
            "intake_queries:PLAN_ISSUES": intake_queries.PLAN_ISSUES,
            "intake_queries:OLDER_PLAN_COMMENTS": intake_queries.OLDER_PLAN_COMMENTS,
            "intake_queries:PULLS": intake_queries.PULLS,
            "intake_queries:GOAL_REVIEWS": intake_queries.GOAL_REVIEWS,
            "intake_queries:ACCEPTED_OPPORTUNITIES": intake_queries.ACCEPTED_OPPORTUNITIES,
            "intake_queries:OLDER_LABEL_EVENTS": intake_queries.OLDER_LABEL_EVENTS,
            "intake_queries:HOME_CONFIG": intake_queries.HOME_CONFIG,
            "intake_queries:ONE_PLAN": intake_queries.ONE_PLAN,
            "item_texts:QUERY": item_texts.QUERY,
            "measure_reads:RELEASES": measure_reads.RELEASES,
            "measure_reads:COMPARE": measure_reads.COMPARE,
            "measure_reads:LINE": measure_reads.LINE,
            "measure_reads:PULLS": measure_reads.PULLS,
            "measure_reads:ISSUE_COMMENTS": measure_reads.ISSUE_COMMENTS,
            "measure_reads:PULL_COMMITS": measure_reads.PULL_COMMITS,
            "measure_reads:PULL_VERDICTS": measure_reads.PULL_VERDICTS,
            "measure_reads:PULL_FILES": measure_reads.PULL_FILES,
            "measure_reads:DEPLOYMENTS": measure_reads.DEPLOYMENTS,
            "measure_reads:LABELLED": measure_reads.LABELLED,
            "measure_reads:LABELLED_COMMENTS": measure_reads.LABELLED_COMMENTS,
            "measure_reads:DECIDED": measure_reads.DECIDED,
            "measure_reads:THREAD_COMMENTS": measure_reads.THREAD_COMMENTS,
            "measure_reads:LABELERS": measure_reads.LABELERS,
            "measure_reads:PERMISSION": measure_reads.PERMISSION,
            "merge_reads:TAGS_QUERY": merge_reads.TAGS_QUERY,
            "move_hub:EDITED": move_hub.EDITED,
            "operate_gh:MARKS": operate_gh.MARKS,
            "pool_hub:LINKS": pool_hub.LINKS,
            "pull_gh:PARENT_QUERY": pull_gh.PARENT_QUERY,
            "reads:DIRECTION_TREE": reads.DIRECTION_TREE,
            "reads:DIRECTION_TEXT": reads.DIRECTION_TEXT,
            "relation:ITEM": relation.ITEM,
            "relation:BLOCKERS": relation.BLOCKERS,
            "relation:PARENT": relation.PARENT,
            "release_reads:_SHIPPED_QUERY": release_reads._SHIPPED_QUERY,
            "release_reads:_EXPEDITE_QUERY": release_reads._EXPEDITE_QUERY,
            "repo_reads:DECIDED_PRS_PAGE": repo_reads.DECIDED_PRS_PAGE,
            "repo_reads:PR_FILES_PAGE": repo_reads.PR_FILES_PAGE,
            "repo_reads:PR_COMMENTS_PAGE": repo_reads.PR_COMMENTS_PAGE,
            "repo_reads:DIRECTION_HISTORY": repo_reads.DIRECTION_HISTORY,
            "revert_hub:CLOSING": revert_hub.CLOSING,
            "run_reads:REPO": run_reads.REPO,
            "triage_queries:COMMENTS_PAGE": triage_queries.COMMENTS_PAGE,
            "triage_queries:TIMELINE_PAGE": triage_queries.TIMELINE_PAGE,
            "triage_queries:REFS_PAGE": triage_queries.REFS_PAGE,
            "triage_queries:VETOABLE_PAGE": triage_queries.VETOABLE_PAGE,
            "triage_queries:DECLINED_QUERY": triage_queries.DECLINED_QUERY,
            "triage_queries:SPEC_TEXT": triage_queries.SPEC_TEXT,
            "triage_queries:INPUTS_QUERY": triage_queries.INPUTS_QUERY,
            "triage_queries:CHANGED_QUERY": triage_queries.CHANGED_QUERY,
            "upstream_reads:REPORTS": upstream_reads.REPORTS,
            "upstream_reads:REPORT": upstream_reads.REPORT,
            "upstream_reads:COMMENTS": upstream_reads.COMMENTS,
        }
    ),
    **_forge(
        {
            "agent_as_person:command": Builds(lambda: [argv(agent_as_person.command("o/r", NOW))]),
            "area_reads:_REPOSITORY": Builds(_area_reads),
            "area_reads:Gh._query": Passes(TRANSPORT),
            "area_reads:GhReads.repository": sends("area_reads:_REPOSITORY"),
            "area_reads:GhReads._comments": sends("area_reads:_REPOSITORY"),
            "area_reads:GhReads.incidents": sends("area_reads:_REPOSITORY"),
            "budget:graphql_probe.probe": sends("budget:RATE_QUERY"),
            "chain_reads:items_query": Builds(
                lambda: [chain_reads.items_query(n, native) for n in (1, 3) for native in (True, False)]
            ),
            "chain_reads:ChainReader.answer": sends("chain_reads:items_query"),
            "chain_reads:ChainReader.item": Passes("hands its runner to item_facts.complete_thread"),
            "chain_reads:whole": Passes("pages the open issues and milestones queries its callers hand it"),
            "change_check:change_query": Builds(
                lambda: [
                    change_check.change_query(tuple(change_check.CONNECTIONS)),
                    change_check.change_query(("pulls",), {"pulls": "cursor"}, first=False),
                    change_check.change_query(("updated", "incidents"), {"updated": "c", "incidents": "d"}, False),
                ]
            ),
            "change_check:check": sends("change_check:change_query"),
            "change_check:issue_query": Builds(lambda: [change_check.issue_query([1, 2])]),
            "change_check:issue_updates": sends("change_check:issue_query"),
            "change_check:waits_query": Builds(lambda: [change_check.waits_query([1, 2])]),
            "change_check:waits_on": sends("change_check:waits_query"),
            "change_check:waited_query": Builds(
                lambda: [change_check.waited_query([ItemRef("o/r", 1), ItemRef("o/s", 2)])]
            ),
            "change_check:waited_items": sends("change_check:waited_query"),
            "change_check:through_gh.graphql": Passes(TRANSPORT),
            "claim_refs:ClaimRefs._move": sends("claim_refs:MOVE"),
            "claim_refs:ClaimRefs._repository": Builds(_claims),
            "credit_reads:GitHubCredit._graphql": Passes(TRANSPORT),
            "finding_reads:_ONE_PULL": Builds(
                lambda: [
                    finding_reads.MORE_REVIEWS,
                    finding_reads.MORE_TALK,
                    finding_reads.MORE_THREADS,
                    finding_reads.MORE_THREAD_COMMENTS,
                ]
            ),
            "finding_reads:batch_query": Builds(lambda: [finding_reads.batch_query(n) for n in (1, 3)]),
            "fleet_reads:items_query": Builds(lambda: [fleet_reads.items_query([1, 2])]),
            "fleet_reads:graphql_command": Builds(
                lambda: [argv(fleet_reads.graphql_command(RepoName("o/r"), fleet_reads.items_query([1])))]
            ),
            # it runs gh through the module's own gh_run, handed in by nobody: it sends states_query whole
            "gate_forks:GateForks.waits": Builds(lambda: [triage_queries.states_query(REFS)]),
            # the field lists its callers send (pr-gate's, threads_of's), which the scan finds no place of
            "gate_gh:issues_read": Builds(
                lambda: [
                    argv(gate_gh.issues_read([1, 2])),
                    argv(gate_gh.issues_read([1], "state labels(first: 10) { nodes { name } }", "", "state")),
                    argv(gate_gh.issues_read([1], "state", gate_threads.pull_field(3), "number")),
                    argv(gate_gh.issues_read([1, 2], script_pr__gate.CLOSED_ISSUE, "", "state")),
                    argv(gate_gh.issues_read([1], script_pr__gate.SPEC_STATE)),
                    argv(gate_gh.issues_read([1], gate_threads.ISSUE_BODY)),
                    argv(gate_gh.issues_read([1, 2], gate_threads.ISSUE_THREAD)),
                ]
            ),
            "gate_threads:thread_read": Builds(lambda: [argv(gate_threads.thread_read(1))]),
            "gh_call:gh_read": Passes("reads whether a gh api graphql call is a query or a mutation, sends none"),
            "goal_reads:release_tagged": Builds(
                lambda: [sent(lambda rec: goal_reads.release_tagged("o/r", ["1.2.0", "v2.0.0"], rec))]
            ),
            "graphql_pages:gh_graphql": Passes(TRANSPORT),
            "held_merges:last_held_merge": sends("held_merges:_query"),
            "held_merges:_query": Builds(
                lambda: [
                    sent(lambda rec: held_merges.last_held_merge(rec, ["a", "b"])),
                    held_merges._query({"l0": ("a", "cursor"), "l1": ("b", None)}),
                ]
            ),
            "intake_queries:more_work": Builds(lambda: [intake_queries.more_work(1)]),
            "intake_queries:ISSUE_SUBS": Builds(
                lambda: [
                    intake_queries.ISSUE_SUBS.replace("FIELDS", fields)
                    for fields in (
                        intake_queries.sub_fields(intake_queries.LINKED, False),
                        intake_queries.sub_fields("", True),
                        intake_queries.PART_FIELDS,
                    )
                ]
            ),
            "intake_queries:projects_query": Builds(lambda: [intake_queries.OPEN_HEADS, intake_queries.CLOSED_HEADS]),
            "intake_reads:thumbs_query": Builds(lambda: [intake_reads.thumbs_query([1, 2])]),
            "item_facts:older_page": Builds(lambda: [item_facts.older_page(1, "cursor")]),
            "item_facts:complete_thread": sends("item_facts:older_page"),
            "item_facts:later_page": Builds(
                lambda: [item_facts.later_page(1, field, "cursor") for field in item_facts.RELATION_WORDS]
            ),
            "item_facts:complete_relations": sends("item_facts:later_page"),
            "item_hub:VIEWER": Builds(lambda: [argv(item_hub.VIEWER)]),
            "item_list:checkout_graphql.graphql": Passes(TRANSPORT),
            "item_list:query": Builds(
                lambda: [item_list.query({"issues": None, "pulls": None}), item_list.query({"pulls": "cursor"})]
            ),
            "item_list:branch_head": Builds(lambda: [sent(lambda rec: item_list.branch_head("o/r", "main", rec))]),
            "item_list:resources": Builds(
                lambda: [item_list.resources([("o/r", 1), ("o/s", 2)], item_list.ITEM_STATE)]
            ),
            "item_list:resolved": sends("item_list:resources"),
            "item_list:with_blockers.later": sends("item_facts:later_page"),
            "item_list:read": sends("item_list:query"),
            "item_texts:TextHub._page": sends("item_texts:QUERY"),
            "merge_reads:Tags._listed": sends("merge_reads:TAGS_QUERY"),
            "move_hub:MoveHub.edited": sends("move_hub:EDITED"),
            "operate_gh:OperateGh.rollback_marks": sends("operate_gh:MARKS"),
            "plan_filing:existing_milestones": Builds(
                lambda: [sent(lambda rec: plan_filing.existing_milestones(rec, "o", "r", [1, 2]))]
            ),
            "plan_filing:existing_parents": Builds(
                lambda: [sent(lambda rec: plan_filing.existing_parents(rec, "o", "r", [1, 2]))]
            ),
            "plan_filing:closed_states": Builds(
                lambda: [sent(lambda rec: plan_filing.closed_states(rec, "o", "r", [1, 2]))]
            ),
            "pool_hub:PoolWriter.linked_by": sends("pool_hub:LINKS"),
            "pool_reads:FULL": Builds(_pool_reads_full),
            "pool_reads:_Stream.fetch": sends("pool_reads:FULL"),
            "pool_reads:RECORD_QUERY": Builds(lambda: [metered(pool_reads.RECORD_QUERY)]),
            "pool_reads:older_comments_query": Builds(lambda: [metered(pool_reads.older_comments_query(1))]),
            "pool_reads:_comments": sends("pool_reads:older_comments_query"),
            "pool_reads:read_record": sends("pool_reads:RECORD_QUERY"),
            "pool_reads:Meter.__call__": Passes("asks rateLimit { cost } of the pool read its caller hands it"),
            "pool_reads:blocking_reads.run": Builds(
                lambda: [metered(sent(lambda rec: pool_reads.blocking_reads(rec, "o/r", [1, 2])))]
            ),
            "product_counts:count_query": Builds(lambda: [product_counts.count_query(["o/r", "o/s"])]),
            "product_counts:outcomes_in_flight": sends("product_counts:count_query"),
            "product_counts:heads_query": Builds(lambda: [product_counts.heads_query(["o/r", "o/s"])]),
            "product_counts:head_page": Passes("sends the intake_queries.more_work query project_reads hands it"),
            "product_counts:projects_active": sends("product_counts:heads_query"),
            "product_counts:open_plans_page": Builds(lambda: [intake_queries.OPEN_PLAN_ISSUES]),
            "product_gh:ProductGh.graphql": Passes(TRANSPORT),
            "product_gh:ProductGh.home_config": sends("intake_queries:HOME_CONFIG"),
            "pull_gh:PullGh.run_graphql": Passes(TRANSPORT),
            "reads:REPOSITORY": Builds(
                lambda: [
                    sent(lambda rec: reads.GitHubReads(rec).item(ItemRef("o/r", 1))),
                    sent(lambda rec: reads.GitHubReads(rec)._batch([ItemRef("o/r", 1), ItemRef("o/r", 2)])),
                ]
            ),
            "relation:_mutation": Builds(lambda: [*relation.ADD.values(), *relation.REMOVE.values()]),
            "release_reads:ReleaseReads.issue_closes": Builds(
                lambda: [sent(lambda rec: release_reads.ReleaseReads(rec).issue_closes([1, 2]))]
            ),
            "release_reads:ReleaseReads.shipped_pulls": Builds(
                lambda: [sent(lambda rec: release_reads.ReleaseReads(rec).shipped_pulls(NOW))]
            ),
            "release_reads:ReleaseReads.expedite_outcomes": Builds(
                lambda: [sent(lambda rec: release_reads.ReleaseReads(rec).expedite_outcomes(NOW))]
            ),
            "repo_gh:RepoGh.graphql": Passes(TRANSPORT),
            # TAGS_FIRST is TAGS_PAGE less its cursor, made by replace(), so the scan finds no place of its own
            "repo_reads:TAGS_PAGE": same(repo_reads.TAGS_PAGE, repo_reads.TAGS_FIRST),
            "retro_reads:_listing": Builds(
                lambda: [
                    retro_reads.ISSUES,
                    retro_reads.MERGED,
                    retro_reads.ISSUE_THREADS,
                    retro_reads.PULL_THREADS,
                    retro_reads.REVIEW_PULLS,
                ]
            ),
            "retro_reads:_earlier": Builds(
                lambda: [retro_reads.ISSUE_COMMENTS, retro_reads.PULL_COMMENTS, retro_reads.PULL_REVIEWS]
            ),
            "revert_hub:RevertHub.completed_issues": sends("revert_hub:CLOSING"),
            "shipped_reads:repository": Builds(
                lambda: [
                    sent(lambda rec: shipped_reads.pulls_of(RepoName("o/r"), [SHA, "b" * 40], rec)),
                    sent(lambda rec: shipped_reads.issues_of(RepoName("o/r"), [1, 2], rec)),
                ]
            ),
            "triage_ahead:ahead_key": Passes("keys a started gh api graphql call by its words, sends none"),
            "triage_ahead:Ahead.next_page": Passes("starts the page query fetch_pages hands it"),
            "triage_ahead:Ahead.newest_comments": sends("triage_queries:COMMENTS_PAGE"),
            "triage_ahead:Ahead.follow_ups": sends(
                "triage_queries:TIMELINE_PAGE",
                "triage_queries:native_page",
                "triage_queries:REFS_PAGE",
                "triage_queries:VETOABLE_PAGE",
            ),
            "triage_ahead:RevisitsAhead.start": sends("repo_reads:DIRECTION_HISTORY", "repo_reads:TAGS_PAGE"),
            "triage_answers:graphql_cmd": Builds(
                lambda: [argv(triage_answers.graphql_cmd(triage_queries.SPEC_TEXT, {"owner": "o", "number": 1}))]
            ),
            "triage_facts:StateReads.read": Builds(
                lambda: [
                    sent(
                        lambda rec: triage_facts.StateReads(frozenset({REFS[0]}), rec).read(
                            [ItemRef("o/r", 1), ItemRef("o/s", 2)], max_age=dt.timedelta(0)
                        )
                    )
                ]
            ),
            "triage_queries:first_query": Builds(
                lambda: [triage_queries.first_query(native, labels) for native in BOTH for labels in LABELS]
            ),
            "triage_queries:open_page": Builds(
                lambda: [triage_queries.open_page(native, labels) for native in BOTH for labels in LABELS]
            ),
            "triage_queries:native_page": Builds(lambda: list(triage_queries.NATIVE_PAGES.values())),
            "triage_queries:numbered_query": Builds(
                lambda: [triage_queries.numbered_query(native, [1, 2], first) for native in BOTH for first in BOTH]
            ),
            "triage_queries:numbers_query": Builds(
                lambda: [triage_queries.numbers_query(), triage_queries.numbers_query(("a", 'b"c'), "ASC")]
            ),
            "triage_queries:blocking_query": Builds(lambda: [triage_queries.blocking_query([1, 2])]),
            "triage_reads:product_states": Builds(
                lambda: [
                    sent(lambda rec: triage_reads.product_states(list(REFS), "o/r", ["shipmill", "gh"], rec, print))
                ]
            ),
            "triage_reads:expedite_outcomes": Builds(
                lambda: [sent(lambda rec: triage_reads.expedite_outcomes("o/r", [_expedite_issue()], None, rec))]
            ),
            "triage_reads:OpenListing.start_chunks": sends("triage_queries:numbered_query"),
            "upstream_reads:children_query": Builds(lambda: [upstream_reads.children_query(n) for n in (1, 3)]),
            "upstream_reads:runner.run": Passes(TRANSPORT),
            "watch_reads:read_opportunities": Builds(
                lambda: [sent(lambda rec: watch_reads.read_opportunities(rec, "o/r", [1, 2], None, rec))]
            ),
            "watch_reads:closing_issues": Builds(
                lambda: [sent(lambda rec: watch_reads.closing_issues(rec, "o/r", [1, 2]))]
            ),
            "watch_reads:queued_since": Builds(
                lambda: [sent(lambda rec: watch_reads.queued_since(rec, "o/r", [1, 2], "queued"))]
            ),
            "watch_reads:postmortem_texts": Builds(
                lambda: [sent(lambda rec: watch_reads.postmortem_texts(rec, "o/r", "main"))]
            ),
            "watch_reads:subject_reads": Builds(
                lambda: [sent(lambda rec: watch_reads.subject_reads(rec, "o/r", [1, 2]))]
            ),
            "watch_reads:graphql": Builds(_watch_graphql),
            "watch_reads:comments_chunk": sends("watch_reads:graphql"),
            "watch_reads:listed_prs": sends("watch_reads:graphql"),
            "watch_reads:held_on_states": Builds(
                lambda: [sent(lambda rec: watch_reads.held_on_states(rec, set(REFS)))]
            ),
            "watch_reads:upgrade_untrusted": sends("watch_reads:graphql"),
            "watch_reads:fetch_incidents": sends("watch_reads:graphql"),
            "worktree_pulls:WorktreePulls.ended": Builds(
                lambda: [
                    sent(lambda rec: worktree_pulls.WorktreePulls(Path("."), rec).ended(["a", "b"], [1])),
                    sent(lambda rec: worktree_pulls.WorktreePulls(Path("."), rec).ended([], [1, 2])),
                ]
            ),
            "writer:_graphql": Builds(lambda: [argv(writer._graphql(relation.ITEM, {"owner": "o", "number": 1}))]),
        }
    ),
}


def unregistered(found: Iterable[str], registry: Mapping[str, Entry] = REGISTRY) -> list[str]:
    """The places found that no entry of the registry names, which the test fails by name"""
    return sorted(set(found) - set(registry))


def documents(key: str, registry: Mapping[str, Entry] = REGISTRY) -> list[str]:
    """The documents a Builds entry sends"""
    entry = registry[key]
    if not isinstance(entry, Builds):
        raise AssertionError(f"{key} is no Builds entry")
    return list(entry.make())
