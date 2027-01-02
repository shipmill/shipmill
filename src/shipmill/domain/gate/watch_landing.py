"""Spec 169 slice 18 (S-169-29): the watch's tier 3: the land window's queue (spec 056), and where each
open pull request is placed: waiting on a decision, with a person, in the queue, to merge, or ready for
the landing session. Lifted from `state/watch.py`; `placed`, `pull_rows`
and `shared_rows` are its `intake`, cut so that tier 3 needs no triage read. The comments, the held-on
items' states and the two reply rules `state/triage.py` still holds come in from the caller.
"""

import datetime as dt
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from shipmill.domain.gate.watch_facts import WatchRefused
from shipmill.domain.gate.watch_row import PRS_PARKED, WatchRow, made
from shipmill.domain.gate.watch_tiers import VETOED, skill_fix
from shipmill.domain.grammar import LOGIN, SHA
from shipmill.domain.items import answers
from shipmill.domain.items import item_rules as rules
from shipmill.domain.items.item_rules import HOLD_CLOSED, Comment
from shipmill.domain.items.item_text import GHOST, Ref, fold, ref_of, same_login, trusted
from shipmill.domain.items.label_registry import READY
from shipmill.domain.items.stacked import heads_of, stacked_on
from shipmill.domain.items.window import WindowNow, queued
from shipmill.domain.reference import ItemRef

CONFIG = ".github/shipmill.toml"  # the config a fix names


@dataclass(frozen=True)
class Window:
    """What the watch reads of `shipmill window --json`: open now, the next opening when closed,
    when the spacing allows the next held merge, each in the window's zone, and the last held
    merge and the spacing that time comes from"""

    timezone: str
    open: bool
    opens: dt.datetime | None
    next_merge: dt.datetime  # shown only: past the spacing it is that run's own now (#2089)
    last_held_merge: dt.datetime | None
    spacing_minutes: int

    def due(self, now: dt.datetime) -> bool:
        """Open, and the spacing lets the next held merge through at now, on the caller's clock:
        `queued`, the one window rule (spec 159, S-159-17), holds nothing over the window as
        the watch sees it at now (at)"""
        return not queued(self.at(now), QUEUE_HELD, now)

    def at(self, now: dt.datetime) -> WindowNow:
        """The window at the caller's clock: next_merge the last held merge plus the spacing, or
        now when that has passed, the spacing is 0, or no held merge happened, as
        `land_window.LandWindow.next_merge` gives it; never the printed next_merge, which past the
        spacing is `shipmill window`'s own later now (#2089)"""
        spaced = None if self.last_held_merge is None or self.spacing_minutes == 0 else self.last_held_merge
        merge = now if spaced is None else max(now, spaced + dt.timedelta(minutes=self.spacing_minutes))
        return WindowNow(self.timezone, self.open, self.opens, merge)


# what holds a queued pull request in the watch's queue: it carries queued_label, so queued
# reads it held, whichever label the config names
QUEUE_HELD = ("queued_label",)


def parse_window(text: str) -> Window | None:
    """`shipmill window --json`'s object, None for `configured: false`; anything else it prints
    stops the watch"""
    what = "shipmill window --json"
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise WatchRefused(f"{what} printed no JSON: {exc}") from None
    if not isinstance(data, dict) or not isinstance(data.get("configured"), bool):
        raise WatchRefused(f"{what} printed {text[:200]!r}, not a window")
    if not data["configured"]:
        return None
    if not isinstance(data.get("open"), bool) or not isinstance(data.get("timezone"), str):
        raise WatchRefused(f"{what} printed {text[:200]!r}, without open or timezone")

    def moment(key: str, missing: bool) -> dt.datetime | None:
        found = data.get(key)
        if found is None and missing:
            return None
        try:
            when = dt.datetime.fromisoformat(found) if isinstance(found, str) else None
        except ValueError:
            when = None
        if when is None or when.tzinfo is None:
            raise WatchRefused(f"{what} printed {key} {found!r}, not a time with a zone")
        return when

    next_merge = moment("next_merge", False)
    assert next_merge is not None  # moment() refuses a missing one
    for key in ("spacing_minutes", "last_held_merge"):
        if key not in data:
            raise WatchRefused(f"{what} printed no {key}: {text[:200]!r}")
    spacing = data["spacing_minutes"]
    if not isinstance(spacing, int) or isinstance(spacing, bool) or spacing < 0:
        raise WatchRefused(f"{what} printed spacing_minutes {spacing!r}, not a whole number of minutes")
    opens, last = moment("opens", True), moment("last_held_merge", True)
    return Window(data["timezone"], data["open"], opens, next_merge, last, spacing)


