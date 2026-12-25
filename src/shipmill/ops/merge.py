"""The merge `shipmill gh pr merge` asks for as the App (spec 171 section 3). It holds a pull request a person
alone merges (a `never` zone, the needs-decision label, spec 030) and a method the repo doesn't allow (S-072-6),
asks `script pr-gate` in this process for its verdict, refuses anything but READY, and has gh merge the head it
judged alone (spec 055). A pull request the land window holds is labelled its queued label, and the label comes
off once it merged (spec 056). The merge's body names who decided it (specs 049, 051) and where it came from
(spec 119). Every rule that decides whether a pull request may land is a verdict of `script pr-gate`'s; nothing
here judges the pull request itself. A short head, and the merge API's PUT, are refused before any token, by
`shipmill gh`'s route"""

import functools
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from shipmill import cli_command
from shipmill.domain import grammar
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.pull_change import PullChange
from shipmill.domain.items.change import ItemClosed
from shipmill.domain.items.credit import (
    Account,
    CreditReads,
    Named,
    Pull,
    credited_body,
    deciders,
    default_body,
    opened_by,
)
from shipmill.domain.items.label import NEEDS_DECISION, LabelName, Labels
from shipmill.domain.items.merge import Merge, MergeFlags
from shipmill.domain.items.origin import ORIGIN_METHODS, OriginLines, merge_origin, with_origin_trailers, without_origin
from shipmill.domain.reference import ItemRef
from shipmill.ops.change_zones import Pulls
from shipmill.ops.classify import classify_change
from shipmill.ops.done import Done
from shipmill.ops.effect import Effect
from shipmill.ops.refusal import HOLD_CODES, Code, Next, Refusal, Refused, refuse
from shipmill.ops.result import Reported
from shipmill.ops.text_write import Sent
from shipmill.policy.agents import MergeMethod
from shipmill.policy.change_base import ChangeBase
from shipmill.policy.decide import Level
from shipmill.policy.table import CONFIG_PATH

NAME = "gh"
DEFAULT_REF = "origin/HEAD"
"""The ref whose levels decide who merges, as `store.pull_branch` names it"""
READY = "READY"
QUEUED = "QUEUED"
QUEUED_EXIT = 10
"""`script pr-gate`'s exit for a held pull request the land window waits on (spec 056)"""
WINDOW_HOLDS = frozenset(HOLD_CODES.values())
_ALLOWS = {
    MergeMethod.SQUASH: ("allow_squash_merge", "squash merges"),
    MergeMethod.MERGE: ("allow_merge_commit", "merge commits"),
}


class Allowed(Protocol):
    """The merge methods the repo's settings allow (spec 072)"""

    @property
    def squash(self) -> bool: ...

    @property
    def merge(self) -> bool: ...


class MergeReads(Pulls, Protocol):
    """What the holds read of the pull request, as the App"""

    def merge_methods(self) -> Allowed: ...


class Verdict(Protocol):
    """One pull request's verdict, as `script pr-gate` gives it"""

    @property
    def number(self) -> int: ...

    @property
    def verdict(self) -> str: ...

    @property
    def head(self) -> str: ...

    @property
    def refusals(self) -> tuple[Reported, ...]: ...

    @property
    def lines(self) -> tuple[str, ...]: ...


class Judgment(Protocol):
    """`script pr-gate`'s answer: the exit code a run of it gives, and each pull request's verdict"""

    @property
    def exit(self) -> int: ...

    @property
    def prs(self) -> Sequence[Verdict]: ...


class Unjudged(ShipmillError):
    """`script pr-gate` judged nothing: the exit code its command gives for that (2 for a refusal, 1 for a
    failure) and what it said"""

    def __init__(self, code: int, said: str) -> None:
        super().__init__(said)
        self.code = code
        self.said = said


