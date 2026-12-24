"""The triage read's names for the old readers (spec 148, S-148-5): the state rule over an issue
(classify_open, rules_of), its runners, and the readers' names lifted into `domain` and `forge`, each
imported back. The command is `shipmill state triage`, `commands/state_triage.py`, whose docstring
defines each state; `answered` reads what it printed for the old programs, which read a JSON line per
issue.
"""

import argparse
import contextlib
import datetime as dt
import importlib.util
import io
import json
import re
import subprocess
import sys
from collections.abc import Callable, Container, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from dataclasses import field as default_field
from functools import wraps
from pathlib import Path
from types import ModuleType
from typing import Any, NoReturn

from shipmill import command_marks as command_marks  # #3114: read by the item rules; readers find it here
from shipmill import gh_call as gh_call_bridge
from shipmill import (
    item_facts,
    item_rules,
    model,
    script_commands,
    thread_output,
)
from shipmill.commands.state_triage import ALWAYS
from shipmill.domain.items import closed_rules, triage_context
from shipmill.domain.items.closed_rules import CLOSED_COMMENTS_CAP as CLOSED_COMMENTS_CAP
from shipmill.domain.items.closed_rules import INCIDENT_LABEL as INCIDENT_LABEL
from shipmill.domain.items.closed_rules import checkable as checkable
from shipmill.domain.items.closed_rules import closed_comments_due as closed_comments_due
from shipmill.domain.items.closed_rules import reading_due as reading_due
from shipmill.domain.items.closed_rules import shipmills_reading as shipmills_reading
from shipmill.domain.items.item_rules import DirectionIds as RuleDirectionIds
from shipmill.domain.items.item_rules import DirectionRecord, direction_record
from shipmill.domain.items.repo_reads import RepoReads
from shipmill.domain.items.triage_context import accepted_by_maintainer as accepted_by_maintainer
from shipmill.domain.items.triage_context import builds_facts as builds_facts
from shipmill.domain.items.triage_context import cycles_facts as cycles_facts
from shipmill.domain.items.triage_context import expedite_issues as expedite_issues
from shipmill.domain.items.triage_context import grouped_in_facts as grouped_in_facts
from shipmill.domain.items.triage_context import groups_of as groups_of
from shipmill.domain.items.triage_context import product_reads as product_reads
from shipmill.domain.items.triage_context import projects_of as projects_of
from shipmill.domain.items.triage_context import self_found_candidates as self_found_candidates
from shipmill.domain.items.triage_context import upstream_facts as upstream_facts
from shipmill.domain.items.triage_context import with_accepted as with_accepted
from shipmill.domain.items.triage_patch import PATCH_KEYS as PATCH_KEYS
from shipmill.domain.items.triage_patch import PATCH_OVERLAP as PATCH_OVERLAP
from shipmill.domain.items.triage_patch import Changed as Changed
from shipmill.domain.items.triage_patch import Context as Context
from shipmill.domain.items.triage_patch import Given as Given
from shipmill.domain.items.triage_patch import Stored as Stored
from shipmill.domain.items.triage_patch import changed_of as changed_of
from shipmill.domain.items.triage_patch import check_after_due as check_after_due
from shipmill.domain.items.triage_patch import context_of as context_of
from shipmill.domain.items.triage_patch import held_self_found as held_self_found
from shipmill.domain.items.triage_patch import inputs_of as inputs_of
from shipmill.domain.items.triage_patch import kept_due as kept_due
from shipmill.domain.items.triage_patch import plan_reread as plan_reread
from shipmill.domain.items.triage_patch import stored_of as stored_of
from shipmill.domain.items.triage_patch import stored_row as stored_row
from shipmill.domain.items.triage_rows import ACTION as ACTION
from shipmill.domain.items.triage_rows import IN_FLIGHT as IN_FLIGHT
from shipmill.domain.items.triage_rows import ORDER as ORDER
from shipmill.domain.items.triage_rows import OpenRead as OpenRead
from shipmill.domain.items.triage_rows import OpenRules as OpenRules
from shipmill.domain.items.triage_rows import RepoFacts as RepoFacts
from shipmill.domain.items.triage_rows import States as States
from shipmill.domain.items.triage_rows import printed_json as printed_json
from shipmill.domain.items.triage_rows import wip_room as wip_room
from shipmill.domain.items.triage_rows import with_stacks as with_stacks
from shipmill.domain.items.triage_text import DIRECTION_LABEL as DIRECTION_LABEL
from shipmill.domain.items.triage_text import TRIAGE_VERDICTS as TRIAGE_VERDICTS
from shipmill.domain.items.triage_text import added_by_person as added_by_person
from shipmill.domain.items.triage_text import build_spec as build_spec
from shipmill.domain.items.triage_text import check_waiting as check_waiting
from shipmill.domain.items.triage_text import closed_vetoed as closed_vetoed
from shipmill.domain.items.triage_text import cycle_links as cycle_links
from shipmill.domain.items.triage_text import decided_note as decided_note
from shipmill.domain.items.triage_text import decided_text as decided_text
from shipmill.domain.items.triage_text import decision_note as decision_note
from shipmill.domain.items.triage_text import decision_notes as decision_notes
from shipmill.domain.items.triage_text import direction_issue as direction_issue
from shipmill.domain.items.triage_text import drop_refused as drop_refused
from shipmill.domain.items.triage_text import drop_refused_author as drop_refused_author
from shipmill.domain.items.triage_text import evidence_refs as evidence_refs
from shipmill.domain.items.triage_text import gated as gated
from shipmill.domain.items.triage_text import grouped_opportunity as grouped_opportunity
from shipmill.domain.items.triage_text import grouped_text as grouped_text
from shipmill.domain.items.triage_text import kept_open_until as kept_open_until
from shipmill.domain.items.triage_text import node_labels as node_labels
from shipmill.domain.items.triage_text import owned_upstream as owned_upstream
from shipmill.domain.items.triage_text import remark_notes as remark_notes
from shipmill.domain.items.triage_text import replies as replies
from shipmill.domain.items.triage_text import spec_status_of as spec_status_of
from shipmill.domain.items.triage_text import triage_verdict as triage_verdict
from shipmill.domain.items.triage_text import unowned as unowned
from shipmill.domain.items.triage_text import upgrade_id as upgrade_id
from shipmill.domain.items.triage_text import upstream_refs as upstream_refs
from shipmill.domain.items.triage_text import waits_on_decision as waits_on_decision
from shipmill.domain.items.triage_text import workflow_upgrade as workflow_upgrade
from shipmill.domain.marks import question_family as question_family
from shipmill.domain.marks import thread_marks as thread_marks
from shipmill.domain.marks.question_family import is_question as is_question
from shipmill.errors import ReleaseError
from shipmill.forge import triage_ahead, triage_answers, triage_facts, triage_reads
from shipmill.forge.graphql_pages import MIN_PAGE as MIN_PAGE
from shipmill.forge.repo_reads import DECIDED_PRS_PAGE as DECIDED_PRS_PAGE
from shipmill.forge.repo_reads import DIRECTION_HISTORY as DIRECTION_HISTORY
from shipmill.forge.repo_reads import PAGE_SIZES as PAGE_SIZES
from shipmill.forge.repo_reads import PR_COMMENTS_PAGE as PR_COMMENTS_PAGE
from shipmill.forge.repo_reads import PR_FILES_PAGE as PR_FILES_PAGE
from shipmill.forge.repo_reads import TAG_NODES as TAG_NODES
from shipmill.forge.repo_reads import TAGS_PAGE as TAGS_PAGE
from shipmill.forge.repo_reads import GitHubRepoReads
from shipmill.forge.triage_answers import gone_only as gone_only
from shipmill.forge.triage_answers import native_refused as native_refused
from shipmill.forge.triage_facts import ReadItems as ReadItems
from shipmill.forge.triage_facts import RelationNodes as RelationNodes
from shipmill.forge.triage_facts import readable_closed as readable_closed
from shipmill.forge.triage_facts import state_facts as state_facts
from shipmill.forge.triage_queries import CHANGED_QUERY as CHANGED_QUERY
from shipmill.forge.triage_queries import COMMENTS_PAGE as COMMENTS_PAGE
from shipmill.forge.triage_queries import DECLINED_QUERY as DECLINED_QUERY
from shipmill.forge.triage_queries import DECLINED_SEARCH as DECLINED_SEARCH
from shipmill.forge.triage_queries import NATIVE_PAGES as NATIVE_PAGES
from shipmill.forge.triage_queries import NATIVE_SCHEMA as NATIVE_SCHEMA
from shipmill.forge.triage_queries import OPEN_PAGE as OPEN_PAGE
from shipmill.forge.triage_queries import QUERY as QUERY
from shipmill.forge.triage_queries import REFS_PAGE as REFS_PAGE
from shipmill.forge.triage_queries import SIZES as SIZES
from shipmill.forge.triage_queries import TEXT_OPEN_PAGE as TEXT_OPEN_PAGE
from shipmill.forge.triage_queries import TEXT_QUERY as TEXT_QUERY
from shipmill.forge.triage_queries import TIMELINE_PAGE as TIMELINE_PAGE
from shipmill.forge.triage_queries import VETOABLE_FIRST as VETOABLE_FIRST
from shipmill.forge.triage_queries import VETOABLE_PAGE as VETOABLE_PAGE
from shipmill.forge.triage_queries import accepted_query as accepted_query
from shipmill.forge.triage_queries import first_query as first_query
from shipmill.forge.triage_queries import numbered_query as numbered_query
from shipmill.forge.triage_queries import numbers_query as numbers_query
from shipmill.forge.triage_queries import open_page as open_page
from shipmill.forge.triage_queries import states_query as states_query
from shipmill.forge.triage_reads import VETO_WINDOW as VETO_WINDOW
from shipmill.forge.triage_reads import gh_thread_read as gh_thread_read
from shipmill.forge.triage_reads import issue_refs as issue_refs
from shipmill.forge.triage_reads import numbered_repository as numbered_repository
from shipmill.forge.triage_reads import planned_refs as planned_refs
from shipmill.forge.triage_reads import read_states as read_states

