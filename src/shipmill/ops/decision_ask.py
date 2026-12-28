"""`decision ask`: a needs-decision question composed from its parts, posted on an item or as a new
issue, with the `needs-decision` label"""

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from shipmill import cli_command
from shipmill.domain.grammar import GOAL_ID, NON_GOAL_ID, OPTION, OPTION_NAMED, RECOMMENDED
from shipmill.domain.items import answers, item_rules
from shipmill.domain.items.head_hub import Heads, PullHead
from shipmill.domain.items.hub import Issues
from shipmill.domain.items.item_text import same_login
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import NEEDS_DECISION
from shipmill.domain.items.label_registry import REGISTRY
from shipmill.domain.items.thread import Post, Thread
from shipmill.domain.marks import question_family
from shipmill.domain.marks.agent_marker import carries
from shipmill.ops.composed import (
    RecordHub,
    RepoLabels,
    bad,
    by_person,
    in_words,
    login,
    nobody,
    standing,
    unknown_zone,
    unsendable,
    write,
)
from shipmill.ops.decision_answer import Asked, asked
from shipmill.ops.done import NOTHING
from shipmill.ops.effect import Effect, Recorded, Writes
from shipmill.ops.refusal import Code, Refusal, collect
from shipmill.ops.relay import one_line

NAME = "decision ask"
CLOSING = "Reply here with a number or your own answer; shipmill takes this up on the tick after your reply."
PROPOSAL_CLOSING = "@{login} Reply `apply` to apply this verdict as written, or reply with your own."
PROPOSAL_START = "Proposed verdict:"
CHECKS_START = dt.timedelta(minutes=5)  # GitHub registers a push's checks well within it (#3693)


class AskHub(RecordHub, Issues, Protocol):
    """What a question is posted, or filed as an issue, through"""


class RelayRefused(StrEnum):
    """Why the relay before a question asked again wasn't counted"""

    FORMAT = "format"
    ZONE = "zone"


@dataclass(frozen=True, slots=True, kw_only=True)
class Ask:
    """A question on the item `number`, or, with `new`, a title, one filed as an issue with `labels`
    beside its own. `proposal`, a proposed verdict, stands in the place of a question and its options"""

    to: str
    number: int | None = None
    new: str | None = None
    labels: tuple[str, ...] = ()
    question: str | None = None
    options: tuple[str, ...] = ()
    recommended: int = 1
    zone: str | None = None
    asked_for: tuple[str, ...] = ()
    details: str = ""
    proposal: str | None = None
    recheck: str | None = None
    relay_refused: RelayRefused | None = None
    dry_run: bool = False

    @property
    def texts(self) -> tuple[str, ...]:
        given = (self.new, self.question, *self.options, *self.asked_for, self.details, self.proposal)
        return tuple(text for text in given if text)


@dataclass(frozen=True, slots=True, kw_only=True)
class AskRecorded(Recorded):
    """The question as posted; `head` is the pull request's head it names"""

    label_added: bool
    head: str | None


