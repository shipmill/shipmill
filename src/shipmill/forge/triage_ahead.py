"""The triage read's calls started early on worker threads (#1469): the follow-up pages of the issues
in hand, and the compares and older tags its postponed issues will need (#2287).

Lifted from `state/triage.py` (spec 169, slice 7).
"""

import datetime as dt
import json
import subprocess
import threading
from collections.abc import Callable
from concurrent.futures import Executor, Future
from dataclasses import dataclass
from typing import Any

from shipmill.domain.items.closed_rules import closed_comments_due
from shipmill.domain.items.item_rules import DIRECTION_PATHS
from shipmill.domain.items.item_text import by_trusted, dig, loose_labels
from shipmill.domain.items.repo_reads import TagDiff, no_checkout
from shipmill.domain.items.triage_context import stable_in_hand, tag_moment
from shipmill.domain.items.triage_text import moment_or_none
from shipmill.domain.marks import verdicts
from shipmill.forge.graphql_pages import Sizes, Variables
from shipmill.forge.item_facts import COMMENTS_CAP
from shipmill.forge.repo_reads import (
    COMPARE_FILES_CAP,
    COMPARE_PAGE,
    DIRECTION_HISTORY,
    PAGE_SIZES,
    TAGS_PAGE,
    Execute,
    compare_url,
)
from shipmill.forge.triage_answers import gh_graphql, graphql_cmd
from shipmill.forge.triage_queries import COMMENTS_PAGE, NATIVE_PAGES, REFS_PAGE, TIMELINE_PAGE, VETOABLE_PAGE

AHEAD_WORKERS = 8  # gh calls in flight at once: well under GitHub's limit on concurrent requests


def ahead_key(cmd: list[str]) -> tuple[object, ...]:
    """A command's key among the started ones: a GraphQL call's variables in any order"""
    if cmd[:3] != ["gh", "api", "graphql"]:
        return tuple(cmd)
    rest = cmd[5:]  # graphql_cmd's flag and name=value pairs
    return (*cmd[:5], *sorted(zip(rest[0::2], rest[1::2], strict=True)))