# #3113: the item codec moved to item_facts; each name re-exported for the triage read's callers
from shipmill.item_facts import AGENT_MARKER as AGENT_MARKER
from shipmill.item_facts import ANY_APP as ANY_APP
from shipmill.item_facts import AUTHOR as AUTHOR
from shipmill.item_facts import COMMENT as COMMENT
from shipmill.item_facts import COMMENTS_CAP as COMMENTS_CAP
from shipmill.item_facts import FIELD_NODES as FIELD_NODES
from shipmill.item_facts import GHOST as GHOST
from shipmill.item_facts import HUMAN_LABEL as HUMAN_LABEL
from shipmill.item_facts import MAINTAINER as MAINTAINER
from shipmill.item_facts import NATIVE as NATIVE
from shipmill.item_facts import NATIVE_FIELDS as NATIVE_FIELDS
from shipmill.item_facts import NATIVE_NODES as NATIVE_NODES
from shipmill.item_facts import OPEN_TIMELINE as OPEN_TIMELINE
from shipmill.item_facts import PARENT as PARENT
from shipmill.item_facts import PR_DRAFT as PR_DRAFT
from shipmill.item_facts import PULL_DEPENDS as PULL_DEPENDS
from shipmill.item_facts import PULL_FACTS as PULL_FACTS
from shipmill.item_facts import ROLE_PREFIX as ROLE_PREFIX
from shipmill.item_facts import SUB_NODES as SUB_NODES
from shipmill.item_facts import THREAD_PAGE as THREAD_PAGE
from shipmill.item_facts import THREAD_WINDOW as THREAD_WINDOW
from shipmill.item_facts import TRUSTED as TRUSTED
from shipmill.item_facts import UTC as UTC
from shipmill.item_facts import WINDOW_INFO as WINDOW_INFO
from shipmill.item_facts import Parent as Parent
from shipmill.item_facts import Person as Person
from shipmill.item_facts import Ref as Ref
from shipmill.item_facts import ThreadRead as ThreadRead
from shipmill.item_facts import _by_bot as _by_bot
from shipmill.item_facts import accepted_fields as accepted_fields
from shipmill.item_facts import accepted_logins as accepted_logins
from shipmill.item_facts import app_texts as app_texts
from shipmill.item_facts import author_of as author_of
from shipmill.item_facts import body_depends as body_depends
from shipmill.item_facts import body_facts as body_facts
from shipmill.item_facts import by_agent as by_agent
from shipmill.item_facts import by_trusted as by_trusted
from shipmill.item_facts import comment_id as comment_id
from shipmill.item_facts import complete_thread as complete_thread
from shipmill.item_facts import covers_part as covers_part
from shipmill.item_facts import dig as dig
from shipmill.item_facts import edited_at as edited_at
from shipmill.item_facts import fold as fold
from shipmill.item_facts import held_items as held_items
from shipmill.item_facts import holding_waits as holding_waits
from shipmill.item_facts import issue_facts as issue_facts
from shipmill.item_facts import issue_fields as issue_fields
from shipmill.item_facts import issue_labels as issue_labels
from shipmill.item_facts import issue_waits as issue_waits
from shipmill.item_facts import item_depends as item_depends
from shipmill.item_facts import label_roles as label_roles
from shipmill.item_facts import labels_assignee_note as labels_assignee_note
from shipmill.item_facts import linked_pulls as linked_pulls
from shipmill.item_facts import login as login
from shipmill.item_facts import loose_labels as loose_labels
from shipmill.item_facts import older_page as older_page
from shipmill.item_facts import opened as opened
from shipmill.item_facts import opening_kind as opening_kind
from shipmill.item_facts import opens_as as opens_as
from shipmill.item_facts import own_body as own_body
from shipmill.item_facts import own_text as own_text
from shipmill.item_facts import own_waits as own_waits
from shipmill.item_facts import person_facts as person_facts
from shipmill.item_facts import pull_depends as pull_depends
from shipmill.item_facts import pull_facts as pull_facts
from shipmill.item_facts import recorded_depends as recorded_depends
from shipmill.item_facts import ref_of as ref_of
from shipmill.item_facts import relation_refs as relation_refs
from shipmill.item_facts import remark as remark
from shipmill.item_facts import remarks as remarks
from shipmill.item_facts import said as said
from shipmill.item_facts import same_login as same_login
from shipmill.item_facts import spec_for as spec_for
from shipmill.item_facts import text_marks as text_marks
from shipmill.item_facts import thread_cursor as thread_cursor
from shipmill.item_facts import timeline_pulls as timeline_pulls
from shipmill.item_facts import trusted as trusted
from shipmill.item_facts import whole_thread as whole_thread