def ask(
    hub: AskHub,
    labels: RepoLabels,
    heads: Heads,
    maintainers: frozenset[str],
    given: Ask,
    *,
    zoned: bool,
    runs_ci: Callable[[], bool],
    now: dt.datetime,
) -> Effect[AskRecorded]:
    """Post the question and add its label, or file it. `zoned` says the config has `[agents]`, so a
    question names its zone; `runs_ci`, whether the repo runs CI on pull requests. Run again, it finds
    the question it posted and adds the label that is left"""
    broken = [*arguments(given), *_zone(given.zone, zoned)]
    thread = None if given.number is None else hub.thread(given.number)
    pull = heads.pull_head(thread.ref.number) if thread is not None and thread.kind is Kind.PULL else None
    waits = None if thread is None else _waiting(thread, maintainers)
    found = [*broken, *in_words(given.texts), *_labels(given.labels, labels)]
    if thread is not None and pull is not None:
        found += _checks(thread.ref.number, pull)
    if broken:  # no body can be composed from them
        found += _unstarted(thread, pull, heads, runs_ci, now)
        collect(*found, *([] if thread is None or waits is None else [_open(thread, waits, given, pull)]))
    body = ask_body(given, pull, zoned=zoned)
    posted = None if thread is None or waits is None else standing(thread, body)
    if thread is not None and posted is None:
        found += _unstarted(thread, pull, heads, runs_ci, now)
        found += _repeated(thread, body, given) if waits is None else [_open(thread, waits, given, pull)]
    collect(*found, *([] if posted is not None else unsendable(hub, body)))
    head = None if pull is None else pull.sha
    ref = None if thread is None else thread.ref
    if given.dry_run:
        lines = (body,) if posted is None else (f"already posted: {posted.url}",)
        shown = AskRecorded(
            NAME,
            item=ref,
            comment=None,
            dry_run=True,
            already=posted is not None,
            lines=lines,
            label_added=False,
            head=head,
        )
        return Effect(shown, NOTHING)
    if thread is None:
        return _filed(hub, labels, given, body)
    url, done = write(hub, labels, thread, body, posted, NEEDS_DECISION)
    adds = NEEDS_DECISION not in thread.labels
    made = AskRecorded(NAME, item=ref, comment=url, already=posted is not None, label_added=adds, head=head)
    return Effect(made, done)


def _filed(hub: AskHub, labels: RepoLabels, given: Ask, body: str) -> Effect[AskRecorded]:
    names = (NEEDS_DECISION, *given.labels)
    for name in names:
        if not labels.has_label(name):
            labels.ensure_label(name)
    with Writes() as writes:
        made = writes.made(hub.create_issue((given.new or "").strip(), body, names))
    return Effect(AskRecorded(NAME, item=made.ref, comment=made.url, label_added=True, head=None), writes.done)


# -- what a question may say ---------------------------------------------------------------------


def arguments(given: Ask) -> list[Refusal]:
    """Every rule the arguments break by themselves"""
    found = [nobody(given.to)]
    if (given.number is None) == (given.new is None):
        found.append(bad("give the item's number or --new with a title, one of them"))
    if given.new is not None and not given.new.strip():
        found.append(bad("--new's title is empty"))
    if given.labels and given.new is None:
        found.append(bad("--label goes with --new; a question on an item adds needs-decision alone"))
    if given.proposal is None:
        found += _question(given)
    elif given.question is not None or given.options:
        found.append(bad("--proposal-file takes no --question and no --option: the proposal is the question"))
    elif not given.proposal.strip().startswith(PROPOSAL_START):
        found.append(bad(f"a proposal starts with `{PROPOSAL_START}`"))
    for flag, text in (("--details-file", given.details), *(("--asked-for", line) for line in given.asked_for)):
        listed = next((line for line in text.splitlines() if OPTION.match(line)), None)
        if listed is not None:
            said = f"a line of {flag} reads as an option of the question ({listed.strip()[:60]!r})"
            found.append(bad(f"{said}; write it without the leading number"))
    if given.relay_refused is RelayRefused.ZONE and given.zone is None:
        found.append(bad("--relay-refused zone names the zone whose reply counts, so it needs --zone"))
    if given.recheck is not None and not any(id_.fullmatch(given.recheck) for id_ in (GOAL_ID, NON_GOAL_ID)):
        found.append(bad(f"--recheck {given.recheck!r} is no goal's or non-goal's id, G-n or N-n"))
    return [refusal for refusal in found if refusal is not None]