class Ahead:
    """Calls started early on worker threads (#1469), whose answers the run takes in its own
    order, as an Execute: a command started ahead returns its started call's result, any other
    runs then. A worker only runs the command, so every error, stderr line, and exit code comes
    from the run's own reading of the answer, in the order it reads them; a call started ahead
    that the run never asks for changes nothing it prints"""

    def __init__(self, execute: Execute, pool: Executor) -> None:
        self.execute = execute
        self.pool = pool
        self.lock = threading.Lock()
        self.started: dict[tuple[object, ...], Future[subprocess.CompletedProcess[str]]] = {}

    def start(self, cmd: list[str], then: Callable[[subprocess.CompletedProcess[str]], None] | None = None) -> None:
        """Start ``cmd`` unless it is started; ``then`` reads its result on the worker, to start more"""

        def work() -> subprocess.CompletedProcess[str]:
            proc = self.execute(cmd)
            if then is not None:
                then(proc)
            return proc

        key = ahead_key(cmd)
        with self.lock:
            if key not in self.started:
                self.started[key] = self.pool.submit(work)

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        with self.lock:
            future = self.started.pop(ahead_key(cmd), None)
        return self.execute(cmd) if future is None else future.result()

    def graphql(self, query: str, variables: Variables) -> dict[str, Any]:
        """A Runner: gh_graphql through the calls started ahead"""
        return gh_graphql(query, variables, self)

    def start_graphql(self, query: str, variables: Variables) -> None:
        self.start(graphql_cmd(query, variables))

    def next_page(self, query: str, base: Variables, sizes: Sizes, issue: Any, field: str) -> None:
        """complete_refs' first call for an issue's connection, when its page says there is more"""
        info = dig(issue, field, "pageInfo")
        cursor = dig(info, "endCursor")
        if dig(info, "hasNextPage") is True and isinstance(cursor, str) and cursor:
            self.start_graphql(query, {**base, "number": issue["number"], "cursor": cursor, "size": sizes[query]})

    def newest_comments(self, base: Variables, sizes: Sizes, issue: Any) -> None:
        """issue_page's first call for an issue's comments, the newest"""
        self.start_graphql(COMMENTS_PAGE, {**base, "number": issue["number"], "size": sizes[COMMENTS_PAGE]})

    def follow_ups(self, base: Variables, sizes: Sizes, opened: Any, closed: Any, vetoable: Any, since: str) -> None:
        """Start the first follow-up call fetch_pages makes for each connection a page reports
        as capped, by the rules it reads them by: an open issue's comments, cross-references,
        and native relations, a closed issue's cross-references and comments since its close,
        and the closed decided issues' next page and comments"""
        for issue in numbered(opened):
            if len(dig(issue, "comments", "nodes") or ()) >= COMMENTS_CAP:
                self.newest_comments(base, sizes, issue)
            self.next_page(TIMELINE_PAGE, base, sizes, issue, "timelineItems")
            for field, query in NATIVE_PAGES.items():
                self.next_page(query, base, sizes, issue, field)
        for issue in numbered(closed):
            self.next_page(REFS_PAGE, base, sizes, issue, "refs")
            if closed_comments_due(issue):
                self.newest_comments(base, sizes, issue)
        for issue in numbered(dig(vetoable, "nodes")):
            if len(dig(issue, "comments", "nodes") or ()) >= COMMENTS_CAP:
                self.newest_comments(base, sizes, issue)
        cursor = dig(vetoable, "pageInfo", "endCursor")
        if dig(vetoable, "pageInfo", "hasNextPage") is True and isinstance(cursor, str) and cursor:
            self.start_graphql(VETOABLE_PAGE, {**base, "cursor": cursor, "since": since, "size": sizes[VETOABLE_PAGE]})


def numbered(nodes: Any) -> list[dict[str, Any]]:
    """The nodes of a page that are issues with a number, for the calls started ahead"""
    if not isinstance(nodes, list):
        return []
    return [n for n in nodes if isinstance(n, dict) and type(n.get("number")) is int]


def names_direction(issue: Any, postponed: str, bot_login: str | None) -> bool:
    """Whether the rules read the direction's history for a postponed issue: its newest trusted
    triage comment's ``Revisit on:`` line names a direction path. Read without failing: False on
    an answer of another shape"""
    labels = dig(issue, "labels", "nodes")
    if not isinstance(labels, list) or postponed not in loose_labels(labels):
        return False
    comments = dig(issue, "comments", "nodes")
    trusted = [
        c
        for c in (comments if isinstance(comments, list) else [])
        if isinstance(dig(c, "body"), str)
        and verdicts.is_verdict(c["body"])
        and isinstance(c.get("author"), (dict, type(None)))
        and by_trusted(c, bot_login)
    ]
    newest = verdicts.read(trusted[-1]["body"], verdicts.REPO) if trusted else None
    return newest is not None and any(p in DIRECTION_PATHS for p in newest.revisit)