# #3114: the item rules moved to item_rules; each name this read uses, as its readers find it
from shipmill.item_rules import CANDIDATES as CANDIDATES
from shipmill.item_rules import CONTEXT_AGE as CONTEXT_AGE
from shipmill.item_rules import DECIDED_LABEL as DECIDED_LABEL
from shipmill.item_rules import DECISION_LABEL as DECISION_LABEL
from shipmill.item_rules import DECLINE_RECHECK as DECLINE_RECHECK
from shipmill.item_rules import DIRECTION_PATHS as DIRECTION_PATHS
from shipmill.item_rules import GITHUB_TIME as GITHUB_TIME
from shipmill.item_rules import HOLD_AGE as HOLD_AGE
from shipmill.item_rules import MAX_PARKED_DAYS as MAX_PARKED_DAYS
from shipmill.item_rules import OPPORTUNITY_LABEL as OPPORTUNITY_LABEL
from shipmill.item_rules import PLANNED_LABEL as PLANNED_LABEL
from shipmill.item_rules import PROJECT_HELD_LABEL as PROJECT_HELD_LABEL
from shipmill.item_rules import PROJECT_LABEL as PROJECT_LABEL
from shipmill.item_rules import SELF_FOUND_NOTE as SELF_FOUND_NOTE
from shipmill.item_rules import STATE_ROWS as STATE_ROWS
from shipmill.item_rules import STATES as STATES
from shipmill.item_rules import UNOWNED_NOTE as UNOWNED_NOTE
from shipmill.item_rules import UNREAD_STATE as UNREAD_STATE
from shipmill.item_rules import UPGRADE_LABEL as UPGRADE_LABEL
from shipmill.item_rules import UPSTREAM_LABEL as UPSTREAM_LABEL
from shipmill.item_rules import WORKFLOW_BOT as WORKFLOW_BOT
from shipmill.item_rules import Checks as Checks
from shipmill.item_rules import Comment as Comment
from shipmill.item_rules import Cycle as Cycle
from shipmill.item_rules import Decisions as Decisions
from shipmill.item_rules import Holds as Holds
from shipmill.item_rules import Project as Project
from shipmill.item_rules import Pulls as Pulls
from shipmill.item_rules import ReadContext as ReadContext
from shipmill.item_rules import Roles as Roles
from shipmill.item_rules import RuleReads, RulesFailed
from shipmill.item_rules import Setup as Setup
from shipmill.item_rules import Started as Started
from shipmill.item_rules import TriageRules as TriageRules
from shipmill.item_rules import Veto as Veto
from shipmill.item_rules import Work as Work
from shipmill.item_rules import accepted_spec_marks as accepted_spec_marks
from shipmill.item_rules import after_rule as after_rule
from shipmill.item_rules import agent_holds as agent_holds
from shipmill.item_rules import answer_unread as answer_unread
from shipmill.item_rules import assignees as assignees
from shipmill.item_rules import by_person as by_person
from shipmill.item_rules import check_seen as check_seen
from shipmill.item_rules import checks_facts as checks_facts
from shipmill.item_rules import comment_tuples as comment_tuples
from shipmill.item_rules import cycle_facts as cycle_facts
from shipmill.item_rules import decisions_facts as decisions_facts
from shipmill.item_rules import direction_rule as direction_rule
from shipmill.item_rules import found_hold as found_hold
from shipmill.item_rules import gate_rule as gate_rule
from shipmill.item_rules import handed_to_intake as handed_to_intake
from shipmill.item_rules import has_check as has_check
from shipmill.item_rules import held_by as held_by
from shipmill.item_rules import held_rule as held_rule
from shipmill.item_rules import hold_refs as hold_refs
from shipmill.item_rules import hold_state as hold_state
from shipmill.item_rules import holds_facts as holds_facts
from shipmill.item_rules import home_repo as home_repo
from shipmill.item_rules import is_check as is_check
from shipmill.item_rules import item_roles as item_roles
from shipmill.item_rules import linked_prs as linked_prs
from shipmill.item_rules import live as live
from shipmill.item_rules import loops_of as loops_of
from shipmill.item_rules import maintainers_of as maintainers_of
from shipmill.item_rules import native_holds as native_holds
from shipmill.item_rules import opportunity_rule as opportunity_rule
from shipmill.item_rules import owned_rule as owned_rule
from shipmill.item_rules import parent_facts as parent_facts
from shipmill.item_rules import parked_returns as parked_returns
from shipmill.item_rules import part_text as part_text
from shipmill.item_rules import person_item as person_item
from shipmill.item_rules import pool_record as pool_record
from shipmill.item_rules import postponed_rule as postponed_rule
from shipmill.item_rules import project_facts as project_facts
from shipmill.item_rules import proposal as proposal
from shipmill.item_rules import pulls_read as pulls_read
from shipmill.item_rules import pulls_rule as pulls_rule
from shipmill.item_rules import question as question
from shipmill.item_rules import read_state as read_state
from shipmill.item_rules import recorded_facts as recorded_facts
from shipmill.item_rules import ref_state as ref_state
from shipmill.item_rules import relation_reads as relation_reads
from shipmill.item_rules import relay_refused_to as relay_refused_to
from shipmill.item_rules import relayed_after as relayed_after
from shipmill.item_rules import resolve_roles as resolve_roles
from shipmill.item_rules import reverts as reverts
from shipmill.item_rules import self_found as self_found
from shipmill.item_rules import settle as settle
from shipmill.item_rules import stack_base as stack_base
from shipmill.item_rules import stacked as stacked
from shipmill.item_rules import start_hold as start_hold
from shipmill.item_rules import start_record as start_record
from shipmill.item_rules import started_rule as started_rule
from shipmill.item_rules import trusted_verdict as trusted_verdict
from shipmill.item_rules import unique as unique
from shipmill.item_rules import unlinked_of as unlinked_of
from shipmill.item_rules import unread_after_decided as unread_after_decided
from shipmill.item_rules import upstream_note as upstream_note
from shipmill.item_rules import verdicts_seen as verdicts_seen
from shipmill.item_rules import veto_hold as veto_hold
from shipmill.item_rules import vetoed as vetoed
from shipmill.item_rules import vetoes as vetoes
from shipmill.item_rules import waiting_rule as waiting_rule
from shipmill.item_rules import window_notes as window_notes
from shipmill.item_rules import work_rule as work_rule
from shipmill.question_family import first_line as first_line
from shipmill.script_commands import child_failure

LIVE = dt.timedelta(0)  # the max_age of a read this run makes: none is kept between runs
Variables = dict[str, str | int]
# Runs one GraphQL query with its variables and returns the parsed JSON response
Runner = Callable[[str, Variables], dict[str, Any]]
Sizes = dict[str, int]
# Runs one command, such as `shipmill gh --product ... api graphql`, and returns its result
Execute = Callable[[list[str]], subprocess.CompletedProcess[str]]