def _question(given: Ask) -> list[Refusal | None]:
    options, first = given.options, given.recommended
    found = [one_line(NAME, "question", given.question or "", "S-107-8")]
    if len(options) < 2:
        found.append(bad("a question gives two options or more, the recommended one and another"))
    if not 1 <= first <= max(len(options), 1):
        found.append(bad(f"--recommended {first} names no option of {len(options)}"))
    found += [one_line(NAME, f"option {n}", option, "S-107-8") for n, option in enumerate(options, 1)]
    if any(RECOMMENDED.strip() in option for option in options):
        found.append(bad("an option says `(recommended)`, which the command writes; use --recommended"))
    cited = next((named[0] for text in given.texts if (named := OPTION_NAMED.search(text)) is not None), None)
    if cited is not None and first != 1:
        said = f"the text says `{cited}`, and the question lists the recommended option first, so the numbers move"
        found.append(bad(f"{said}; give the recommended option first, or name the option by its words", "S-055-19"))
    return found


def _zone(zone: str | None, zoned: bool) -> list[Refusal]:
    if zoned:
        unknown = unknown_zone(zone)
        return [] if unknown is None else [unknown]
    return [] if zone is None else [bad("--zone is given, and the config has no [agents], so there are no zones")]


def _labels(names: tuple[str, ...], labels: RepoLabels) -> list[Refusal]:
    """The refusal of a label the repo lacks and shipmill has no record of, so can't make"""
    lacking = [name for name in names if REGISTRY.covering(name) is None and not labels.has_label(name)]
    return [bad(f"--label names a label the repo doesn't have: {', '.join(lacking)}")] if lacking else []


# -- when a question may be asked ----------------------------------------------------------------


def _checks(number: int, pull: PullHead) -> list[Refusal]:
    """A question on a pull request waits until every check on its head finished, and a failed check is
    handled before it"""
    checks = pull.checks
    if checks.pending:
        said = f"{checks.pending} of {checks.total} checks on #{number}'s head have not finished; ask once they have"
        return [Refusal(Code.CHECKS_PENDING, said, f"{cli_command()} script pr-gate {number} --wait")]
    if checks.failed:
        said = f"{checks.failed} of {checks.total} checks on #{number}'s head failed: fix it or hand it back first"
        fix = "follow skills/github-pr-triage/references/ci-failures.md, then ask again"
        return [Refusal(Code.CHECKS_FAILED, f"{said}; `{cli_command()} gh pr checks {number}` names them", fix)]
    return []


def _unstarted(
    thread: Thread | None, pull: PullHead | None, heads: Heads, runs_ci: Callable[[], bool], now: dt.datetime
) -> list[Refusal]:
    """A head with no check, where CI runs on pull requests, may be one whose checks GitHub hasn't registered
    yet. Once the pull request stood unchanged for `CHECKS_START`, none is coming: a path filter or a conflict"""
    if thread is None or pull is None or pull.checks.total or not runs_ci():
        return []
    number = thread.ref.number
    until = heads.pull_updated(number) + CHECKS_START
    if now >= until:
        return []
    said = (
        f"no check has started on #{number}'s head yet, and CI runs on pull requests here; ask once they have finished,"
        f" or, if none starts, after {until:%Y-%m-%dT%H:%M:%SZ}"
    )
    return [Refusal(Code.CHECKS_PENDING, said, f"{cli_command()} script pr-gate {number} --wait")]


def _waiting(thread: Thread, maintainers: frozenset[str]) -> Asked | None:
    """The item's newest question while it waits: nobody trusted wrote after it, and no relay that isn't
    counted as its answer, after which it is asked again"""
    found = asked(thread, maintainers)
    if found is None or found.settled:
        return None
    replied = any(by_person(thread, post) or _our_relay(thread, post) for post in found.after)
    return None if replied else found


def _our_relay(thread: Thread, post: Post) -> bool:
    """Whether shipmill itself wrote the relay: a relay's marker in anyone else's comment takes nothing up"""
    ours = same_login(post.author.login, thread.viewer) and carries(post.body)
    return ours and question_family.is_relay(post.body)


