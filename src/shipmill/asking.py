"""Spec 150: asking and deciding as operations of spec 143's shape. `decision ask` posts the
needs-decision question and its label, `decision decide` the decided comment of a `notify`
decision and its label, and `triage verdict` the two verdicts pr_gate.py reads an allowance from
(`Triage: **implement**` and `Proposed plan:`). Each composes its record from typed parts, reads
what it names itself (a pull request's head and checks, the zone's level, `veto_hours`), checks
every rule before any write, and returns a `Done` or raises `Refused` with every rule that failed
(S-143-4). `shipmill gh` refuses these records written by hand (`QUESTION_BY_OPERATION`,
`DECIDED_BY_OPERATION`, `VERDICT_BY_OPERATION`) and passes the ones composed here.

The bodies leave out the agent marker: `shipmill gh` appends it to every comment it posts."""

import datetime as dt
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from shipmill import agent_marker, cli_command, marker_text, model, question_family, verdicts
from shipmill.app_gh import ADVISORY
from shipmill.domain.items.allowed_files import files_lines, unslashed
from shipmill.domain.marks.mention import bare_mention
from shipmill.errors import ReleaseError
from shipmill.label_registry import DECIDED, NEEDS_DECISION
from shipmill.model import LOGIN, ItemRef, Kind
from shipmill.operations import Code, Done, Next, Refusal, Written, collect
from shipmill.policy.decide import Level
from shipmill.state import triage

CLOSING = "Reply here with a number or your own answer; shipmill takes this up on the tick after your reply."
PROPOSAL_CLOSING = "@{login} Reply `apply` to apply this verdict as written, or reply with your own."
PLAN_CLOSING = "@{login} Reply `apply` to build it, or reply with your own."
PROPOSAL_START = "Proposed verdict:"
LIMIT = 65_536  # GitHub's longest comment body (S-050-5)
GOAL = re.compile(r"G-[1-9]\d*")
ZONE = re.compile(r"[A-Za-z0-9._+/-]+")  # a zone id as a marker's name key holds one (spec 160)
RECHECK = re.compile(r"[GN]-[1-9]\d*")  # the goal or non-goal a direction-recheck question names (spec 111)


class RelayRefused(StrEnum):
    """Why a relay wasn't counted, which a re-asked question names (needs-decision.md)"""

    FORMAT = "format"
    ZONE = "zone"


class Verdict(StrEnum):
    """The verdicts pr_gate.py reads an allowance from (ALLOWING)"""

    IMPLEMENT = "implement"
    PLAN = "plan"


@dataclass(frozen=True, slots=True)
class Checks:
    """A pull request's checks on its head: how many ran, how many have not finished, how many
    failed (a cancelled check counts as failed)"""

    total: int
    pending: int
    failed: int

    def line(self, head: str) -> str:
        """The question's `CI on` line"""
        if self.total == 0:
            return f"CI on {head[:7]}: no checks ran"
        return f"CI on {head[:7]}: {self.total} check{'s' if self.total != 1 else ''} green"


@dataclass(frozen=True, slots=True)
class Facts:
    """An item as GitHub answers it: whether it is a pull request and open, its body, and a pull
    request's head and checks (None on an issue)"""

    number: int
    kind: Kind  # S-153-2
    open: bool
    body: str
    head: str | None = None
    checks: Checks | None = None


@dataclass(frozen=True, slots=True)
class Row:
    """One comment of an item: its author's login as REST spells it, its author association,
    its body, and its URL; its databaseId, createdAt and updatedAt (its edit time), which bind a
    reading to it (spec 160 section 3), None where the read gave none"""

    login: str
    association: str
    body: str
    url: str
    id: int | None = None
    created_at: str | None = None
    updated_at: str | None = None