ROLE_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,44}")
# An organization's login in @org/team keeps the sign-up grammar: the shapes GitHub serves past it
# (#2926) are users' logins, which model.LOGIN reads (#2934)
LOGIN_PATTERN = r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}"
USER = model.PERSON  # a role is filled by people, never an App's bot
TEAM = re.compile(r"@" + LOGIN_PATTERN + r"/[A-Za-z0-9][A-Za-z0-9_-]{0,99}")
STABLE = re.compile(r"^v?\d+\.\d+\.\d+$")
KEYWORDS = r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)"
# A PR title's closing keyword outside code spans (#987): the squash commit's subject the title
# becomes, which closes the issue once merged (D-96), as pr_gate.py and shipped.py read it. A body's
# keyword links only by GitHub's closing reference, never its text (spec 160 E5)
TITLE_CLOSER = re.compile(rf"\b{KEYWORDS}:?\s+#(\d+)\b", re.IGNORECASE)
CODE_SPAN = re.compile(r"`+[^`]*`+")


def gh_graphql(query: str, variables: Variables, execute: Execute | None = None) -> dict[str, Any]:
    """The default runner: one ``gh api graphql`` call, run by ``execute`` (default: capture)"""
    try:
        return triage_answers.gh_graphql(query, variables, execute or capture)
    except triage_answers.GhFailed as failed:
        sys.stderr.write(str(failed))
        raise SystemExit(2) from None


# A skill script loads this module by its path under this name: one run in this process finds it
sys.modules.setdefault("shipmill_triage_state", sys.modules[__name__])


def classify_open(*args: Any, now: dt.datetime | None = None, **kwargs: Any) -> tuple[str, str]:
    """`domain.items.item_rules.classify_open`, at the clock's time when ``now`` names none: `domain` reads
    no clock (spec 166 section 3)"""
    return item_rules.classify_open(*args, now=dt.datetime.now(UTC) if now is None else now, **kwargs)


def fail(message: str) -> NoReturn:
    sys.stderr.write(f"error: {message}\n")
    raise SystemExit(2)


def exiting[**Given, Found](moved: Callable[Given, Found]) -> Callable[Given, Found]:
    """A function `forge` or `domain` holds, as this read's callers know it: what it refuses is one
    `error: <message>` line on stderr and exit 2"""

    @wraps(moved)
    def call(*args: Given.args, **kwargs: Given.kwargs) -> Found:
        with failing():
            return read_or_fail(lambda: moved(*args, **kwargs))

    return call


def timestamp(text: str) -> dt.datetime:
    """A GitHub ISO 8601 time, as item_facts.timestamp reads it; one it refuses fails the read
    (exit 2) with its line"""
    try:
        return item_facts.timestamp(text)
    except ReleaseError as error:
        fail(str(error))


def resolve(issue: dict[str, Any], roles: Roles) -> tuple[tuple[str, ...], tuple[str, ...], list[str]]:
    """A person's item's roles resolved through the --role flags: the union of their users,
    of their teams, and the roles no flag gives, which resolve to the maintainer's fillers"""
    return resolve_roles(item_roles(issue), roles)


def parse_roles(values: list[str]) -> Roles:
    """The --role NAME=FILLER[,FILLER...] flags, one per role, which must include maintainer;
    ValueError names what is wrong"""
    pairs: list[tuple[str, list[str]]] = []
    for value in values:
        name, sep, fillers = value.partition("=")
        if not sep or not ROLE_NAME.fullmatch(name):
            raise ValueError(
                f"--role wants NAME=FILLER[,FILLER...] with NAME matching {ROLE_NAME.pattern}, got {value!r}"
            )
        pairs.append((name, fillers.split(",") if fillers else []))
    return roles_table(pairs)


def roles_table(given: Iterable[tuple[str, Sequence[str]]]) -> Roles:
    """#3114: the roles from each role's name and its fillers (logins or @org/team), as typed
    values with no --role flag between, checked as parse_roles checks its flags: each name once
    and well formed, each with fillers, each filler a login or a team, maintainer among them;
    ValueError names what is wrong"""
    roles: Roles = {}
    for name, fillers in given:
        if not ROLE_NAME.fullmatch(name):
            raise ValueError(f"a role's NAME must match {ROLE_NAME.pattern}, got {name!r}")
        if name in roles:
            raise ValueError(f"--role {name} is given twice")
        if not fillers:
            raise ValueError(f"--role {name} has no fillers")
        users: list[str] = []
        teams: list[str] = []
        for filler in fillers:
            if USER.fullmatch(filler):
                users.append(filler)
            elif TEAM.fullmatch(filler):
                teams.append(filler)
            else:
                raise ValueError(f"--role {name}: {filler!r} is neither a GitHub login nor @org/team")
        roles[name] = (unique(users), unique(teams))
    if MAINTAINER not in roles:
        raise ValueError(f"--role flags must include {MAINTAINER}=FILLER[,FILLER...]")
    return roles


def veto_holds(
    repo: str,
    issues: list[dict[str, Any]],
    bot_login: str | None,
    now: dt.datetime | None = None,
    run: Runner = gh_graphql,
    maintainers: Container[str] = frozenset(),
) -> dict[int, list[Veto]]:
    """Spec 067 (S-067-9): each open build issue held by its spec's approval at notify, with each
    veto_hold that holds it. The decided pull requests are read once, and only when an open issue
    is a build issue; ``now`` (default: the clock) is when the windows are read; ``maintainers``,
    whom a relayed veto may name (D-103)"""
    return spec_holds(repo, {issue["number"]: build_spec(issue) for issue in issues}, bot_login, now, run, maintainers)


def spec_holds(
    repo: str,
    builds: Mapping[int, str | None],
    bot_login: str | None,
    now: dt.datetime | None = None,
    run: Runner = gh_graphql,
    maintainers: Container[str] = frozenset(),
) -> dict[int, list[Veto]]:
    """veto_holds over each open issue's spec file (build_spec, or a build issue's facts'
    `builds`, #2923), None for one that is no build issue. A decided comment whose until= the
    rules refuse fails the read, exit 2 (failing, #3114)"""
    if not any(builds.values()):
        return {}
    moment = now if now is not None else dt.datetime.now(UTC)
    answers = read_or_fail(lambda: GitHubRepoReads(run).decided(repo, moment, max_age=LIVE))
    with failing():
        return item_rules.decided_holds([dict(p) for p in answers], builds, bot_login, moment, maintainers)


def veto_windows(
    repo: str,
    issues: list[dict[str, Any]],
    bot_login: str | None,
    now: dt.datetime | None = None,
    run: Runner = gh_graphql,
    maintainers: Container[str] = frozenset(),
) -> dict[int, str]:
    """veto_holds as each open build issue's BLOCKED note"""
    return window_notes(veto_holds(repo, issues, bot_login, now, run, maintainers))


def title_closes(title: str) -> set[int]:
    """The issue numbers a pull request's title closes, outside code spans: the squash commit's
    subject it becomes, which closes them once merged (D-96, #987). A body's closing keyword is
    read by GitHub's closing reference alone (spec 160 E5), never here"""
    return {int(n) for n in TITLE_CLOSER.findall(CODE_SPAN.sub("", title))}