def _open(thread: Thread, waits: Asked, given: Ask, pull: PullHead | None) -> Refusal:
    """The refusal of a question over an open one. A session nobody attends goes on by its `fix`, which holds
    the comment that takes the open question back, word for word"""
    number, who, now = thread.ref.number, login(given.to), "" if pull is None else pull.sha
    was = question_family.head(waits.post.body) or ""
    moved = bool(now) and was != now
    since = f", asked at {was[:7] or 'no head'} while the head is now {now[:7]}," if moved else ""
    said = (
        f"#{number}'s question {waits.post.id} ({waits.post.url}){since} is still open, and another would email"
        f" `@{who}` again; leave the item until the reply, or take that question back first"
    )
    why = f"Asked again at {now[:7]}, since the head moved" if moved else "Asked again in other words"
    fix = (
        f"an answer given in the session: `{cli_command()} decision answer {number} <option> --by {who}`. To ask"
        f" anew, post this comment with `{cli_command()} gh issue comment {number} --body-file <file>`, then run the"
        f" same `decision ask` again:\n\n{question_family.pair(question_family.WITHDRAWN_KIND)}\n{why}"
    )
    return Refusal(Code.OPEN_QUESTION, said, fix, rule="S-171-30")


def _repeated(thread: Thread, body: str, given: Ask) -> list[Refusal]:
    """The refusal of a question that an earlier one's answer settles already, at the same head (D-182)"""
    if given.proposal is not None:
        return []
    after = thread.as_posted(body)
    turns = item_rules.remark_turns(after.remarks(), after.viewer)
    kept = answers.standing(turns)
    said, last = [turns[i] for i in kept], len(kept) - 1
    earlier = answers.before(said, last)
    if earlier is None or not answers.settled(said, last):
        return []
    number, url = thread.ref.number, after.posts[kept[earlier[0]]].url
    why = (
        f"{url} asked the same, and the maintainer took its recommended option; the merge gate reads that answer for"
        " this question too. Run the gate again, and ask only when it still names a question open"
    )
    return [Refusal(Code.ASKED_BEFORE, why, f"{cli_command()} script pr-gate {number}")]


# -- the text ------------------------------------------------------------------------------------


def ask_body(given: Ask, pull: PullHead | None = None, *, zoned: bool = True) -> str:
    """The question as its readers find it: its pairs, the words, a pull request's checks, the options
    with the recommended one first, and what to reply"""
    who = login(given.to)
    keys: dict[str, object] = {"to": who}
    if zoned and given.zone is not None:
        keys["zone"] = given.zone
    if pull is not None:
        keys["head"] = pull.sha
    if given.recheck is not None:
        keys["recheck"] = given.recheck
    lines = [question_family.pair(question_family.QUESTION_KIND, **keys)]
    if given.relay_refused is not None:
        needs = "format" if given.relay_refused is RelayRefused.FORMAT else f"zone {given.zone} needs your own reply"
        lines.append(question_family.pair(question_family.REFUSED_KIND, reason=given.relay_refused.value))
        lines.append(f"Relay not counted: {needs}")
    checks = [] if pull is None else [pull.line]
    if given.proposal is not None:
        lines += [given.proposal.strip(), *(["", *checks] if checks else [])]
        return "\n".join([*lines, "", PROPOSAL_CLOSING.format(login=who)]) + "\n"
    lines += [f"@{who} Decision needed: {(given.question or '').strip()}", *checks]
    lines += [f"Asked for: {line.strip()}" for line in given.asked_for]
    options = [option.strip() for option in given.options]
    name, colon, why = options.pop(given.recommended - 1).partition(": ")
    listed = [f"{name}{RECOMMENDED}{colon}{why}", *options]
    lines += ["", *(f"{place}. {option}" for place, option in enumerate(listed, 1))]
    if given.details.strip():
        lines += ["", given.details.strip()]
    return "\n".join([*lines, "", CLOSING]) + "\n"