@dataclass(frozen=True)
class Queued:
    """A pull request carrying queued_label: its title, and when the label was last added"""

    number: int
    title: str
    since: dt.datetime


@dataclass(frozen=True)
class Queue:
    """The land window's queue (spec 056): the window, now, and the open pull requests carrying
    its queued_label, by number"""

    window: Window
    now: dt.datetime
    entries: dict[int, Queued]


def utc_stamp(moment: dt.datetime) -> str:
    return moment.astimezone(dt.UTC).strftime("%Y-%m-%d %H:%M UTC")


def land_rows(queue: Queue, numbers: Sequence[int], repo: str) -> list[WatchRow]:
    """S-056-9, S-056-10: the queued pull requests, oldest first by when queued_label was last
    added; while the window is open and next_merge is now or earlier, the oldest is LAND_DUE (an
    action, the landing session's), and each other one LAND_QUEUED, report only, with why it waits.
    Whether next_merge has come is judged by Window.due on the watch's clock, never by next_merge
    itself: `shipmill window` runs after the watch took now and, past the spacing, prints its own
    later now as next_merge, which stays for the spacing reason only (#2089)"""
    entries = sorted((queue.entries[n] for n in numbers), key=lambda e: (e.since, e.number))
    window = queue.window
    due = window.due(queue.now)
    rows = []
    for i, entry in enumerate(entries):
        since = f"queued since {utc_stamp(entry.since)}"
        if due and i == 0:
            detail = f"{entry.title}: the land window is open; {since}"
            rows.append(made("LAND_DUE", f"#{entry.number}", detail, skill_fix("github-pr-triage", repo)))
            continue
        if due:
            why = f"behind #{entries[0].number}"
        elif window.open:
            why = f"spacing: the next held merge after {window.next_merge:%H:%M} {window.timezone}"
        elif window.opens is None:
            why = "the land window is closed and doesn't open within a week"
        else:
            why = f"the land window opens {window.opens:%Y-%m-%d %H:%M} {window.timezone}"
        rows.append(made("LAND_QUEUED", f"#{entry.number}", f"{entry.title}: {why}; {since}"))
    return rows


# -- the open pull requests -------------------------------------------------------------------

ASKED = (
    rules.DECISION_LABEL,
    rules.DECIDED_LABEL,
)  # tier 4's items; tier 3 reads these pull requests' comments


def asked(item: dict[str, Any]) -> bool:
    """An open pull request labelled needs-decision or decided, as gh pr list prints it"""
    return any(label["name"] in ASKED for label in item["labels"])


Comments = list[Comment]  # oldest first
type Waits = Callable[[Sequence[Comment], str | None], bool]
"""Whether a needs-decision item still waits for its answer: the triage read's `waits_on_decision`"""

HoldStates = Callable[[set[Ref]], dict[Ref, str]]  # each held-on item's state, as triage_state.py's ref_state reads it

type Unreviewed = Callable[[int], bool]
"""#2857: whether the merge gate reads open pull request N UNREVIEWED (an agent's code pull request no
review record naming a writer covers at its head), as the caller reads it with the gate's own check"""


def none_unreviewed(number: int) -> bool:
    """`placed`'s default: no pull request read UNREVIEWED, so a caller that asks nothing places as before"""
    return False


