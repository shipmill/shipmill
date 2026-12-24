"""What the triage read's rules read across issues: the loops, build specs, projects and grouped
requests of the open issues, the states their holds name, the newest stable tag, the self-found
issues whose acceptance the read asks for, and the expedite outcomes' issues. An open issue whose
facts the model refuses takes part by its text, never left out (#2923, S-158-6).

Lifted from `state/triage.py` (spec 169, slice 7), which imports each name back.
"""

import datetime as dt
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import item_marks
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.item_rules import (
    CONTEXT_AGE,
    OPPORTUNITY_LABEL,
    PLANNED_LABEL,
    UNREAD_STATE,
    Project,
    cycle_facts,
    hold_state,
    loops_of,
    part_text,
    project_facts,
    pulls_read,
    timestamp,
)
from shipmill.domain.items.item_text import UTC, Ref, accepted_logins, dig, fold, login, same_login
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import LabelName
from shipmill.domain.items.source import ItemSource, Known, Unread
from shipmill.domain.items.triage_text import build_spec, cycle_links, grouped_text, moment_or_none, node_labels
from shipmill.domain.reference import ItemRef


def upstream_facts(
    refs: set[Ref], labelled: frozenset[Ref], source: ItemSource
) -> tuple[dict[Ref, str], dict[Ref, str], frozenset[Ref], frozenset[Ref]]:
    """#2923, S-158-6: upstream_reads' answer from each ref's facts read through the source: its
    state and close time (hold_state), whether it is an issue, and whether one among
    ``labelled`` carries the planned label; one the source couldn't read reads UNKNOWN"""
    if not refs:
        return {}, {}, frozenset(), frozenset()
    found = source.read([ItemRef(f"{o}/{n}", k) for o, n, k in sorted(refs)], max_age=CONTEXT_AGE)
    states: dict[Ref, str] = {}
    closes: dict[Ref, str] = {}
    issues: set[Ref] = set()
    planned: set[Ref] = set()
    for ref in sorted(refs):
        answer = found.get(ItemRef(f"{ref[0]}/{ref[1]}", ref[2]))
        if answer is None:
            raise ShipmillError(f"the item source answered nothing for {ref[0]}/{ref[1]}#{ref[2]}")
        if isinstance(answer, Unread):
            states[ref] = UNREAD_STATE[0]
            continue
        facts = answer.facts
        states[ref], closed = hold_state(facts)
        if facts.closed_at is not None:
            closes[ref] = facts.closed_at
        if facts.kind is Kind.ISSUE:
            issues.add(ref)
            if ref in labelled and LabelName(PLANNED_LABEL) in facts.labels:
                planned.add(ref)
    return states, closes, frozenset(issues), frozenset(planned)


def product_reads(states: dict[Ref, str], repo: tuple[str, str], home: str | None) -> list[Ref]:
    """The holds a component reads again through `shipmill gh --product` (spec 065): those on
    another repo's item that plain gh read no state for. None without --home, or with --home
    naming the checkout's own repo: there nothing changes (S-065-10)"""
    if home is None or home.lower() == "/".join(repo).lower():
        return []
    own = (repo[0].lower(), repo[1].lower())
    return sorted(r for r, state in states.items() if fold(r)[:2] != own and state == "UNKNOWN")


def read_open(
    issues: Sequence[Mapping[str, Any]], repo: tuple[str, str], source: ItemSource
) -> dict[int, ItemFacts | None]:
    """#2923: each open issue's own facts through the source, None for one it couldn't read,
    which reads its text"""
    refs = [ItemRef("/".join(repo), int(issue["number"])) for issue in issues]
    found = source.read(refs, max_age=CONTEXT_AGE)
    read: dict[int, ItemFacts | None] = {}
    for ref in refs:
        if ref not in found:
            raise ShipmillError(f"the item source answered nothing for {ref}")
        answer = found[ref]
        read[ref.number] = answer.facts if isinstance(answer, Known) else None
    return read


def each_open[T](
    issues: list[dict[str, Any]],
    repo: tuple[str, str],
    source: ItemSource,
    text: Callable[[dict[str, Any]], T],
    facts: Callable[[ItemFacts, dict[str, Any]], T],
) -> dict[int, T]:
    """#2923: each open issue's reading from its facts read through the source, or from its
    text when the source couldn't read it, by number"""
    read = read_open(issues, repo, source)
    found: dict[int, T] = {}
    for issue in issues:
        own = read[int(issue["number"])]
        found[int(issue["number"])] = text(issue) if own is None else facts(own, issue)
    return found


def cycles_facts(
    issues: list[dict[str, Any]],
    repo: tuple[str, str],
    marker: str,
    skipped: set[int],
    source: ItemSource,
    bot_login: str | None,
) -> dict[int, list[Ref]]:
    """#2923, S-158-6: cycles over each open issue's facts read through the source (cycle_facts);
    one it couldn't read takes part by its text (cycle_links)"""
    links = each_open(
        issues, repo, source, lambda i: cycle_links(i, repo, marker, bot_login), lambda f, _: cycle_facts(f, bot_login)
    )
    return loops_of(links, repo, skipped)


def builds_facts(issues: list[dict[str, Any]], repo: tuple[str, str], source: ItemSource) -> dict[int, str | None]:
    """#2923, S-158-6: each open issue's spec file, a build issue's (spec 067), from its facts'
    `builds`; one the source couldn't read reads its body's first line (build_spec)"""
    return each_open(issues, repo, source, build_spec, lambda f, _: item_marks.builds_of(f))