class MergeHub(Protocol):
    """What a merge is read and sent through: the pull request and the checkout's default branch as the App,
    `script pr-gate`'s verdict, the queued label's writes, the pull request's records for its credit and origin,
    whom it goes out as, and gh run on its words"""

    @property
    def top(self) -> Path: ...

    def reads(self, repo: str) -> MergeReads:
        """The pull request's reads in repo"""
        ...

    def pull_of(self, repo: str, selector: str | None) -> tuple[str, int]:
        """The repo and number of the pull request gh resolves selector to, a branch or None for the current one"""
        ...

    def default_set(self) -> bool:
        """Whether DEFAULT_REF names a commit in the checkout"""
        ...

    def default_config(self) -> bool:
        """Whether DEFAULT_REF holds the config"""
        ...

    def base(self) -> ChangeBase:
        """The default branch, its settings read as the merge gate reads them"""
        ...

    def bot(self) -> str:
        """The App's bot login"""
        ...

    def judge(self, number: int, repo: str, bot: str) -> Judgment:
        """`script pr-gate`'s verdict on the pull request, in this process; Unjudged when it judged nothing"""
        ...

    def add_label(self, repo: str, number: int, label: str) -> int:
        """gh's exit code once it added label as the App"""
        ...

    def remove_label(self, repo: str, number: int, label: str) -> int:
        """gh's exit code once it removed label as the App"""
        ...

    def credit(self, repo: str) -> CreditReads:
        """The pull request's records, as the App"""
        ...

    def body_file(self, path: str) -> str:
        """The text of --body-file's path, `-` for stdin"""
        ...

    def author(self, found: Sequence[Named], none: str) -> str | None:
        """S-051-7: whom the merge goes out as, the first of found, else the App saying none; the person's login"""
        ...

    def co_author(self, person: str, bot: str) -> Account | None:
        """S-051-11: the App's bot account (bot, its login) a merge as person names; None when it can't be read,
        and the merge goes out as the App after all"""
        ...

    def say(self, line: str) -> None:
        """One line on stderr"""
        ...

    def send(self, head: str | None, body: str | None, as_person: bool) -> int:
        """gh's exit code once it ran the merge pinned to head, with body, as the identity chosen"""
        ...


@dataclass(frozen=True, slots=True, kw_only=True)
class Ask:
    """A merge as gh's args give it: the pull request, its flags, the method they name, the heads they pin; the
    config's [agents] merge (setting, None without the key) and the method it names (method), the key that asks
    for the credit (trailer, None for none) and whether the merge goes out as its decider (assisted); the
    checkout's origin and the repo gh picks without -R; uvx the pinned CLI a refusal names"""

    merge: Merge
    flags: MergeFlags
    named: MergeMethod | None
    pins: tuple[str, ...]
    setting: MergeMethod | None
    method: MergeMethod
    trailer: str | None
    assisted: bool
    origin: str | None
    picked: str | None
    uvx: str


@dataclass(frozen=True, slots=True)
class Held:
    """The pull request a merge names, once the holds of spec 030 let it through: its repo and number, the
    base's [land.window] queued_label (None without the section), and that label as the pull request carries it
    (None when it doesn't), for S-056-8"""

    repo: str
    number: int
    queued_label: str | None
    carried: str | None


class Queued(Refused):
    """S-056-8: `script pr-gate` reads the pull request QUEUED, so the merge is refused like any other verdict but
    READY, and labelled queued_label first; its one refusal is GATE_QUEUED, a step the gate takes (S-154-3)"""

    def __init__(self, message: str) -> None:
        super().__init__([Refusal(Code.GATE_QUEUED, message, None, Next.GATE)])


def merge(hub: MergeHub, ask: Ask) -> Effect[Sent]:
    """The merge as gh made it, once every hold let it through and `script pr-gate` read it READY"""
    held = hold(hub, ask)
    head = judged(hub, ask, held)
    body, as_person = bodied(hub, ask, held)
    code = hub.send(head, body, as_person)
    if code == 0:
        _unqueue(hub, held)
    ref = ItemRef(held.repo, held.number)
    if code != 0:  # it may have gone through (#2490), so the row and the kept listing are dropped
        return Effect(Sent(NAME, code=code, unlisted=(held.repo,)), Done(touched=(ref,)))
    return Effect(Sent(NAME, code=code), Done(touched=(ref,), wrote=(ItemClosed(ref, None, None),)))