def merge_times(issue: dict[str, Any], numbers: list[int]) -> list[str]:
    """When each same-repo linked PR among ``numbers`` merged (#1671), linked by a
    cross-reference or by hand (a ConnectedEvent's subject), as linked_prs reads them; a PR
    read without mergedAt adds none"""
    return sorted(
        str(pr["mergedAt"])
        for node in issue["timelineItems"]["nodes"]
        if "subject" in node or ("source" in node and not node.get("isCrossRepository"))
        for pr in [node.get("subject", node.get("source")) or {}]
        if pr.get("number") in numbers and pr.get("mergedAt")
    )


def upstream_states(
    refs: set[tuple[str, str, int]],
) -> tuple[dict[tuple[str, str, int], str], dict[tuple[str, str, int], str]]:
    """Each upstream issue's or pull request's state as ref_state reads it, and, for one
    that closed, when it closed: a person's hand-off counts only after its newest hold closed"""
    states, closes, _, _ = upstream_reads(refs)
    return states, closes


def upstream_reads(
    refs: set[Ref], labelled: frozenset[Ref] = frozenset()
) -> tuple[dict[Ref, str], dict[Ref, str], frozenset[Ref], frozenset[Ref]]:
    """upstream_states' answer, which of the refs GitHub gave as issues (issue_refs), and which
    of the ``labelled`` ones, the opportunities grouped requests name (#2054), carry the planned
    label: their labels are read in the same query, and no other ref's"""
    if not refs:
        return {}, {}, frozenset(), frozenset()
    ordered = sorted(refs)
    proc = gh_call.run(["gh", "api", "graphql", "-f", f"query={states_query(ordered, labelled)}"])
    data = json.loads(proc.stdout or "{}").get("data") or {}
    states, closes = read_states(data, ordered)
    return states, closes, issue_refs(data, ordered), planned_refs(data, ordered, labelled)


def watch_module() -> ModuleType:
    """github-ship-watch's watch_state.py's logic, for how a skill script runs the CLI: the
    package's shipmill.state.watch (S-148-7), loading no file; imported when first asked, as it
    imports this module"""
    return importlib.import_module("shipmill.state.watch")


def retro_module() -> ModuleType:
    """retro.py's logic: the package's shipmill.scripts.retro (S-148-9), loading no file; a
    script loading retro.py's shim shares its names"""
    return importlib.import_module("shipmill.scripts.retro")


def gh_call_module() -> ModuleType:
    """gh_call.py's logic: the module registered as shipmill_gh_call, which is the package's
    shipmill.scripts.gh_call (S-148-4), loading no file"""
    loaded = sys.modules.get("shipmill_gh_call")
    if loaded is not None:
        return loaded
    return gh_call_bridge.module()


gh_call = gh_call_module()