class Hub(Protocol):
    """What the operations read and write, each through `shipmill gh`'s path"""

    @property
    def repo(self) -> str:
        """The item's repo, owner/name, that the operations name in `Done.touched`"""
        ...

    def facts(self, number: int) -> Facts: ...

    def rows(self, number: int) -> Sequence[Row]:
        """The item's comments, oldest first"""
        ...

    def bot_login(self) -> str | None:
        """The App's bot login, None when shipmill gh writes as the host"""
        ...

    def agents(self) -> bool:
        """Whether the default branch's config has [agents], so a question names its zone"""
        ...

    def zones(self) -> frozenset[str]:
        """Every zone id a record may name (decision_label.known_zones)"""
        ...

    def level(self, zone: str) -> Level | None:
        """The zone's level on the default branch (decide.levels); None where agents take no part"""
        ...

    def veto_hours(self) -> int:
        """The default branch's [decisions] veto_hours"""
        ...

    def goals(self) -> frozenset[str]:
        """The goal ids the direction lists"""
        ...

    def is_folder(self, path: str) -> bool:
        """Whether path is a folder on the default branch; False where the checkout can't tell"""
        ...

    def vet(self, number: int, pull: bool, body: str) -> list[Refusal]:
        """The leak check shipmill gh would run on body, as LEAK (D-94)"""
        ...

    def comment(self, number: int, pull: bool, body: str) -> model.Commented:
        """Post body on the item on the composed route: the comment as GitHub's answer gives it, its
        URL among it (spec 158 section 11)"""
        ...

    def create_issue(self, title: str, body: str, labels: Sequence[str]) -> model.Created:
        """File an issue with body and labels on the composed route: the issue as GitHub's answer
        gives it, its URL among it"""
        ...

    def add_label(self, number: int, pull: bool, label: str) -> model.Labelled:
        """Add label to the item, creating it in the repo first when it lacks it: the label change"""
        ...


# -- the free-text checks every operation runs (S-150-11) ------------------------------------


def text_refusals(what: str, texts: Iterable[str]) -> list[Refusal]:
    """MENTION and RECORD_MARKER over the caller's texts, each reported once, naming the first
    case: a bare mention outside a code span (D-61), and a line that is a shipmill marker, so the
    text would read as another record (S-150-11)"""
    found: list[Refusal] = []
    given = [text for text in texts if text]
    mention = next((m for m in map(bare_mention, given) if m is not None), None)
    if mention is not None:
        found.append(
            Refusal(
                Code.MENTION,
                f"{what} is refused: its text mentions `@{mention}` bare, which GitHub notifies (D-61); write it in a "
                "code span, `` `@login` ``. The one bare mention the record carries is --to's, which it writes itself",
            )
        )
    marker = next((line for text in given for line in text.splitlines() if marker_text.marker_like(line)), None)
    if marker is not None:
        found.append(
            Refusal(
                Code.RECORD_MARKER,
                f"{what} is refused: a line of its text is a shipmill marker ({marker.strip()[:60]!r}), so it would "
                "read as another record, such as a question, a decided comment, or a wait (S-150-11); the operation "
                "writes every marker its record carries",
            )
        )
    return found


def body_refusals(what: str, body: str, number: int, pull: bool, hub: Hub) -> list[Refusal]:
    """TOO_LONG for a body over GitHub's limit (S-050-5), and the leak check (D-94)"""
    found: list[Refusal] = []
    if len(body) > LIMIT:
        found.append(
            Refusal(
                Code.TOO_LONG,
                f"{what} is refused: the record it would write is {len(body):,} characters, over GitHub's {LIMIT:,} "
                "(S-050-5); shorten the text",
            )
        )
    found.extend(hub.vet(number, pull, body))
    return found


def _bad(what: str, why: str, rule: str = "S-107-8") -> Refusal:
    return Refusal(Code.BAD_ARGUMENTS, f"{what} is refused: {why}", rule=rule)


def _login(what: str, login: str | None, flag: str = "--to") -> Refusal | None:
    if login is None or LOGIN.fullmatch(login.removeprefix("@")) is None:
        return _bad(what, f"{flag} names no GitHub login ({login!r}); give the person the record waits on")
    return None


def _one_line(what: str, name: str, text: str) -> Refusal | None:
    if not text.strip():
        return _bad(what, f"{name} is empty")
    if "\n" in text.strip():
        return _bad(what, f"{name} is more than one line")
    return None