def head_sha(pr: dict[str, Any]) -> str:
    """An open pull request's headRefOid, 40 lowercase hex characters, or refused (#546)"""
    sha = pr.get("headRefOid")
    if not isinstance(sha, str) or SHA.fullmatch(sha) is None:
        raise WatchRefused(f"gh pr list printed #{pr['number']} with headRefOid {sha!r}, not a commit SHA")
    return sha


def pr_people(pr: dict[str, Any]) -> list[str]:
    """#853: whom an open pull request waits on as a person's item, as @login: its assignees
    when it is labelled human or role:<name> (triage_state.py's rule, compared
    case-insensitively); empty for one without the label, or with it and no assignee yet, which
    stays a session's to assign. Its assignees are read only then, as gh pr list prints them,
    objects with a login; anything else is refused"""
    if not rules.item_roles({"labels": {"nodes": pr["labels"]}}):
        return []
    found = pr.get("assignees")
    logins = isinstance(found, list) and all(
        isinstance(a, dict) and isinstance(a.get("login"), str) and LOGIN.fullmatch(a["login"]) for a in found
    )
    if not isinstance(found, list) or not logins:
        raise WatchRefused(f"gh pr list printed #{pr['number']}'s assignees as something other than a list of logins")
    return [f"@{a['login']}" for a in found]


def pr_author(pr: dict[str, Any]) -> str:
    """An open pull request's author as REST and --bot-login spell it: gh prints an App's login
    as app/<slug> (is_bot true), its REST login is <slug>[bot]; a deleted account's is ghost.
    Anything but an object with a string login is refused"""
    author = pr.get("author")
    if author is None:
        return GHOST
    if not isinstance(author, dict) or not isinstance(author.get("login"), str):
        raise WatchRefused(f"gh pr list printed #{pr['number']}'s author as something other than a login")
    login = author["login"]
    if login.startswith("app/"):
        return f"{login[len('app/') :]}[bot]"
    return f"{login}[bot]" if author.get("is_bot") is True and not login.endswith("[bot]") else login


def own_draft(pr: dict[str, Any], bot_login: str | None) -> bool:
    """D-67 (#914): an open draft the --bot-login authored, which a gate session resumes once
    nothing on it is open; a person's draft, or any draft without --bot-login, is its author's.
    The author is read only for a draft"""
    return bot_login is not None and pr["isDraft"] is True and same_login(pr_author(pr), bot_login)


def depends_holds(prs: Sequence[dict[str, Any]], repo: str, states_of: HoldStates) -> dict[int, list[str]]:
    """S-160-23: each pull request that depends on an item still open (its `depends`, listed_prs':
    its reading's depends= and its waits-on pairs), with those items as owner/repo#N, sorted; the
    states read once for every pull request, only when one names an item. One whose state can't
    be read holds, so a failed read never hands it to land"""
    named: dict[int, set[Ref]] = {}
    for pr in prs:
        folded: dict[Ref, Ref] = {}
        for ref in (ref_of(ItemRef.parse(r)) for r in pr["depends"]):
            folded.setdefault(fold(ref), ref)  # one spelling per item, the first, case ignored
        if folded:
            named[int(pr["number"])] = set(folded.values())
    if not named:
        return {}
    wanted = set().union(*named.values())
    states = states_of(wanted)
    found = {}
    for number, refs in named.items():
        still = sorted(r for r in refs if states.get(r) not in HOLD_CLOSED)
        if still:
            found[number] = [f"{o}/{n}#{k}" for o, n, k in still]
    return found


def answered_first(numbers: list[int], answers: dict[int, dt.datetime | None]) -> list[int]:
    """S-122-4: PRS_OPEN's order: first the answered needs-decision pull requests, oldest reply
    first, then the rest in their order; one whose read gave no reply time has nothing to order
    by and stays with the rest (every read of GitHub's gives one)"""
    timed = sorted((at, n) for n in numbers if (at := answers.get(n)) is not None)
    first = [n for _, n in timed]
    return first + [n for n in numbers if n not in first]