# -- S-030-13, S-030-23, S-072-6: the holds ----------------------------------------------------------


def hold(hub: MergeHub, ask: Ask) -> Held:
    """S-030-13: a merge of a pull request whose classification, by the levels at origin/HEAD, has a `never`
    zone is refused, naming the zone and the maintainer's hand merge; approval in chat changes nothing, since
    nothing here reads it (D-48). S-030-23: so is one labelled needs-decision, whose question waits on an answer
    (D-21, D-49). S-072-6: so is one naming a method the repo's settings don't allow. Read as the App, in the
    checkout's own repo only, whose levels it holds"""
    merge, top = ask.merge, hub.top
    if ask.origin is None:
        raise refuse(  # S-154-3
            Code.LEVELS_UNREADABLE,
            f"{top}'s origin isn't a GitHub repo, so {merge.command}'s pull request can't be classified",
        )
    origin = ask.origin
    target = merge.target(ask.picked or origin)
    reads = hub.reads(target)
    number = merge.number
    if number is None:
        target, number = hub.pull_of(target, merge.selector)
    if target.lower() != origin.lower():
        raise refuse(  # S-154-3
            Code.MERGE_OTHER_REPO,
            f"{merge.command} names a pull request in {target}, and the levels that decide who merges it are "
            f"{target}'s: merge it from a checkout of {target}, whose origin it is (spec 030); this one's is {origin}",
        )
    if not hub.default_set():
        set_head = f"git -C {top} remote set-head origin --auto"
        raise refuse(  # S-154-3
            Code.LEVELS_UNREADABLE,
            f"{DEFAULT_REF} is not set in {top}, so the levels that decide who merges #{number} can't be read: run "
            f"`{set_head}`",
            set_head,
        )
    if not hub.default_config():
        raise refuse(  # S-154-3: the config lands only through the maintainer's merge
            Code.LEVELS_UNREADABLE,
            f"{DEFAULT_REF} has no {CONFIG_PATH}, so the levels that decide who merges #{number} can't be read: land "
            f"the config on the default branch through a pull request the maintainer merges, then run "
            f"`git -C {top} fetch origin`",
            None,
            Next.MAINTAINER,
        )
    change = reads.pull_change(number)
    if NEEDS_DECISION in Labels.of(change.labels):  # S-030-23, D-21, D-49, S-151-7
        raise refuse(  # S-154-3
            Code.DECISION_LABELLED,
            f"{merge.command} is refused: #{number} in {target} is labelled {NEEDS_DECISION}, so its question still "
            "waits on an answer; answer its question and remove the label first, then merge (D-21, D-49)",
            None,
            Next.MAINTAINER,
        )
    base = hub.base()
    _never(merge, target, number, base, reads, change)
    if ask.named is not None:  # S-072-6: the repo's settings read only for a named method
        hold_method(ask, reads.merge_methods())
    window = base.settings.land_window
    if window is None:
        return Held(target, number, None, None)
    label = window.queued_label
    carried = next((name for name in change.labels if LabelName(name) == LabelName(label)), None)
    return Held(target, number, label, carried)


def _never(merge: Merge, target: str, number: int, base: ChangeBase, reads: MergeReads, change: PullChange) -> None:
    found = classify_change(base, reads, change)
    never = [z for z in found.zones if z.level is Level.NEVER]
    if never:
        zones = "; ".join(f"{z.zone.value}: {z.reason}" for z in never)
        raise refuse(  # S-154-3
            Code.ZONE_NEVER,
            f"{merge.command} is refused: #{number} in {target} has a never zone ({zones}), so only the maintainer "
            "merges it, by hand; an approval in chat doesn't change that (spec 030, D-48). Assign it to the "
            "maintainer and leave it",
            None,
            Next.MAINTAINER,
            "S-030-13",
        )