def _zone(what: str, zone: str | None, hub: Hub, required: bool) -> Refusal | None:
    """UNKNOWN_ZONE (D-130): with [agents], a zone that is missing or unknown; a zone given
    without [agents] is BAD_ARGUMENTS, since there are no zones then"""
    agents = hub.agents()
    if not agents:
        if zone is not None and required is False:
            return _bad(what, "--zone is given, and the config has no [agents], so there are no zones (D-130)")
        if required:
            return Refusal(
                Code.UNKNOWN_ZONE,
                f"{what} is refused: a decided comment names its zone, and the config has no [agents], so there are "
                "no zones (spec 030)",
            )
        return None
    known = hub.zones()
    if zone is None or zone not in known:
        found = "names no zone" if zone is None else f"names {zone!r}, no zone id"
        return Refusal(
            Code.UNKNOWN_ZONE,
            f"{what} is refused: it {found}, so a reader can't tell whose decision it is (D-130); give --zone, "
            f"`unknown` when none fits; zone ids: {', '.join(sorted(known))}",
        )
    return None


# -- decision ask ----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AskRequest:
    number: int | None  # the item; None with new
    to: str
    question: str | None = None
    options: tuple[str, ...] = ()
    recommended: int = 1
    zone: str | None = None
    asked_for: tuple[str, ...] = ()
    details: str = ""
    new: str | None = None  # a new issue's title
    labels: tuple[str, ...] = ()  # a new issue's other labels
    recheck: str | None = None  # an id the direction no longer lists (spec 111)
    relay_refused: RelayRefused | None = None
    proposal: str | None = None  # a proposed verdict (autonomy.md, triage = "propose")
    dry_run: bool = False

    @property
    def what(self) -> str:
        return f"shipmill decision ask {self.number if self.number is not None else '--new'}"


def numbered(text: str) -> str | None:
    """The first line of text retro.py's OPTION reads as an option, a numbered line, or None"""
    option = triage.retro_module().OPTION
    return next((line for line in text.splitlines() if option.match(line)), None)


def _ask_arguments(request: AskRequest) -> list[Refusal]:
    what = request.what
    found: list[Refusal | None] = [_login(what, request.to)]
    if (request.number is None) == (request.new is None):
        found.append(_bad(what, "give the item's number or --new with a title, one of them"))
    if request.new is not None and not request.new.strip():
        found.append(_bad(what, "--new's title is empty"))
    if request.labels and request.new is None:
        found.append(_bad(what, "--label goes with --new; a question on an item adds only needs-decision"))
    if request.proposal is not None:
        if request.question is not None or request.options:
            found.append(_bad(what, "--proposal-file takes no --question or --option: the proposal is the question"))
        elif not request.proposal.strip().startswith(PROPOSAL_START):
            found.append(_bad(what, f'a proposal starts `{PROPOSAL_START}` (autonomy.md, triage = "propose")'))
    else:
        found.append(_one_line(what, "--question", request.question or ""))
        if len(request.options) < 2:
            found.append(_bad(what, "a question gives two options or more, the recommended one and another"))
        if not 1 <= request.recommended <= max(len(request.options), 1):
            found.append(_bad(what, f"--recommended {request.recommended} names no option of {len(request.options)}"))
        found.extend(_one_line(what, f"option {n}", option) for n, option in enumerate(request.options, 1))
        if any("(recommended)" in option for option in request.options):
            found.append(_bad(what, "an option carries `(recommended)`, which the command writes: use --recommended"))
    for text, name in ((request.details, "--details-file"), *((line, "--asked-for") for line in request.asked_for)):
        line = numbered(text)
        if line is not None:
            found.append(
                _bad(
                    what,
                    f"a line of {name} reads as an option ({line.strip()[:60]!r}), so `decision answer` and the retro "
                    "would count it among the options; write it without the leading number",
                )
            )
    if request.relay_refused is RelayRefused.ZONE and request.zone is None:
        found.append(_bad(what, "--relay-refused zone names the zone whose reply counts, so it needs --zone"))
    if request.zone is not None and ZONE.fullmatch(request.zone) is None:
        found.append(_bad(what, f"--zone {request.zone!r} is no zone id"))
    if request.recheck is not None and RECHECK.fullmatch(request.recheck) is None:
        found.append(_bad(what, f"--recheck {request.recheck!r} names no goal or non-goal id, G-n or N-n"))
    return [r for r in found if r is not None]