def open_hold(
    comments: Comments, repo: str, number: int, states_of: HoldStates, *, bot_login: str | None
) -> str | None:
    """The first item a hold comment on an agent's draft (#number) names that is still open,
    as owner/repo#N, triage_state.py's hold_refs rule (a waits-on pair without turn, S-160-23;
    never prose, and never the draft itself), its states read only when one is named; None when
    every one is closed or merged, or none is named. Only a comment by an OWNER, MEMBER, or
    COLLABORATOR or the bot_login holds (D-16, #2534): an outsider's comment never keeps a draft
    from resuming. One whose state can't be read holds, so a failed read never resumes a draft"""
    owner, _, name = repo.partition("/")
    nodes = [{"body": c.body} for c in comments if trusted(c.login, c.association, bot_login)]
    # the bodies alone, each already a trusted author's: a waits-on pair holds, and no reading binds
    refs = set(rules.hold_refs({"number": number, "comments": {"nodes": nodes}}, (owner, name), None))
    if not refs:
        return None
    states = states_of(refs)
    still = sorted(r for r in refs if states.get(r) not in HOLD_CLOSED)
    return None if not still else f"{still[0][0]}/{still[0][1]}#{still[0][2]}"


def reply_time(comments: Comments, bot_login: str | None) -> dt.datetime | None:
    """S-122-4: the time of the first answer that counts to a needs-decision item's open
    question (`answers.replies`), from the comments NEEDS_DECISION already read; None when it has none of its
    own or its read gave no time"""
    comments = rules.live(comments, bot_login)  # D-182: a withdrawn question is no question
    said = rules.turns(comments, bot_login)
    asked = answers.open_question(said, bot_login)
    given = () if asked is None else answers.replies(said, asked + 1, said[asked].id)
    first = next((reply for reply in given if reply.counts), None)
    return None if first is None else comments[first.at].at


def land_fix(land: str | None, repo: str) -> str | None:
    """PRS_OPEN's fix by the effective [autonomy] land level, as `shipmill status` words it
    (S-040-11): without [agents] no gate lands them; under observe no session does; under
    propose a session reviews them and a person merges the ones labelled shipmill-ready; under
    act the gate lands them, so there is nothing to clear"""
    by_hand = f"or land them by hand: {skill_fix('github-pr-triage', repo)}"
    if land is None:
        return f"add [agents] to {CONFIG} for a gate to land them, {by_hand}"
    if land == "observe":
        return f'set land = "propose" or "act" in [autonomy], {by_hand}'
    if land == "propose":
        merge = f"merge each pull request labelled {READY} once you have read it"
        return f'{merge}, or set land = "act" in [autonomy] in {CONFIG}'
    return None


@dataclass(frozen=True, slots=True)
class Placed:
    """Where `placed` puts each open pull request, by number, in the order gh pr list gave them"""

    ready: tuple[tuple[int, str], ...]  # with its head: PRS_OPEN's
    answers: dict[int, dt.datetime | None]  # S-122-4: the answered needs-decision ones, by reply time
    queued: tuple[int, ...]  # spec 056: in the land window's queue, out of PRS_OPEN
    parked: tuple[tuple[int, list[str]], ...]  # #853: a person's, with whom it waits on
    to_merge: tuple[int, ...]  # S-061-11: under land = "propose", labelled shipmill-ready
    waits: tuple[tuple[int, list[str]], ...]  # S-160-23: held by a dependency on an open item
    drafts: tuple[int, ...]  # D-67: the App's own drafts with nothing open on them (#914)
    held: tuple[tuple[int, str], ...]  # and the ones still held, with what holds each
    waiting: tuple[int, ...]  # on a decision
    vetoed: tuple[int, ...]
    untrusted: tuple[int, ...]