def hold_method(ask: Ask, allowed: Allowed) -> None:
    """S-072-6: a merge naming a method the repo's settings don't allow is refused before gh runs, naming the
    repo setting, and [agents] merge when that names the method; never retried with the other method (D-96). A
    merge naming no method, or a rebase, passes"""
    method, setting, command = ask.named, ask.setting, ask.merge.command
    if method is None or (allowed.squash if method is MergeMethod.SQUASH else allowed.merge):
        return
    key, what = _ALLOWS[method]
    where = f"{key}, Settings > General > Pull Requests"
    other = MergeMethod.MERGE if method is MergeMethod.SQUASH else MergeMethod.SQUASH
    if setting is method:  # S-154-2: only a setting clears it (D-96)
        raise refuse(
            Code.METHOD_NOT_ALLOWED,
            f'{command} is refused: [agents] merge = "{method}" in {CONFIG_PATH}, but the repo doesn\'t allow '
            f'{what} ({where}); allow them, or set [agents] merge = "{other}" (D-96)',
            None,
            Next.MAINTAINER,
        )
    landed: str | None = None  # the other method's merge, when one lands it
    step = Next.YOU  # the other method lands it
    if (setting or MergeMethod.SQUASH) is method:  # no key: the default, squash
        fix = f'allow them, or set [agents] merge = "{other}" in {CONFIG_PATH}'
        step = Next.MAINTAINER
    elif method is MergeMethod.MERGE:  # a stack's base under "squash"
        fix = f"allow them, or land the stack's base with {_flag(ask, other)} and rebase its child"
        landed = _other_merge(ask, other)
    else:
        fix = f'allow them, or land with {_flag(ask, other)}, which [agents] merge = "{other}" names'
        landed = _other_merge(ask, other)
    raise refuse(
        Code.METHOD_NOT_ALLOWED,
        f"{command} is refused: {_flag(ask, method)} needs {what}, which the repo doesn't allow ({where}); {fix} "
        "(D-96)",
        landed,
        step,
    )


def _flag(ask: Ask, method: MergeMethod) -> str:
    """How the merge names method: `--squash` for `gh pr merge`, `merge_method=squash` for the merge API"""
    return f"merge_method={method}" if ask.merge.command.startswith("gh api") else f"--{method}"


def _other_merge(ask: Ask, other: MergeMethod) -> str | None:
    """S-154-2: the pinned `shipmill gh pr merge <n> --<other>` that lands a merge refused for its method; None
    when the merge names no pull request by number"""
    if ask.merge.number is None:
        return None
    return f"{ask.uvx} gh pr merge {ask.merge.number} --{other}"


# -- S-030-24: a head commit named by less than its full SHA ------------------------------------------


def hold_short_head(merge: Merge, flag: str, given: Sequence[str], full: Callable[[str], bool]) -> None:
    """S-030-24: a merge whose pin (flag: `gh pr merge`'s --match-head-commit, or the merge API's sha field) isn't
    40 hex characters is refused, naming the value and the command that prints the full SHA, since GitHub refuses
    a short one with nothing to act on; nothing is expanded. full says whether a value is a full SHA"""
    short = next((value for value in given if not full(value)), None)
    if short is None:
        return
    pull = merge.number if merge.number is not None else merge.selector
    view = "gh pr view" if pull is None else f"gh pr view {pull}"
    fix = f"{view} --json headRefOid -q .headRefOid"
    raise refuse(  # S-154-2
        Code.SHORT_HEAD,
        f"{merge.command} is refused: GitHub matches the head commit only by its full 40-character SHA, got "
        f"{short!r} for {flag}; `{fix}` prints it (spec 030)",
        fix,
    )


# -- S-055-1 to S-055-3, S-056-8: the gate's verdict -------------------------------------------------