def ask_body(request: AskRequest, facts: Facts | None, agents: bool) -> str:
    """The question as needs-decision.md (Asking) shows it, from its typed parts: its
    needs-decision pair first (spec 160), naming its zone where the config has `[agents]`, the
    login it asks, a pull request's head and the id it rechecks, then a re-ask's relay-refused
    pair"""
    login = request.to.removeprefix("@")
    checked = facts is not None and facts.kind is Kind.PULL and facts.head is not None and facts.checks is not None
    keys: dict[str, object] = {"to": login}
    if agents and request.zone is not None:
        keys["zone"] = request.zone
    if checked and facts is not None:
        keys["head"] = facts.head
    if request.recheck is not None:
        keys["recheck"] = request.recheck
    lines = [question_family.pair(question_family.QUESTION_KIND, **keys)]
    if request.relay_refused is not None:
        lines.append(question_family.pair(question_family.REFUSED_KIND, reason=request.relay_refused.value))
        if request.relay_refused is RelayRefused.FORMAT:
            lines.append("Relay not counted: format")
        else:
            lines.append(f"Relay not counted: zone {request.zone} needs your own reply")
    if request.proposal is not None:
        lines.append(request.proposal.strip())
        if checked and facts is not None and facts.head is not None and facts.checks is not None:
            lines += ["", facts.checks.line(facts.head)]
        lines += ["", PROPOSAL_CLOSING.format(login=login)]
        return "\n".join(lines) + "\n"
    lines.append(f"@{login} Decision needed: {(request.question or '').strip()}")
    if checked and facts is not None and facts.head is not None and facts.checks is not None:
        lines.append(facts.checks.line(facts.head))
    lines += [f"Asked for: {line.strip()}" for line in request.asked_for]
    order = [request.recommended - 1] + [n for n in range(len(request.options)) if n != request.recommended - 1]
    lines.append("")
    for place, index in enumerate(order, 1):
        option = request.options[index].strip()
        if place == 1:  # `<option> (recommended): <why>`, so retro.py reads the option's name (S-055-19)
            name, colon, why = option.partition(": ")
            option = f"{name} (recommended){colon}{why}"
        lines.append(f"{place}. {option}")
    if request.details.strip():
        lines += ["", request.details.strip()]
    lines += ["", CLOSING]
    return "\n".join(lines) + "\n"


def repeat_of(body: str, rows: Sequence[Row], bot: str | None) -> str | None:
    """D-182: the URL of the earlier question on the item that this one asks again, read by
    retro.py's `answered_before` (the same zone, no new ask on an `Asked for:` line, no other
    question between, withdrawn questions left out), whose answer took the recommended option, at
    the same head (none on both, on an issue); None when it asks something new. A question with no
    zone is never a repeat. body is read as `shipmill gh` posts it, marked, so its markers count"""
    rt = triage.retro_module()
    body = agent_marker.marked(body)
    if question_family.zone(body) is None:
        return None
    bots = frozenset() if bot is None else frozenset({bot, bot.removesuffix("[bot]")})
    nodes = [
        {
            "author": {
                "login": row.login.removesuffix("[bot]"),
                "__typename": "Bot" if row.login.endswith("[bot]") else "User",
            },
            "authorAssociation": row.association,
            "body": row.body,
            "url": row.url,
            # spec 160 section 3: the id and edit time a reading binds to, where the read gave them
            **(
                {}
                if row.id is None or row.created_at is None
                else {
                    "databaseId": row.id,
                    "createdAt": row.created_at,
                    "lastEditedAt": None if row.updated_at in (None, row.created_at) else row.updated_at,
                }
            ),
        }
        for row in rows
    ]
    read = rt.readings_of(nodes, bots)
    # the question as the App posts it: its author is the App where one is named (D-62)
    author = (
        {"login": "", "__typename": "User"}
        if bot is None
        else {"login": bot.removesuffix("[bot]"), "__typename": "Bot"}
    )
    asking = {"author": author, "authorAssociation": "OWNER", "body": body}
    comments = [*rt.live(nodes, bots), asking]
    before = rt.answered_before(comments, len(comments) - 1, bots, _Everyone(), read=read)
    if before is None or question_family.head(str(comments[before]["body"])) != question_family.head(body):
        return None
    return str(comments[before].get("url") or "an earlier question")