def placed(
    repo: str,
    prs: Sequence[dict[str, Any]],
    comments_of: Callable[[int], Comments],
    *,
    states_of: HoldStates,
    waits_on: Waits,
    bot_login: str | None = None,
    trusted_only: bool = False,
    land: str | None = None,
    queue: Queue | None = None,
    maintainers: answers.Maintainers = None,
    unreviewed: Unreviewed = none_unreviewed,
    default: str | None = None,
) -> Placed:
    """The one place of each open pull request (number, isDraft, isCrossRepository, labels, headRefOid, assignees,
    author, depends, and baseRefName and headRefName where the read gave them): UNTRUSTED (with trusted_only, a head
    in a fork), else waiting on a decision (labelled, no reply, and no trusted comment after its question that no
    reading covers yet, which a session reads first, S-160-13; its comments are read only then), else VETOED
    (labelled decided with an unanswered trusted veto, a relayed one naming one of maintainers too, D-103; its
    comments are read only then), else a draft the bot_login authored (D-67, #914; its author and comments are read
    only for a draft), free or held while a hold comment names an item still open (states_of) or its question waits
    too, else nowhere when a person's draft, else waiting on an open item it depends on (S-160-23), else parked with
    a person (pr_people, #853), else to merge when land is propose and it is labelled shipmill-ready, in the land
    window's queue or not (S-061-11, #3417), and the merge gate wouldn't read it UNREVIEWED (unreviewed, asked only
    then, #2857: its merge would be refused, so a session reviews it first), save one stacked on another open pull
    request of the repo (`stacked.stacked_on`, default GitHub's default branch, #4035), which waits on it instead,
    else in that queue, else ready, with its reply's time when its question was answered, from the comments already
    read (S-122-4)"""
    untrusted: list[int] = []
    waiting: list[int] = []
    vetoed: list[int] = []
    drafts: list[int] = []
    held: list[tuple[int, str]] = []
    waits: list[tuple[int, list[str]]] = []
    parked: list[tuple[int, list[str]]] = []
    to_merge: list[int] = []
    in_queue: list[int] = []
    ready: list[tuple[int, str]] = []
    replied: dict[int, dt.datetime | None] = {}
    linked = depends_holds([p for p in prs if not (trusted_only and p["isCrossRepository"])], repo, states_of)
    heads = heads_of(((int(p["number"]), p.get("headRefName"), p["isCrossRepository"] is True) for p in prs), default)
    for pr in prs:
        number = int(pr["number"])
        labels = {label["name"] for label in pr["labels"]}
        mine = own_draft(pr, bot_login)
        if trusted_only and pr["isCrossRepository"]:
            untrusted.append(number)
        elif (
            rules.DECISION_LABEL in labels
            and waits_on(asked_in := comments_of(number), bot_login)
            and not rules.unread_reply(asked_in, bot_login)
        ):
            waiting.append(number)
            if mine:
                held.append((number, "question"))
        elif rules.DECIDED_LABEL in labels and rules.vetoed(comments_of(number), bot_login, maintainers) is not None:
            vetoed.append(number)
        elif mine:
            hold = (
                linked[number][0]
                if number in linked
                else open_hold(comments_of(number), repo, number, states_of, bot_login=bot_login)
            )
            if hold is None:
                drafts.append(number)
            else:
                held.append((number, hold))
        elif pr["isDraft"]:
            continue  # a person's draft is theirs until marked ready: it starts no session (D-67)
        elif number in linked:
            waits.append((number, linked[number]))  # spec 041: never handed to land while it waits
        elif people := pr_people(pr):
            parked.append((number, people))
        elif land == "propose" and READY in labels and not unreviewed(number):
            on = stacked_on(number, pr.get("baseRefName"), heads)
            if on is not None:  # #4035: its merge would land it in that pull request's branch (D-96)
                waits.append((number, [f"{repo}#{on}"]))
            else:
                to_merge.append(number)  # S-061-11: a person's merge, in the land window's queue or not (#3417)
        elif queue is not None and number in queue.entries:
            in_queue.append(number)
        else:
            ready.append((number, head_sha(pr)))
            if rules.DECISION_LABEL in labels:  # S-122-4: its question has a reply, so it is not waiting
                replied[number] = reply_time(asked_in, bot_login)
    return Placed(
        tuple(ready),
        replied,
        tuple(in_queue),
        tuple(parked),
        tuple(to_merge),
        tuple(waits),
        tuple(drafts),
        tuple(held),
        tuple(waiting),
        tuple(vetoed),
        tuple(untrusted),
    )