def judged(hub: MergeHub, ask: Ask, held: Held) -> str | None:
    """S-055-1 to S-055-3: the head to pin the merge to once `script pr-gate` read the pull request READY at it,
    None when the args pin it there already. Refused, so gh never runs, for a gate that judged nothing or gave
    no verdict for the pull request, a READY that names no full head, and a pin to another SHA. QUEUED (exit 10)
    is Queued (S-056-8), labelled queued_label first, save one whose refusals hold FORK_FIRST, a pull request
    held behind a fork's approved one (D-218), refused (D-219) with that code and labelled nothing, and one that
    names no window hold, which is no verdict (GATE_NO_VERDICT, #3260). Any other verdict is GATE_NOT_READY with
    the fix and next of its first refusal, its message the verdict's lines (S-154-4)"""
    merge, number = ask.merge, held.number
    refused = f"{merge.command} is refused"
    bot = _gate_login(hub, merge)
    try:
        judgment = hub.judge(number, held.repo, bot)
    except Unjudged as exc:
        raise _no_verdict(refused, number, exc.code, exc.said or "nothing") from None
    except OSError as exc:
        raise refuse(
            Code.GATE_NO_VERDICT,
            f"{refused}: pr_gate.py can't be started ({exc}), so the merge fails closed (spec 055)",
        ) from None
    entry = next((pull for pull in judgment.prs if pull.number == number), None)
    if entry is None:
        raise _no_verdict(refused, number, judgment.exit, "nothing")
    exit_code, verdict, shown = judgment.exit, entry.verdict, "\n".join(entry.lines)
    codes = {found.code for found in entry.refusals}
    if Code.FORK_FIRST in codes:  # D-219, #3258: no land-window hold, so no queued_label
        fix, step = _first(entry)
        raise refuse(
            Code.FORK_FIRST,
            f"{refused}: pr_gate.py reads #{number} {verdict} (exit {exit_code}) until a fork's approved pull "
            f"request lands first (D-218)\n{shown}",
            fix,
            step,
        )
    if exit_code == QUEUED_EXIT and verdict == QUEUED:  # S-056-8
        if not codes & WINDOW_HOLDS:  # #3260: the label is the land window's alone (D-219)
            raise refuse(
                Code.GATE_NO_VERDICT,
                f"{refused}: pr_gate.py reads #{number} {verdict} (exit {exit_code}) and names no land window "
                f"hold, so the merge fails closed (spec 055)\n{shown}",
            )
        queued = Queued(f"{refused}: pr_gate.py reads #{number} {verdict} (exit {exit_code})\n{shown}")
        _queue(hub, held, queued)
        raise queued
    if exit_code != 0 or verdict != READY:
        fix, step = _first(entry)  # S-154-4: whose step the gate's first refusal is
        raise refuse(
            Code.GATE_NOT_READY,
            f"{refused}: pr_gate.py reads #{number} {verdict} (exit {exit_code})\n{shown}",
            fix,
            step,
        )
    head = entry.head.lower() if isinstance(entry.head, str) else ""
    if grammar.SHA.fullmatch(head) is None:
        raise refuse(
            Code.GATE_NO_VERDICT,
            f"{refused}: pr_gate.py reads #{number} READY but names no full head SHA, so the head it judged can't "
            f"be pinned and the merge fails closed (spec 055)\n{shown}",
        )
    other = next((pin for pin in ask.pins if pin.lower() != head), None)
    if other is not None:
        raise refuse(
            Code.HEAD_MOVED,
            f"{refused}: it pins #{number}'s head to {other}, and pr_gate.py reads #{number} READY at {head}: the "
            "head moved since it was read; read the pull request again, and merge the head the gate judged (spec 055)",
            f"gh pr view {number} --json headRefOid -q .headRefOid",
        )
    return None if ask.pins else head


def _gate_login(hub: MergeHub, merge: Merge) -> str:
    """S-055-1: the App's bot login `script pr-gate` reads the agents' pull requests by; refused when it can't be
    read, so the merge fails closed"""
    try:
        return hub.bot()
    except ShipmillError as exc:  # S-154-3: a read that failed (S-143-5)
        raise refuse(
            Code.FAILED,
            f"{merge.command} is refused: pr_gate.py needs the App's bot login, which can't be read: {exc}",
        ) from None


def _no_verdict(refused: str, number: int, code: int, said: str) -> Refused:
    return refuse(
        Code.GATE_NO_VERDICT,
        f"{refused}: pr_gate.py printed no verdict for #{number} (exit {code}), so the merge fails closed (spec "
        f"055); it said:\n{said}",
    )


def _first(entry: Verdict) -> tuple[str | None, Next]:
    """S-154-4: the fix and next of the verdict's first refusal; none: no fix, and the step is yours"""
    return (entry.refusals[0].fix, entry.refusals[0].next) if entry.refusals else (None, Next.YOU)