def capture(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    proc: subprocess.CompletedProcess[str] = gh_call.run(cmd)
    return proc


class StateReads(triage_facts.StateReads):
    """forge.triage_facts.StateReads, through gh_call.run when no run is given"""

    def __init__(self, labelled: frozenset[Ref] = frozenset(), run: Execute | None = None) -> None:
        super().__init__(labelled, run if run is not None else capture)


class Ahead(triage_ahead.Ahead):
    """forge.triage_ahead.Ahead on this run's threads: a worker writes into its run's capture
    (#2879), and a failed GraphQL call ends the run as gh_graphql does"""

    def __init__(self, execute: Execute = capture, workers: int = triage_ahead.AHEAD_WORKERS) -> None:
        super().__init__(execute, thread_output.Pool(max_workers=workers))

    def graphql(self, query: str, variables: Variables) -> dict[str, Any]:
        return gh_graphql(query, variables, self)


def fetch(
    repo: str,
    closed: int,
    stable_pattern: re.Pattern[str] = STABLE,
    run: Runner = gh_graphql,
    now: dt.datetime | None = None,
    labels: Sequence[str] = (),
    ahead: triage_ahead.Ahead | None = None,
    numbers: Sequence[int] | None = None,
    more: Context | None = None,
    by_number: bool = False,
) -> dict[str, Any]:
    """`forge.triage_reads.fetch`, its note on stderr, and what it refuses as this read's fail"""
    return exiting(triage_reads.fetch)(
        repo,
        closed,
        lambda name: stable_pattern.match(name) is not None,
        run,
        now=now,
        labels=labels,
        ahead=ahead,
        numbers=numbers,
        more=more,
        by_number=by_number,
        say=sys.stderr.write,
    )


def latest_stable(tags: list[dict[str, Any]], pattern: re.Pattern[str] = STABLE) -> tuple[dt.datetime, str] | None:
    """`domain.items.triage_context.latest_stable`, a stable tag being one ``pattern`` matches"""
    return exiting(triage_context.latest_stable)(tags, lambda name: pattern.match(name) is not None)


def relation_states(issue: dict[str, Any]) -> dict[model.ItemRef, tuple[str, str | None]]:
    """#2921: each item the forge relates to the issue (blocked by, sub-issue) with its state as
    ref_state reads it and when it closed, as the issue's read gave them: holds_facts' states"""
    native = native_holds(issue).items()
    return {model.ItemRef(f"{o}/{n}", k): (state, closed) for (o, n, k), (_, state, closed) in native}


def cycles(
    issues: list[dict[str, Any]], repo: tuple[str, str], marker: str, skipped: set[int], bot_login: str | None
) -> dict[int, list[Ref]]:
    """Each open issue of the repo on a cycle (spec 041), by number, with its loop as
    shortest_loop reads it, each issue in the repo's spelling and the first repeated at the
    end. The links are the holds triage reads, in one graph and with no extra query: an open
    issue's, once triaged or a person's item, in its `item depends=` pair or reading
    and the forge's blockedBy and sub-issues, kept to the repo's open issues. A
    ``skipped`` issue (read as UNTRUSTED) has none, so no loop runs through one. A comment's
    waits-on pair or reading is no link, as chains.py reads none"""
    return loops_of(
        {int(issue["number"]): cycle_links(issue, repo, marker, bot_login) for issue in issues}, repo, skipped
    )


def product_show(execute: Execute = capture) -> Callable[[], str]:
    """The direction of the checkout in the current directory, as `uvx shipmill==<the plugin's
    version> product show --json --local` prints it (spec 111, as intake_state.py --plans reads
    its goals): --local, so a component reads only its own ids (spec 071). Run once more with
    uv's index refreshed when uv found no such version (#597); no uvx, a broken plugin.json, or
    a failed run exits 2"""

    def read() -> str:
        ws = watch_module()
        try:
            cli: list[str] = ws.shipmill_cli()
        except ws.Refused as refused:
            fail(str(refused).removeprefix("error: "))
        cmd = [*cli, "product", "show", "--json", "--local"]
        try:
            proc: subprocess.CompletedProcess[str] = ws.pinned(cmd, execute)
        except FileNotFoundError:
            fail("uvx is not on PATH: a checkout with docs/product.md reads its direction with `shipmill product show`")
        if proc.returncode != 0:
            fail(f"shipmill product show failed with exit {proc.returncode}: {child_failure(proc)}")
        return proc.stdout

    return read


def direction_ids(text: str) -> DirectionRecord:
    """`shipmill product show --json`'s goals and non-goal ids, as the rules read its record
    (item_rules.direction_record); one they refuse fails the read, exit 2"""
    with failing():
        return direction_record(json_record(text))


def json_record(text: str) -> dict[str, object]:
    """The record `shipmill product show --json` printed"""
    try:
        record = json.loads(text)
    except json.JSONDecodeError as exc:
        fail(f"shipmill product show printed no JSON: {exc}")
    if not isinstance(record, dict):
        fail("shipmill product show --json printed no object")
    return record


class DirectionIds(RuleDirectionIds):
    """The direction's goal and non-goal ids (spec 111) from the text ``read`` (product_show) gives,
    read the first time a verdict names one and never again in the run"""

    def __init__(self, read: Callable[[], str]) -> None:
        super().__init__(lambda: direction_ids(read()))


def declined_rows(
    repo: str,
    marker: str,
    bot_login: str | None,
    direction: DirectionIds,
    trusted_only: bool = False,
    run: Runner = gh_graphql,
) -> list[dict[str, Any]]:
    """Spec 111's DECLINE_RECHECK lines: each closed issue, closed as not planned, whose newest
    trusted triage comment (D-16) is a Won't fix (non-goal) hitting an N-n the direction no
    longer lists, noted `N-n is no longer a non-goal`. Found with one search of at most 100
    issues; with ``trusted_only``, one whose author isn't trusted reads nothing (D-16)"""
    nodes = read_or_fail(lambda: triage_reads.declined(run, repo))
    with failing():
        return closed_rules.declined_rows(nodes, bot_login, direction, trusted_only)


# every page of an item's comments through REST, one JSON array a line: its login, association, text,
# databaseId, createdAt, updatedAt (a REST comment's edit time, which a reading binds to) and author type
REST_COMMENT = (
    '.[] | [(.user.login // "ghost"), (.author_association // "NONE"), (.body // ""), .id, .created_at, '
    '.updated_at, (.user.type // "User")] | @json'
)


def rest_comments(out: str, bot_login: str | None) -> list[Comment]:
    """REST_COMMENT's lines as comments, oldest first, each with the reading bound to it
    (comment_tuples over them as GraphQL's nodes; a comment updated since it was posted reads as
    edited then); a line that is no comment raises ValueError"""
    nodes = []
    for line in out.splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            raise ValueError("gh's answer isn't JSON") from None
        if not isinstance(row, list) or len(row) != 7:
            raise ValueError(f"gh printed {line[:80]!r}, not a comment")
        name, association, body, number, created, updated, kind = row
        texts = (name, association, body, created, updated, kind)
        if not all(isinstance(t, str) for t in texts) or type(number) is not int:
            raise ValueError(f"gh printed {line[:80]!r}, not a comment")
        author = None if name == GHOST else {"login": name.removesuffix("[bot]"), "__typename": kind}
        nodes.append(
            {
                "author": author,
                "authorAssociation": association,
                "body": body,
                "databaseId": number,
                "createdAt": created,
                "lastEditedAt": None if updated == created else updated,
            }
        )
    return comment_tuples({"comments": {"nodes": nodes}}, bot_login)


def readable_facts(
    issue: dict[str, Any], repo: tuple[str, str], marker: str = "Triage:", bot_login: str | None = None
) -> model.ItemFacts | None:
    """`forge.triage_facts.readable_facts`, with the `marker` its old callers pass and it never read"""
    return triage_facts.readable_facts(issue, repo, bot_login)


def closed_facts(
    issue: dict[str, Any], repo: tuple[str, str], marker: str = "Triage:", bot_login: str | None = None
) -> model.ItemFacts:
    """`forge.triage_facts.closed_facts`, with the `marker` its old callers pass and it never read"""
    return exiting(triage_facts.closed_facts)(issue, repo, bot_login)


def held_head(node: dict[str, Any]) -> bool:
    """S-106-16: a project's head reading held, as intake_state.py --projects reads it: labelled
    project, and labelled held or with no check issue among its sub-issues (every page read by
    then). Read without sub-issues (a forge that refused them), a head unlabelled held reads as
    any parent: no check issue can be told there"""
    names = node_labels(node)
    if PROJECT_LABEL not in names:
        return False
    if PROJECT_HELD_LABEL in names:
        return True
    subs = node.get("subIssues")
    return subs is not None and not any(is_check(sub) for sub in subs.get("nodes") or [])


def held_projects(issues: list[dict[str, Any]], repo: tuple[str, str]) -> dict[int, str]:
    """S-106-16: the note `project #<head> held` for each open held head of the repo, each of
    its open sub-issues, and each open sub-issue of a check issue under a head labelled held
    (the parts two levels deep), read from the open issues' own sub-issues, so the query reads
    no parent's; every other issue reads as any parent does. The labels aren't checked for
    their author: a hold only stops work, and only someone with write access makes an issue
    another's sub-issue"""
    here = f"{repo[0]}/{repo[1]}".lower()
    by_number = {int(i["number"]): i for i in issues}

    def own_open(node: dict[str, Any]) -> bool:
        where = str((node.get("repository") or {}).get("nameWithOwner") or here).lower()
        return where == here and node.get("state") == "OPEN"

    found: dict[int, str] = {}
    for issue in issues:
        if not held_head(issue):
            continue
        note = f"project #{issue['number']} held"
        found[int(issue["number"])] = note
        labelled = PROJECT_HELD_LABEL in node_labels(issue)
        for sub in (issue.get("subIssues") or {}).get("nodes") or []:
            if not own_open(sub):
                continue
            found.setdefault(int(sub["number"]), note)
            check = by_number.get(int(sub["number"]))
            if labelled and check is not None and is_check(sub):
                for part in (check.get("subIssues") or {}).get("nodes") or []:
                    if own_open(part):
                        found.setdefault(int(part["number"]), note)
    return found


def project_work(
    head: dict[str, Any], parts: Sequence[dict[str, Any]], bot_login: str | None, unmerged: Callable[[int], bool]
) -> Work:
    """#1802, S-106-29: a started project's work is done once every part is closed, no pull
    request linked to the head is open, and, with no part filed, one of them merged (the head
    built like any issue, its PRs saying `Part of #<head>`). A merged PR whose revert the
    --bot-login reopened the head over is no merged work while the revert stands, that is
    unless ``unmerged`` says the revert was closed unmerged (spec 079, as classify_open reads
    it), and the revert itself is no work of the head's. Read from the head's timelineItems
    (linked_prs) and comments; intake_state.py --projects reads its heads with it too"""
    opens = [p.get("state") == "OPEN" for p in parts]
    return work_rule(linked_prs(head, bot_login), reverts(head, bot_login), opens, unmerged)


def started_projects(
    issues: list[dict[str, Any]],
    repo: tuple[str, str],
    bot_login: str | None = None,
    states: Mapping[Ref, str] | None = None,
) -> dict[int, Started]:
    """#1802: each started project, keyed by its head's number and by its check issue's, read
    from the open issues' own sub-issues and linked PRs. A head read without sub-issues (a forge
    that refused them) starts none: no check issue can be told there. A merged PR whose revert
    the --bot-login reopened the head over is no merged work while the revert stands (spec 079,
    as classify_open reads it), and the revert itself is no work of the head's"""
    here = f"{repo[0]}/{repo[1]}".lower()
    by_number = {int(i["number"]): i for i in issues}
    found: dict[int, Started] = {}
    for head in issues:
        if PROJECT_LABEL not in node_labels(head) or held_head(head) or head.get("subIssues") is None:
            continue
        subs = head["subIssues"].get("nodes") or []
        check = next(
            (
                s
                for s in subs
                if is_check(s)
                and s.get("state") == "OPEN"
                and str((s.get("repository") or {}).get("nameWithOwner") or here).lower() == here
            ),
            None,
        )
        if check is None:
            continue
        number = int(check["number"])
        inner = ((by_number.get(number) or {}).get("subIssues") or {}).get("nodes") or []
        parts = [s for s in subs if not is_check(s)] + list(inner)
        work = project_work(head, parts, bot_login, lambda r: (states or {}).get((*repo, r)) == "CLOSED_UNMERGED")
        ends = [str(p["closedAt"]) for p in parts if p.get("closedAt")] + merge_times(head, work.merged)
        started = Started(int(head["number"]), number, work.done, ends, f"({work.progress})")
        found[started.head] = started
        found.setdefault(number, started)
    return found


# `domain.items.closed_rules.classify_closed`, and what it refuses as this read's fail
classify_closed = exiting(closed_rules.classify_closed)


def closed_rows(
    data: dict[str, Any],
    closed: int,
    hold: str,
    incident: str,
    bot_login: str | None,
    maintainers: Container[str] = frozenset(),
    repo: tuple[str, str] | None = None,
    marker: str = "Triage:",
    trusted_only: bool = False,
) -> list[dict[str, Any]]:
    """`domain.items.closed_rules.closed_rows`, each recent closed issue with its facts when ``repo`` is
    given and the model takes them (#2921)"""
    recent = data["closed"]["nodes"][:closed]
    facts = None if repo is None else [triage_facts.readable_closed(i, repo, bot_login) for i in recent]
    with failing():
        return closed_rules.closed_rows(data, closed, hold, incident, bot_login, maintainers, facts, trusted_only)


def parked_days(text: str) -> int:
    """--parked-days: a whole number of days from 0 to MAX_PARKED_DAYS, as the config's key"""
    if not re.fullmatch(r"[0-9]+", text) or int(text) > MAX_PARKED_DAYS:
        raise argparse.ArgumentTypeError(f"must be a whole number of days from 0 to {MAX_PARKED_DAYS}, got {text!r}")
    return int(text)


def self_found_date(text: str) -> dt.date:
    """--self-found-since: a date, YYYY-MM-DD, as the config's [agents] self_found_held_since"""
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text) is None:
        raise argparse.ArgumentTypeError(f"must be a date, YYYY-MM-DD, got {text!r}")
    try:
        return dt.date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"must be a date, YYYY-MM-DD, got {text!r}") from None