def pull_rows(repo: str, found: Placed, land: str | None, queue: Queue | None) -> list[WatchRow]:
    """The rows of the pull requests alone: the queue's (land_rows), PRS_OPEN, the answered ones
    first (answered_first), its fix by land (land_fix), PRS_PARKED, report only, for those with a
    person, to merge or waiting on an open item, and AGENT_DRAFT and AGENT_DRAFT_HELD. land is the
    effective [autonomy] land level, None without [agents]"""
    rows: list[WatchRow] = []
    if queue is not None and found.queued:
        rows += land_rows(queue, found.queued, repo)
    if found.ready:
        order = tuple(answered_first([n for n, _ in found.ready], found.answers))
        listed = " ".join(f"#{n}" for n in order)
        rows.append(made("PRS_OPEN", repo, listed, land_fix(land, repo), tuple(sorted(found.ready)), named=order))
    people = tuple((n, tuple(who)) for n, who in sorted(found.parked))
    to_merge = tuple(sorted(found.to_merge))
    waits = tuple((n, tuple(on)) for n, on in sorted(found.waits))
    parts = []
    if people:
        parts.append("WITH_PERSON " + " ".join(f"#{n} ({' '.join(who)})" for n, who in people))
    if to_merge:
        parts.append("TO_MERGE " + " ".join(f"#{n}" for n in to_merge))
    if waits:
        parts.append("WAITS_ON " + " ".join(f"#{n} ({' '.join(on)})" for n, on in waits))
    if parts:
        rows.append(made(PRS_PARKED, repo, "; ".join(parts), people=people, to_merge=to_merge, waits=waits))
    if found.drafts:
        fix = f"mark each ready, then land it: {skill_fix('github-pr-triage', repo)}"
        drafts = tuple(sorted(found.drafts))
        rows.append(made("AGENT_DRAFT", repo, " ".join(f"#{n}" for n in drafts), fix, named=drafts))
    if found.held:
        held = sorted(found.held)
        said = " ".join(f"#{n} ({why})" for n, why in held)
        rows.append(made("AGENT_DRAFT_HELD", repo, said, named=tuple(n for n, _ in held)))
    return rows


def shared_rows(repo: str, vetoed: Sequence[int], waiting: Sequence[int], untrusted: Sequence[int]) -> list[WatchRow]:
    """The rows issues and pull requests share: VETOED, an agent's (spec 030), NEEDS_DECISION, and
    UNTRUSTED, which no unattended session starts on (D-16)"""
    rows: list[WatchRow] = []
    if vetoed:
        vetoes = tuple(sorted(set(vetoed)))
        named = " ".join(f"#{n}" for n in vetoes)
        take_up = f"take up each veto (needs-decision.md): {skill_fix('github-issue-triage', repo)}"
        rows.append(made(VETOED, repo, named, take_up, named=vetoes))
    if waiting:
        asked = tuple(sorted(set(waiting)))
        named = " ".join(f"#{n}" for n in asked)
        fix = f"answer the needs-decision question on {repo} {named}"
        rows.append(made("NEEDS_DECISION", repo, named, fix, named=asked))
    if untrusted:
        review = (
            f"review them in an interactive session: {skill_fix('github-issue-triage', repo)} for issues,"
            f" {skill_fix('github-pr-triage', repo)} for pull requests"
        )
        outsiders = tuple(sorted(set(untrusted)))
        rows.append(made("UNTRUSTED", repo, " ".join(f"#{n}" for n in outsiders), review, named=outsiders))
    return rows