def _queue(hub: MergeHub, held: Held, refused: Queued) -> None:
    """S-056-8: add queued_label to the pull request `script pr-gate` read QUEUED, as the App; nothing when it
    carries it already. The merge stays refused either way: a label that can't be added says so beside the
    refusal"""
    label = held.queued_label
    if label is None or held.carried is not None:
        return
    code = hub.add_label(held.repo, held.number, label)
    if code != 0:  # still GATE_QUEUED (S-154-3), now with the label's step the caller's own
        add = f"{cli_command()} gh pr edit {held.number} -R {held.repo} --add-label {label}"
        raise refuse(
            Code.GATE_QUEUED,
            f"{refused}\nand adding {label} to #{held.number} failed (gh exited {code}), so the land window's "
            f"queue doesn't list it; add it with `{add}`",
            add,
        ) from None


def _unqueue(hub: MergeHub, held: Held) -> None:
    """S-056-8: remove queued_label, as the App, from the pull request a merge exited 0 on; nothing when it
    doesn't carry it. One that can't be removed is refused naming the merge as done, so nothing merges it again"""
    if held.carried is None:
        return
    code = hub.remove_label(held.repo, held.number, held.carried)
    if code != 0:
        raise ShipmillError(
            f"the merge of #{held.number} in {held.repo} went through, but removing its {held.carried} label failed "
            f"(gh exited {code}), so the land window's queue still lists it; remove it with "
            f"`{cli_command()} gh pr edit {held.number} -R {held.repo} --remove-label {held.carried}`"
        )


# -- specs 049, 051, 119: the merge's body --------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Record:
    """The pull request a merge names, as spec 049 and spec 119 read it: its number, the reads of its records,
    and the pull request itself"""

    number: int
    reads: CreditReads
    pull: Pull


def bodied(hub: MergeHub, ask: Ask, held: Held) -> tuple[str | None, bool]:
    """The body the merge sends (None: gh's own), and whether it goes out as a person. Spec 049's records and spec
    119's origin read the pull request once, as the App; with [agents] author set (or the deprecated credit) the
    body names who decided it, and in assisted mode the merge goes out as its decider (S-051-7, S-051-11). The
    origin lines go after any credit's trailers (S-119-7)"""
    flags = ask.flags
    origin = _origin_merge(flags)
    record = None
    if not (flags.disable_auto or flags.method == "rebase" or not (ask.trailer is not None or origin)):
        reads = hub.credit(held.repo)
        record = _Record(held.number, reads, reads.credit_pull(held.number))
    provenance = _provenance(hub, record, origin)
    body: str | None = None
    as_person = False
    if ask.trailer is not None:
        body, as_person = _credited(hub, ask, record, held.number)
    if record is not None and provenance is not None:  # S-119-7: after any credit trailer
        base = body if body is not None else _merge_base(hub, flags, record)
        body = with_origin_trailers(base, provenance)
    return body, as_person


def _origin_merge(flags: MergeFlags) -> bool:
    """S-119-7: whether gh writes a body for the merge, so spec 119 writes its origin there: a `--squash` or
    `--merge` that doesn't only turn auto-merge off"""
    return not flags.disable_auto and flags.method in ORIGIN_METHODS


def _provenance(hub: MergeHub, record: _Record | None, origin: bool) -> OriginLines | None:
    """S-119-8: the origin a `--squash` or `--merge` writes, read from its pull request, with the stderr line when
    it reads as unknown, said before any other; None for any other merge, which gets no body"""
    if record is None or not origin:
        return None
    provenance, unknown = merge_origin(record.pull)
    if unknown is not None:
        hub.say(unknown)
    return provenance