def grouped_in(issues: list[dict[str, Any]], repo: tuple[str, str]) -> dict[int, list[int]]:
    """#1643: each number the Evidence section of an open opportunity issue (labelled
    opportunity) names, as #N, owner/name#N of the repo, or its URL, with the opportunities
    naming it, ascending; an opportunity never groups itself. From the bodies the first query
    already reads"""
    return groups_of({int(issue["number"]): grouped_text(issue, repo) for issue in issues})


# #2924, S-158-6: the triage read's state rule as one function over an issue's facts and its read's
# context, which the run calls with the context its reads give and model.derive calls, through
# TriageRules, with the context the facts it holds give. Nothing below reads GitHub but the repo
# reads a reader hands in (RuleAnswers: tags, decided spec pull requests, the direction)


@dataclass(frozen=True)
class Releases:
    """#2924: RuleAnswers over what a read already holds: the run's own reads, or a test's"""

    tag: tuple[dt.datetime, str] | None = None
    reader: item_rules.RevisitReads | None = None
    pulls: Sequence[dict[str, Any]] = ()
    ids: DirectionIds | None = None
    specs: Mapping[str, str] = default_field(default_factory=dict)  # spec 165: a spec file's status, by path
    plans: Mapping[int, str] = default_field(default_factory=dict)  # spec 165: a plan's intake state, by number

    def spec_status(self, repo: str, path: str) -> str | None:
        return self.specs.get(path)

    def plan_state(self, repo: str, number: int, maintainers: frozenset[str]) -> str | None:
        return self.plans.get(number)

    def stable(self, repo: str) -> tuple[dt.datetime, str] | None:
        return self.tag

    def revisits(self, repo: str) -> item_rules.RevisitReads | None:
        return self.reader

    def decided(self, repo: str, now: dt.datetime) -> Sequence[dict[str, Any]]:
        return self.pulls

    def direction(self, repo: str) -> DirectionIds | None:
        return self.ids


class LiveWork:
    """Spec 165: item_rules.WorkReads from GitHub, each spec file and plan read once"""

    def __init__(self, run: Runner = gh_graphql) -> None:
        self.run = run
        self._specs: dict[tuple[str, str], str | None] = {}
        self._plans: dict[tuple[str, int], str | None] = {}

    def spec_status(self, repo: str, path: str) -> str | None:
        """Spec 165: the status line of the spec file at path on repo's default branch; None for
        none or no such file"""
        key = (repo.casefold(), path)
        if key not in self._specs:
            text = read_or_fail(lambda: triage_reads.spec_text(self.run, repo, path))
            self._specs[key] = None if text is None else spec_status_of(text)
        return self._specs[key]

    def plan_state(self, repo: str, number: int, maintainers: frozenset[str]) -> str | None:
        """Spec 165: the state intake reads plan repo#number in (github.read_plan_state); None for
        no plan, and for one it can't read, with one stderr line: the issue stays held"""
        key = (repo.casefold(), number)
        if key not in self._plans:
            from shipmill.github import read_plan_state  # noqa: PLC0415 - its imports reach back to this module

            try:
                self._plans[key] = read_plan_state(self.run, repo, number, maintainers)
            except ReleaseError as error:
                sys.stderr.write(f"plan {repo}#{number} can't be read, so its items stay held: {error}\n")
                self._plans[key] = None
        return self._plans[key]


def repo_reads(
    run: Runner = gh_graphql,
    execute: Execute = capture,
    direction: Callable[[], str] | None = None,
    viewer: Callable[[], str] | None = None,
) -> GitHubRepoReads:
    """S-169-15: the live repo reads through this read's runners. The direction is ``direction``'s
    `product show --json` record, or product_show's uvx run in the current folder (#3096)"""
    return GitHubRepoReads(run, loud(execute), lambda: json_record((direction or product_show(execute))()), viewer)


def rules_of(
    setup: Setup | Sequence[str],
    top: Path,
    retry: dt.timedelta,
    run: Runner = gh_graphql,
    execute: Execute = capture,
    land: str | None = None,
    direction: Callable[[], str] | None = None,
    pattern: re.Pattern[str] = STABLE,
    self_found: Callable[[Path], dt.date | None] | None = None,
    reads: RepoReads | None = None,
    max_age: dt.timedelta = LIVE,
) -> TriageRules:
    """#2924: this version's model.Rules for a reader of facts such as `items show`, set as the
    triage read is: by ``setup`` (#3114: a Setup its caller built from typed values, read as it
    is, with no flag parsed; or the triage read's flags, which setup_of parses), the gate's
    retry_hours, and RuleReads in the checkout ``top``: the tags, decided pull requests and
    direction it reads only when an issue needs them, live through ``run`` and ``execute``, or
    through ``reads``, none older than ``max_age`` (a reader of the item cache passes
    store.answers.KeptRepoReads, so a warm one reads no GitHub, #2939, D-196), a stable tag
    being one ``pattern`` matches (or the flags' --stable-tag-regex).
    ``land`` is the effective [autonomy] land level a pull request's waiting row reads (pull_row).
    ``direction``, when given, reads the direction's `product show --json` record in place of
    product_show's uvx run in the current folder (#3096). Spec 165: a setup with no self-found
    date takes the one ``self_found`` reads of ``top`` (configured_self_found: its config's
    [agents] self_found_held_since), so `items show` holds a self-found issue as the gate's read
    does"""
    if not isinstance(setup, Setup):
        setup, pattern = setup_of(setup, pattern)
    since = None if setup.self_found_since is not None else (self_found or configured_self_found)(top)
    if since is not None:  # spec 165: the checkout's [agents] self_found_held_since; else the setup as it is
        setup = replace(setup, self_found_since=since)
    steered = (top / "docs" / "product.md").is_file()
    answers = RuleReads(
        reads or repo_reads(run, execute, direction),
        LiveWork(run),
        lambda name: pattern.match(name) is not None,
        steered,
        max_age,
    )
    return TriageRules(setup, answers, retry, land)