class _Everyone:
    """Every login: the relay's maintainer is the merge gate's to check, not this refusal's"""

    def __contains__(self, login: object) -> bool:
        return True


def _checks_refusals(what: str, facts: Facts) -> list[Refusal]:
    """CHECKS_PENDING and CHECKS_FAILED (#1028): a question on a pull request waits until every
    check on its head finished, and a failed check is handled before asking"""
    checks = facts.checks
    if facts.kind is not Kind.PULL or checks is None:
        return []
    cli = cli_command()
    if checks.pending:
        return [
            Refusal(
                Code.CHECKS_PENDING,
                f"{what} is refused: {checks.pending} of {checks.total} checks on its head have not finished, and a "
                "question on a pull request waits for its CI (#1028, needs-decision.md, Asking)",
                f"uv run --no-project python <pr-triage>/scripts/pr_gate.py {facts.number} --wait",
            )
        ]
    if checks.failed:
        return [
            Refusal(
                Code.CHECKS_FAILED,
                f"{what} is refused: {checks.failed} of {checks.total} checks on its head failed, and the CI failure "
                "comes first: fix it or hand it back, and ask once the head is green (#1028, github-pr-triage's "
                f"ci-failures.md); `{cli} gh pr checks {facts.number}` names them",
                "follow skills/github-pr-triage/references/ci-failures.md, then ask again",
            )
        ]
    return []


def ask(
    request: AskRequest,
    hub: Hub,
    say: Callable[[str], None],
) -> Done:
    """Post the question and add needs-decision; with --dry-run, print the body it would post.
    A refusal raises `Refused` before any write. A label edit that fails after the question
    posted raises `Written` naming it, so a caller adds the label and never posts again"""
    what = request.what
    arguments = _ask_arguments(request)
    facts = None if request.number is None else hub.facts(request.number)
    agents = hub.agents()
    found: list[Refusal | None] = [*arguments, _zone(what, request.zone, hub, required=False)]
    texts = [request.question or "", *request.options, *request.asked_for, request.details, request.proposal or ""]
    if request.new is not None:
        texts.append(request.new)
    found.extend(text_refusals(what, texts))
    if facts is not None:
        found.extend(_checks_refusals(what, facts))
    if arguments:  # a body can't be composed from them; every other rule is reported with them (S-150-3)
        collect(*found)
    body = ask_body(request, facts, agents)
    if facts is not None and request.proposal is None:
        earlier = repeat_of(body, hub.rows(facts.number), hub.bot_login())
        if earlier is not None:
            found.append(
                Refusal(
                    Code.ASKED_BEFORE,
                    f"{what} is refused: {earlier} asked the same (its zone, and every ask on your `Asked for:` "
                    "lines), "
                    "at the same head, and the maintainer's answer to it took the recommended option, so the merge "
                    "gate reads that answer for this question too and the maintainer would be asked twice (D-182). "
                    "Run pr_gate.py again instead; ask only when it still names a question open",
                    f"uv run --no-project python <pr-triage>/scripts/pr_gate.py {facts.number}",
                )
            )
    number, pull = (0, False) if facts is None else (facts.number, facts.kind is Kind.PULL)
    found.extend(body_refusals(what, body, number, pull, hub))
    collect(*found)
    head = None if facts is None or facts.kind is not Kind.PULL else facts.head
    extra: tuple[tuple[str, object], ...] = (("label_added", not request.dry_run), ("head", head))
    if request.dry_run:
        say(body)
        return Done(None, True, False, (body,), (("label_added", False), ("head", head)), touched=())
    if request.new is not None:
        created = hub.create_issue(request.new.strip(), body, (NEEDS_DECISION, *request.labels))
        say(created.url)  # a new issue: no reader can hold a row of it yet, so it touches no row
        return Done(created.url, False, False, extra=extra, touched=(), wrote=(created,))
    assert facts is not None
    posted = hub.comment(facts.number, facts.kind is Kind.PULL, body)
    url = posted.url
    try:
        labelled = hub.add_label(facts.number, facts.kind is Kind.PULL, NEEDS_DECISION)
    except ReleaseError as exc:
        raise Written(
            f"{what}: the question posted at {url}, and adding {NEEDS_DECISION} failed: {exc}",
            url,
            touched=(ItemRef(hub.repo, facts.number),),
            wrote=(posted,),
        ) from None
    say(url)
    return Done(url, False, False, extra=extra, touched=(ItemRef(hub.repo, facts.number),), wrote=(posted, labelled))