def _credited(hub: MergeHub, ask: Ask, record: _Record | None, number: int) -> tuple[str | None, bool]:
    """Spec 049: the credited body (None: none), and whether the merge goes out as a person. The App's bot login
    is read once the merge's records are; in assisted mode (S-051-11, D-133) the deciders keep the pull request's
    author, so its decider is named whoever opened it"""
    trailer = ask.trailer
    assert trailer is not None
    app = functools.cache(lambda: _app_login(hub, trailer))
    found = None if record is None else deciders(record.reads, record.pull, app(), keep_author=ask.assisted)
    person: str | None = None
    if ask.assisted:  # S-051-7: the pull request's deciders, by spec 049
        person = hub.author(found or [], f"no trusted person decided pull request #{number}")
    if record is None or found is None:
        return None, False
    bot = None
    # S-051-11, D-170: the App's bot on a merge commit, whose author GitHub makes the person merging; on a squash
    # only when the App, which GitHub makes its author, didn't open it
    merge_commit = ask.named is MergeMethod.MERGE
    if person is not None and (merge_commit or not opened_by(record.pull, app())):
        bot = hub.co_author(person, app())
        person = None if bot is None else person  # S-051-9: as the App, with autonomous mode's trailer
    body, composed = _credit(hub, ask, record, found, person, bot)
    return body, person is not None and composed


def _app_login(hub: MergeHub, trailer: str) -> str:
    """The App's bot login, whose comments alone ask and relay a decision (S-049-4); refused when it can't be
    read, since the credit can't then tell the App from another bot. trailer names the setting that asked"""
    try:
        return hub.bot()
    except ShipmillError as exc:
        why = f"{trailer} in {CONFIG_PATH} needs the App's bot login, which can't be read: {exc}"
        raise ShipmillError(why) from None


def _credit(
    hub: MergeHub, ask: Ask, record: _Record, found: list[Named], person: str | None, bot: Account | None
) -> tuple[str | None, bool]:
    """Spec 049: the body the merge would have had followed by a Co-authored-by trailer for each decider it
    doesn't name yet, and one stderr line per decider; None when no record names one. Written as a person
    (S-051-11), a squash's author is the pull request's opener and a merge commit's the writer, as GitHub writes
    them (D-133, D-170), so the trailers name every decider, the writer first, and then the App's bot (bot, None
    on a squash the App opened); as the App, the deciders but the pull request's author, as autonomous mode
    names them. The second value says whether any decider was named"""
    flags, pull = ask.flags, record.pull
    if person is None:  # S-051-9: autonomous mode's trailers, even when assisted mode kept the author
        found = [n for n in found if n.person.login.lower() != pull.author.login.lower()]
    if not found:
        return None, False
    if flags.method is None and flags.body is None and flags.body_file is None:
        add = "--merge" if ask.method is MergeMethod.MERGE else "--squash (or --merge for a stack's base, D-96)"
        raise ShipmillError(
            f"gh pr merge names no method, and {ask.trailer} in {CONFIG_PATH} needs it to write the "
            f"body GitHub would: add {add}"
        )
    base = _merge_base(hub, flags, record)
    if _origin_merge(flags):  # S-119-7: the origin lines go after the credit, so none stays above it
        base = without_origin(base)
    accounts = [record.reads.credit_account(named.person.login) for named in found]
    for named in found:  # S-049-9: a code span, so no email goes out for it (D-61)
        hub.say(f"credit: `@{named.person.login}` {named.why}")
    if person is not None and bot is not None:  # S-051-11: the App's bot, last
        accounts.append(bot)
    body = credited_body(base, accounts)
    # stdin is read to its end, so gh can't read it again; and the origin (S-119-7) is written on this body, so
    # neither the setting nor the commits are read a second time for it
    if body is None and (flags.body_file == "-" or _origin_merge(flags)):
        body = base
    return body, True


def _merge_base(hub: MergeHub, flags: MergeFlags, record: _Record) -> str:
    """The body a `--squash` or `--merge` would have had: the one given by --body or --body-file, else the one
    GitHub writes for the repo's setting (S-049-8)"""
    if flags.body is not None:
        return flags.body
    if flags.body_file is not None:
        return hub.body_file(flags.body_file)
    squash = flags.method == "squash"
    messages = record.reads.credit_messages()
    setting = messages.squash if squash else messages.merge
    return default_body(setting, record.pull, record.reads.credit_commits(record.number), squash)