@dataclass(frozen=True)
class RevisitsAhead:
    """The calls a postponed issue's ``Revisit on:`` line will need (#1469, #2287), started from the
    tags in hand (``tags``, the first query's connection) before the rules ask for them"""

    ahead: Ahead
    repo: str
    tags: dict[str, Any]
    stable_tag: Callable[[str], bool]
    steered: bool
    local: TagDiff = no_checkout  # #3167: the rules ask the checkout first, so what it lists starts no compare

    def start(self, issues: list[dict[str, Any]], postponed: str, bot_login: str | None, history_read: bool) -> None:
        """Start the compares the rules are likely to read: each postponed issue's whose newest
        trusted triage comment has a readable ``Revisit on:`` line and is older than the newest stable
        tag, from the newest stable tag in hand before it. An issue whose base tag needs older
        tags paged starts their first page, and its compare once that page is in hand; and in a
        checkout holding the direction (steered), a newest trusted triage comment whose line names
        a direction path starts the direction's history, unless the run has read it. Read without
        failing: an issue whose answer the rules would fail on starts none, and is read as before"""
        if self.steered and not history_read and any(names_direction(i, postponed, bot_login) for i in issues):
            owner, _, name = self.repo.partition("/")
            self.ahead.start_graphql(DIRECTION_HISTORY, {"owner": owner, "name": name})
        held = dig(self.tags, "nodes")
        stable = stable_in_hand(held, self.stable_tag)
        if stable is None:
            return
        older: list[dt.datetime] = []  # the comments whose base tag is older than the tags in hand
        for issue in issues:
            labels = dig(issue, "labels", "nodes")
            if not isinstance(labels, list) or postponed not in loose_labels(labels):
                continue
            comments = dig(issue, "comments", "nodes")
            triaged = [
                c
                for c in (comments if isinstance(comments, list) else [])
                if isinstance(dig(c, "body"), str)
                and verdicts.is_verdict(c["body"])
                and isinstance(c.get("author"), (dict, type(None)))
                and by_trusted(c, bot_login)
            ]
            newest = verdicts.read(triaged[-1]["body"], verdicts.REPO) if triaged else None
            when = moment_or_none(dig(triaged[-1], "createdAt")) if triaged else None
            if newest is None or when is None or not when < stable[0]:
                continue
            # spec 111: a direction path is read by time, not by the tags
            if not [p for p in newest.revisit if not (self.steered and p in DIRECTION_PATHS)]:
                continue
            before = stable_in_hand([t for t in held if (tag_moment(t) or when) < when], self.stable_tag)
            if before is not None:
                self.compare(before[1], stable[1], 1)
            else:
                older.append(when)
        if older:
            self.older_tags(older, stable[1])

    def older_tags(self, older: list[dt.datetime], newest: str) -> None:
        """Start the first page of older tags the rules read when no stable tag in hand is before a
        comment, and once it is in hand, the compare from each comment's base tag it holds"""
        info = dig(self.tags, "pageInfo")
        cursor = dig(info, "startCursor")
        if dig(info, "hasPreviousPage") is not True or not isinstance(cursor, str) or not cursor:
            return
        held = list(self.tags["nodes"])

        def compares(proc: subprocess.CompletedProcess[str]) -> None:
            page = dig(answer_of(proc), "data", "repository", "tags", "nodes")
            if not isinstance(page, list):
                return
            for when in older:
                before = stable_in_hand([t for t in page + held if (tag_moment(t) or when) < when], self.stable_tag)
                if before is not None:
                    self.compare(before[1], newest, 1)

        owner, _, name = self.repo.partition("/")
        variables: Variables = {"owner": owner, "name": name, "cursor": cursor, "size": PAGE_SIZES[TAGS_PAGE]}
        self.ahead.start(graphql_cmd(TAGS_PAGE, variables), then=compares)

    def compare(self, base: str, newest: str, page: int) -> None:
        """Start one page of a compare, and its next page once this one is full, as GitHubRepoReads
        reads them; none when the checkout lists the files"""
        if page == 1 and self.local(self.repo, base, newest) is not None:
            return

        def more(proc: subprocess.CompletedProcess[str]) -> None:
            nodes = dig(answer_of(proc), "files")
            if isinstance(nodes, list) and len(nodes) >= COMPARE_PAGE and page * COMPARE_PAGE < COMPARE_FILES_CAP:
                self.compare(base, newest, page + 1)

        self.ahead.start(["gh", "api", compare_url(self.repo, base, newest, page)], then=more)


def answer_of(proc: subprocess.CompletedProcess[str]) -> object:
    """A started call's JSON, for the calls it leads to; None for a failed one, or no JSON"""
    if proc.returncode != 0:
        return None
    try:
        found: object = json.loads(proc.stdout)
    except ValueError:
        return None
    return found