# -- decision decide -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DecideRequest:
    number: int
    to: str
    zone: str
    text: str
    why: str
    not_taken: str
    dry_run: bool = False

    @property
    def what(self) -> str:
        return f"shipmill decision decide {self.number}"


def decided_body(
    zone: str, until: dt.datetime, to: str | None, text: str, why: str, not_taken: str, head: str | None = None
) -> str:
    """The decided comment as needs-decision.md (A decided comment) shows it; `pool take` posts
    its duplicate's close and cluster with it too (D-184). Its decided pair comes first (spec
    160), naming the zone, the veto window's end and, in the zone accepted-spec on a pull
    request, the head (spec 067)"""
    stamp = until.astimezone(dt.UTC).replace(microsecond=0)
    mention = f"@{to.removeprefix('@')} " if to else ""
    keys: dict[str, object] = {"zone": zone, "until": stamp}
    if head is not None:
        keys["head"] = head
    lines = [
        question_family.pair(question_family.DECIDED_KIND, **keys),
        f"{mention}Decided without waiting: {text.strip()}",
    ]
    lines += [
        "",
        f"Why: {why.strip()}",
        f"Not taken: {not_taken.strip()}",
        "",
        f"Reply with a comment starting with `veto` before {stamp.strftime('%Y-%m-%d %H:%M')} UTC to reverse it, "
        "adding what you want instead if you like. A later veto still counts and gets a follow-up.",
    ]
    return "\n".join(lines) + "\n"


_PATHS: dict[Level | None, str] = {
    Level.ACT: "an `act` decision goes on with no comment",
    Level.ASK: "an `ask` decision is asked: `{cli} decision ask {n} --to <login> --zone {zone} ...`",
    Level.NEVER: "a `never` decision is the maintainer's item: assign it and label it `role:maintainer`",
    None: "under [autonomy] observe agents take no part, so nothing is written",
}