def grouped_in_facts(issues: list[dict[str, Any]], repo: tuple[str, str], source: ItemSource) -> dict[int, list[int]]:
    """#2923, S-158-6: grouped_in over each open opportunity's facts (grouped_facts); one the
    source couldn't read reads its Evidence section's text (grouped_text)"""
    return groups_of(each_open(issues, repo, source, lambda i: grouped_text(i, repo), lambda f, _: grouped_facts(f)))


def project_text(issue: dict[str, Any], repo: tuple[str, str], bot_login: str | None) -> Project:
    """Project from an issue's node: its labels, sub-issue nodes and pull requests' text"""
    subs = issue.get("subIssues")
    parts = None if subs is None else tuple(part_text(n, repo) for n in subs.get("nodes") or [])
    return Project(int(issue["number"]), node_labels(issue), parts, pulls_read(issue, repo, bot_login))


def projects_of(
    issues: list[dict[str, Any]], repo: tuple[str, str], bot_login: str | None, source: ItemSource
) -> dict[int, Project]:
    """#2923: each open issue's Project from its facts read through the source; one the source
    couldn't read, from its text"""
    return each_open(
        issues,
        repo,
        source,
        lambda i: project_text(i, repo, bot_login),
        lambda f, i: project_facts(f, i, bot_login, source),
    )


# Spec 070: an accepted opportunity's (D-10) class of service, a label a person adds to it
EXPEDITE_LABEL = "expedite"


FIXED_DATE_LABEL = "fixed-date"


CLASS_LABELS = (EXPEDITE_LABEL, FIXED_DATE_LABEL)


def self_found_candidates(
    issues: Sequence[Mapping[str, Any]], bot_login: str | None, since: dt.date | None
) -> list[int]:
    """S-165-8: the open issues whose acceptance the read asks for: those the --bot-login authored
    on or after since (UTC), by number; none without both"""
    if bot_login is None or since is None:
        return []
    return [
        int(i["number"])
        for i in issues
        if same_login(login(i.get("author")), bot_login)
        and timestamp(str(i["createdAt"])).astimezone(UTC).date() >= since
    ]


def with_accepted(issues: Sequence[dict[str, Any]], read: Mapping[int, Mapping[str, Any]]) -> None:
    """Each issue read its acceptance gets its `reactions` and `blocking`, which issue_facts reads
    as accepted_by and blocking"""
    for issue in issues:
        node = read.get(int(issue["number"]))
        if node is not None:
            issue.update({k: v for k, v in node.items() if k in ("reactions", "blocking")})


def accepted_by_maintainer(node: Mapping[str, Any], maintainers: frozenset[str], bot_login: str | None) -> bool:
    """S-165-5, as item_rules.accepted reads the facts: a `+1` by a maintainer's login, never the bot's"""
    return any(
        name.casefold() in maintainers and not (bot_login is not None and same_login(name, bot_login))
        for name in accepted_logins(node)
    )


def grouped_facts(facts: ItemFacts) -> list[int]:
    """#2923, S-158-6: grouped_text from an opportunity's facts, its `evidence`, reading no text"""
    if LabelName(OPPORTUNITY_LABEL) not in facts.labels:
        return []
    return [r.number for r in item_marks.evidence_of(facts) if r.repo.lower() == facts.ref.repo.lower()]


def groups_of(named: Mapping[int, list[int]]) -> dict[int, list[int]]:
    """grouped_in over the numbers each opportunity names: each with the opportunities naming it"""
    found: dict[int, set[int]] = {}
    for opportunity, numbers in named.items():
        for number in numbers:
            found.setdefault(number, set()).add(opportunity)
    return {n: sorted(by) for n, by in found.items()}


def expedite_issues(issues: list[dict[str, Any]], outcomes: frozenset[int], repo: str) -> frozenset[int]:
    """The open issues of an expedite outcome: each opportunity of outcomes, and each open issue
    whose sub-issue parent, in this repo, is one"""
    found = set(outcomes)
    for issue in issues:
        parent = issue.get("parent")
        if parent and parent["repository"]["nameWithOwner"].lower() == repo.lower() and parent["number"] in outcomes:
            found.add(issue["number"])
    return frozenset(found)


def latest_stable(tags: list[dict[str, Any]], stable_tag: Callable[[str], bool]) -> tuple[dt.datetime, str] | None:
    stable = []
    for t in tags:
        target = t["target"] or {}
        date = (target.get("tagger") or {}).get("date") or target.get("committedDate")
        if date and stable_tag(t["name"]):
            stable.append((timestamp(date), t["name"]))
    return max(stable) if stable else None


def tag_moment(tag: Any) -> dt.datetime | None:
    """When a tag was created, as tag_date reads it, or None where it reads no time"""
    target = dig(tag, "target")
    if not isinstance(target, dict):
        return None
    tagger = target.get("tagger")
    date = (tagger.get("date") if isinstance(tagger, dict) else None) or target.get("committedDate")
    return moment_or_none(date)


def stable_in_hand(tags: Any, stable_tag: Callable[[str], bool]) -> tuple[dt.datetime, str] | None:
    """latest_stable read without failing: None also where a stable tag's time doesn't read"""
    if not isinstance(tags, list):
        return None
    stable = []
    for tag in tags:
        name = dig(tag, "name")
        if not isinstance(name, str) or not stable_tag(name):
            continue
        moment = tag_moment(tag)
        if moment is None:
            return None
        stable.append((moment, name))
    return max(stable) if stable else None