def configured_self_found(top: Path) -> dt.date | None:
    """Spec 165: the checkout's [agents] self_found_held_since (S-165-1), None without the
    config, its [agents] or the key, or when the config refuses the key (no app_id)"""
    from shipmill.agents import AgentsConfig  # noqa: PLC0415 - the config reader stays off this module's import
    from shipmill.config import CONFIG_PATH  # noqa: PLC0415
    from shipmill.config import read as read_config  # noqa: PLC0415

    path = top / CONFIG_PATH
    if not path.is_file() or "agents" not in read_config(path):
        return None
    return AgentsConfig.load(top).self_found_held_since


def setup_of(flags: Sequence[str], pattern: re.Pattern[str] = STABLE) -> tuple[Setup, re.Pattern[str]]:
    """The triage rules' Setup and stable-tag pattern from the triage read's flags (--marker,
    --postponed-label, --bot-login, --trusted-only, --home, --role, --parked-days,
    --self-found-since, --stable-tag-regex, its default ``pattern``; any other is refused): a ReleaseError names
    what is wrong. A caller holding typed values builds the Setup itself (#3114)"""
    parser = argparse.ArgumentParser(prog="triage rules", add_help=False, exit_on_error=False)
    parser.add_argument("--marker", default="Triage:")
    parser.add_argument("--postponed-label", default="postponed")
    parser.add_argument("--bot-login")
    parser.add_argument("--trusted-only", action="store_true")
    parser.add_argument("--home")
    parser.add_argument("--role", action="append")
    parser.add_argument("--parked-days", type=parked_days, default=0)
    parser.add_argument("--self-found-since", type=self_found_date)
    parser.add_argument("--stable-tag-regex", default=pattern.pattern)
    try:
        args, rest = parser.parse_known_args(list(flags))
        roles = None if args.role is None else parse_roles(args.role)
        if args.stable_tag_regex != pattern.pattern:
            pattern = re.compile(args.stable_tag_regex)
    except (argparse.ArgumentError, argparse.ArgumentTypeError, ValueError, re.error) as error:
        raise ReleaseError(f"the triage rules' flags: {error}") from error
    if rest:
        raise ReleaseError(f"the triage rules take no {' '.join(rest)}")
    if args.home is not None and not home_repo(args.home):
        raise ReleaseError(f"the triage rules' --home must be owner/name, got {args.home!r}")
    if args.bot_login is not None and not args.bot_login.strip():
        raise ReleaseError("the triage rules' --bot-login must not be empty")
    setup = Setup(
        args.marker,
        args.postponed_label,
        args.bot_login,
        args.trusted_only,
        args.home,
        roles,
        args.parked_days,
        args.self_found_since,
    )
    return setup, pattern


def loud(execute: Execute) -> Execute:
    """execute, with a failed command's stderr written as it came, above this read's own line"""

    def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        proc = execute(cmd)
        if proc.returncode == 0:
            return proc
        sys.stderr.write(proc.stderr)
        return subprocess.CompletedProcess(cmd, proc.returncode, proc.stdout, "")

    return run


def read_or_fail[Found](read: Callable[[], Found]) -> Found:
    """A repo read forge makes, whose refusal fails this read: `error: <message>`, exit 2"""
    try:
        return read()
    except ReleaseError as error:
        fail(str(error))


@contextlib.contextmanager
def failing() -> Iterator[None]:
    """#3114: the item rules' refusal (item_rules.RulesFailed) as this read's fail: `error:
    <message>` on stderr and exit 2, as when the rules lived here and called fail themselves"""
    try:
        yield
    except RulesFailed as failed:
        fail(str(failed))


def answered(proc: subprocess.CompletedProcess[str]) -> subprocess.CompletedProcess[str]:
    """`shipmill state triage`'s run (spec 169, S-169-19) as its old readers take one: stdout a JSON line
    per row, without the fields that don't apply to it, then the room under --wip; stderr the notes;
    a run that gave no result exits 2 (an unexpected failure's 1 is no answer), its stderr why"""
    try:
        answer = json.loads(proc.stdout)
    except ValueError:
        answer = None
    if not isinstance(answer, dict) or not whole(answer) or proc.returncode not in (0, 1):
        why = (script_commands.child_failure(proc) or "it printed no result").rstrip()
        return subprocess.CompletedProcess(proc.args, max(proc.returncode, 2), "", f"{why}\n")
    rows = [{k: v for k, v in row.items() if k in ALWAYS or applies(v)} for row in answer["rows"]]
    room = [] if answer["room"] is None else [answer["room"]]
    out = "".join(f"{json.dumps(line, sort_keys=True)}\n" for line in (*rows, *room))
    said = "".join(f"{note}\n" for note in answer["notes"])
    return subprocess.CompletedProcess(proc.args, proc.returncode, out, said + (proc.stderr or ""))


def whole(answer: dict[str, Any]) -> bool:
    """Whether the object is the command's result: each row with its number and state, the room and
    the notes, so an answer of another shape is refused and never read as a repo with nothing open"""
    rows, notes = answer.get("rows"), answer.get("notes")
    return (
        answer.get("ok") is True
        and isinstance(rows, list)
        and all(
            isinstance(row, dict) and type(row.get("number")) is int and isinstance(row.get("state"), str)
            for row in rows
        )
        and isinstance(notes, list)
        and isinstance(answer.get("room", ""), dict | None)
    )


def applies(value: object) -> bool:
    """Whether a row's field says something of its issue: null and false say it doesn't apply, and an
    empty list is an answer"""
    return value is not None and value is not False


def in_process(words: Sequence[str], here: Path | None = None) -> subprocess.CompletedProcess[str]:
    """`shipmill state triage <words>` run in this process on the checkout here, the working folder when
    None, as its old readers take it (answered). Its output is its own, never this process's streams"""
    from shipmill.commands import Found, entry  # noqa: PLC0415 - the runner loads the views, which few callers need

    out, err = io.StringIO(), io.StringIO()
    place = () if here is None else ("--repo", str(here))
    found = Found(("state", "triage"), "state_triage", (*place, *words))
    code = entry.execute(found, out, err)
    ran = ["shipmill", "state", "triage", *words]
    return answered(subprocess.CompletedProcess(ran, code, out.getvalue(), err.getvalue()))