def decide(
    request: DecideRequest,
    hub: Hub,
    say: Callable[[str], None],
    now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC),
) -> Done:
    """Post the decided comment and add `decided`; with --dry-run, print the body it would post"""
    what = request.what
    cli = cli_command()
    arguments = [
        _login(what, request.to),
        _one_line(what, "--text", request.text),
        _bad(what, "--why is empty") if not request.why.strip() else None,
        _bad(what, "--not-taken is empty") if not request.not_taken.strip() else None,
    ]
    facts = hub.facts(request.number)
    rows = hub.rows(request.number)
    zone_refused = _zone(what, request.zone, hub, required=True)
    found = [*arguments, zone_refused, *text_refusals(what, (request.text, request.why, request.not_taken))]
    named = next(
        (
            m.group(0)
            for m in map(
                ADVISORY.search, (facts.body, *(r.body for r in rows), request.text, request.why, request.not_taken)
            )
            if m is not None
        ),
        None,
    )
    if named is not None:
        found.append(
            Refusal(
                Code.ADVISORY,
                f"{what} is refused: {facts.number} names {named}, and a decision on a known vulnerability is asked "
                "whatever its zone's level (D-104, spec 030)",
                f'{cli} decision ask {facts.number} --to <login> --zone security --question "<the decision>" '
                '--option "<recommended>" --option "<other>"',
            )
        )
    if zone_refused is None:
        level = hub.level(request.zone)
        if level is not Level.NOTIFY:
            path = _PATHS[level].format(cli=cli, n=facts.number, zone=request.zone)
            found.append(
                Refusal(
                    Code.NOT_NOTIFY,
                    f"{what} is refused: the zone {request.zone} is at `{level or 'observe'}` on the default branch, "
                    "and a decided "
                    f"comment is the `notify` path (spec 030); {path}",
                    next=Next.YOU,
                )
            )
    if any(r is not None for r in arguments):  # every independent rule in one call (S-150-8)
        collect(*found)
    until = now().astimezone(dt.UTC) + dt.timedelta(hours=hub.veto_hours())
    head = facts.head if request.zone == "accepted-spec" and facts.kind is Kind.PULL else None
    body = decided_body(request.zone, until, request.to, request.text, request.why, request.not_taken, head)
    found.extend(body_refusals(what, body, facts.number, facts.kind is Kind.PULL, hub))
    collect(*found)
    stamp = until.strftime("%Y-%m-%dT%H:%M:%SZ")
    if request.dry_run:
        say(body)
        return Done(None, True, False, (body,), (("label_added", False), ("until", stamp), ("head", head)), touched=())
    posted = hub.comment(facts.number, facts.kind is Kind.PULL, body)
    url = posted.url
    try:
        labelled = hub.add_label(facts.number, facts.kind is Kind.PULL, DECIDED)
    except ReleaseError as exc:
        raise Written(
            f"{what}: the decided comment posted at {url}, and adding {DECIDED} failed: {exc}",
            url,
            touched=(ItemRef(hub.repo, facts.number),),
            wrote=(posted,),
        ) from None
    say(url)
    return Done(
        url,
        False,
        False,
        extra=(("label_added", True), ("until", stamp), ("head", head)),
        touched=(ItemRef(hub.repo, facts.number),),
        wrote=(posted, labelled),
    )


# -- triage verdict --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class VerdictRequest:
    number: int
    verdict: Verdict
    plan: str
    files: tuple[str, ...] = ()
    to: str | None = None
    serves: tuple[str, ...] = ()
    waits: bool = False
    when: str | None = None
    dry_run: bool = False

    @property
    def what(self) -> str:
        return f"shipmill triage verdict {self.number} {self.verdict}"


FILES_START = re.compile(r"^\s*(?:[-*+]\s+)?Files:", re.IGNORECASE)


def path_problem(path: str) -> str | None:
    """Why a --files path can't be an allowed file (D-177), or None"""
    if not path.strip():
        return "an empty path"
    if path.startswith("/"):
        return f"{path!r} is absolute"
    if ".." in path.split("/"):
        return f"{path!r} holds `..`"
    if "`" in path:
        return f"{path!r} holds a backtick"
    return None


def verdict_body(request: VerdictRequest, repo: str) -> str:
    """The verdict as comments.md (Implement) or autonomy.md (fix = "propose") shows it; an
    implement verdict opens with its `verdict` pair, the `Triage:` prose under it for people
    (spec 160, S-160-17): the readers read the pair (`verdicts`), never the prose"""
    files = f"- Files: {', '.join(f'`{path}`' for path in request.files)}" if request.files else None
    plan = request.plan.strip()
    if request.verdict is Verdict.IMPLEMENT:
        head = "Triage: **implement**"
        head += f", {request.when.strip()}." if request.when else "."
        if request.serves:
            head += f" Serves: {', '.join(request.serves)}."
        if request.waits:
            head += " Waits on your decision below."
        # a --serves the operation refuses is never posted, so the marker takes the well-formed ones
        goals = tuple(dict.fromkeys(goal for goal in request.serves if GOAL.fullmatch(goal) is not None))
        serves = {"serves": goals} if goals else {}
        lines = [verdicts.pair(repo, "implement", **serves), head, "", plan]
        if files is not None:
            lines.append(files)
        return "\n".join(lines) + "\n"
    login = (request.to or "").removeprefix("@")
    pair = question_family.pair(question_family.QUESTION_KIND, zone="fix", to=login)
    lines = [pair, "Proposed plan:", "", plan]
    if files is not None:
        lines.append(files)
    lines += ["", PLAN_CLOSING.format(login=login)]
    return "\n".join(lines) + "\n"


def verdict(request: VerdictRequest, hub: Hub, say: Callable[[str], None]) -> Done:
    """Post the allowing verdict (and needs-decision for a plan); with --dry-run, print it"""
    what = request.what
    found: list[Refusal | None] = []
    if not request.plan.strip():
        found.append(_bad(what, "the plan file is empty"))
    plan = request.verdict is Verdict.PLAN
    if plan and (request.waits or request.when):
        found.append(_bad(what, "--waits and --when go with implement, not with a proposed plan"))
    if plan:
        found.append(_login(what, request.to))
    elif request.to is not None:
        found.append(_bad(what, "--to goes with plan, whose `apply` waits on that person; implement mentions nobody"))
    if request.when is not None:
        found.append(_one_line(what, "--when", request.when))
    bad_goals = [goal for goal in request.serves if GOAL.fullmatch(goal) is None]
    if request.serves and not bad_goals:
        listed = hub.goals()
        bad_goals = [goal for goal in request.serves if goal not in listed]
    if bad_goals:
        found.append(_bad(what, f"--serves {', '.join(bad_goals)} names no goal the direction lists"))
    problems = [p for p in map(path_problem, request.files) if p is not None]
    if problems:
        found.append(
            Refusal(
                Code.FILES_UNREADABLE,
                f"{what} is refused: --files gives {'; '.join(problems)}, which pr_gate.py can't read as an allowed "
                "file (spec 085, D-177); give each path relative to the repo's root",
            )
        )
    elif bare := unslashed(request.files, hub.is_folder):
        found.append(Refusal(Code.FILES_UNREADABLE, f"{what} is refused: --files: {bare} (S-171-14)", rule="S-171-14"))
    files_line = next((line for line in request.plan.splitlines() if FILES_START.match(line)), None)
    if files_line is not None:
        found.append(
            Refusal(
                Code.RECORD_MARKER,
                f"{what} is refused: a line of the plan file starts `Files:` ({files_line.strip()[:60]!r}); the "
                "operation writes the one `Files:` line from --files, so the allowance has one source (S-150-10)",
                rule="S-150-10",
            )
        )
    found.extend(text_refusals(what, (request.plan, request.when or "")))
    if plan and _login(what, request.to) is not None:
        collect(*found)  # the plan's question names the login it asks, so no body is composed without one
    body = verdict_body(request, hub.repo)
    if request.files and not problems:
        read, why = files_lines(body)
        if why or read is None or tuple(read) != request.files:
            found.append(
                Refusal(
                    Code.FILES_UNREADABLE,
                    f"{what} is refused: pr_gate.py reads the `Files:` line it would write as "
                    f"{why or (list(read) if read is not None else 'no line')}, not as the paths given (D-177)",
                )
            )
    facts = hub.facts(request.number)
    found.extend(body_refusals(what, body, facts.number, facts.kind is Kind.PULL, hub))
    collect(*found)  # every independent rule in one call (S-150-10)
    files = list(request.files)
    if request.dry_run:
        say(body)
        return Done(None, True, False, (body,), (("label_added", False), ("files", files)), touched=())
    posted = hub.comment(facts.number, facts.kind is Kind.PULL, body)
    url = posted.url
    wrote: tuple[model.Change, ...] = (posted,)
    if plan:
        try:
            wrote = (*wrote, hub.add_label(facts.number, facts.kind is Kind.PULL, NEEDS_DECISION))
        except ReleaseError as exc:
            raise Written(
                f"{what}: the proposed plan posted at {url}, and adding {NEEDS_DECISION} failed: {exc}",
                url,
                touched=(ItemRef(hub.repo, facts.number),),
                wrote=wrote,
            ) from None
    say(url)
    return Done(
        url,
        False,
        False,
        extra=(("label_added", plan), ("files", files)),
        touched=(ItemRef(hub.repo, facts.number),),
        wrote=wrote,
    )
