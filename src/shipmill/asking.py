"""Spec 150: asking and deciding as operations. `shipmill decision ask` posts one needs-decision
question and adds the `needs-decision` label in one call, in spec 143's shape: it reads the item
(and a pull request's head and checks), checks every rule before any write, reporting each
independent one in one `Refused`, and composes the question exactly as github-issue-triage's
needs-decision.md (Asking) shows it, so every reader of the open question (retro.py's `zone_of`
and `answered_before`, triage_state.py's `question`, pr_gate.py's `asked_at`, and `decision
answer`) reads it as before.

The free-text checks (`text_refusals`) are shared by every operation of spec 150: a bare mention
(MENTION, D-61), a `<!-- shipmill... -->` marker line (RECORD_MARKER, S-150-11), a body over
GitHub's limit (TOO_LONG, S-050-5); the leak check (LEAK, D-94) is the hub's `vet`, the one
`shipmill gh` runs, whose refusal names the kind of leak and never the term or the value."""

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, Protocol

from shipmill import cli_command, triage_states
from shipmill.agent_marker import BODY_LIMIT, marked
from shipmill.answer import Item
from shipmill.app_gh import bare_mention
from shipmill.decision_label import QUESTION_MARKER, known_zones
from shipmill.errors import ReleaseError
from shipmill.label_registry import NEEDS_DECISION
from shipmill.operations import Code, Done, Refusal, Written, collect
from shipmill.pr_plan import _gate as _pr_gate

OPERATION = "decision ask"
ZONE_LINE = "<!-- shipmill:zone {zone} -->"
HEAD_LINE = "<!-- shipmill:head {sha} -->"
CI_LINE = "CI on {short}: {state}"
ASKED_FOR = "Asked for: {ask}"
RECOMMENDED = " (recommended)"  # retro.py's RECOMMENDED
REPLY = "Reply here with a number or your own answer; shipmill takes this up on the tick after your reply."
# a line that is a shipmill record's marker, such as `<!-- shipmill:needs-decision -->`
RECORD_LINE = re.compile(r"<!--\s*shipmill[:-].*-->")
LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}")
_SHA = re.compile(r"[0-9a-f]{40}")


@dataclass(frozen=True, slots=True)
class CheckRun:
    """One check on a pull request's head: its name, whether it finished, and whether it is green"""

    name: str
    done: bool
    green: bool


@dataclass(frozen=True, slots=True)
class Head:
    """A pull request's head as read: its full SHA and the checks on it"""

    sha: str
    checks: tuple[CheckRun, ...]

    def state(self) -> str:
        """The `CI on` line's state, as needs-decision.md writes it: `5 checks green`"""
        count = len(self.checks)
        return "no checks" if count == 0 else f"{count} check{'' if count == 1 else 's'} green"


def check_runs(rollup: Iterable[Mapping[str, Any]]) -> tuple[CheckRun, ...]:
    """A pull request's `statusCheckRollup` as pr_gate.py reads it (`check_of`, `GREEN`): each
    CheckRun or StatusContext, finished or not, green or not"""
    gate = _pr_gate()
    found: list[CheckRun] = []
    for entry in rollup:
        check = gate.check_of(dict(entry))
        found.append(CheckRun(str(check.name), bool(check.done), bool(check.done) and check.conclusion in gate.GREEN))
    return tuple(found)


@dataclass(frozen=True, slots=True)
class AskRequest:
    """`decision ask`'s inputs: the item (number) or a new issue's title (new), the person asked,
    the question, its options, the recommended option's 1-based index among them, the zone, the
    asks the gate printed, and the details under the options"""

    number: int | None
    to: str
    question: str
    options: tuple[str, ...]
    recommended: int = 1
    zone: str | None = None
    asked_for: tuple[str, ...] = ()
    details: str | None = None
    new: str | None = None
    dry_run: bool = False

    def item(self) -> str:
        return "new issue" if self.number is None else f"#{self.number}"


class AskHub(Protocol):
    @property
    def repo(self) -> str:
        """The item's repo, owner/name"""
        ...

    def agents(self) -> bool:
        """Whether the repo's config has [agents], so its questions carry a zone line (D-130)"""
        ...

    def viewer(self) -> str:
        """The login shipmill gh writes as: the App's bot, or the host's"""
        ...

    def item(self, number: int) -> Item: ...

    def head(self, number: int) -> Head:
        """A pull request's head and the checks on it"""
        ...

    def vet(self, number: int | None, pull: bool, body: str, title: str | None) -> list[Refusal]:
        """The leak check `shipmill gh` would run on the write, before any write: LEAK naming the
        kind of leak alone (D-94); none when the text may go"""
        ...

    def comment(self, item: Item, body: str) -> str:
        """Post body on the item through shipmill gh; the comment's URL"""
        ...

    def label(self, item: Item) -> None:
        """Add needs-decision to the item through shipmill gh"""
        ...

    def create(self, title: str, body: str) -> str:
        """File an issue whose body is body, labelled needs-decision, through shipmill gh; its URL"""
        ...


# -- the free-text checks every operation of spec 150 shares ---------------------------------------


def text_refusals(what: str, texts: Sequence[tuple[str, str]], body: str) -> list[Refusal]:
    """S-150-11: every free-text rule the texts break, one refusal per rule naming each text that
    breaks it: a login mentioned bare (MENTION, D-61), a line that is a shipmill marker
    (RECORD_MARKER), and body, the whole new body as written, over GitHub's limit (TOO_LONG).
    texts are (its name, such as `--question`, its text); what names the write. The leak check
    is the hub's (`vet`)"""
    found: list[Refusal] = []
    mentions = [(name, login) for name, text in texts if (login := bare_mention(text)) is not None]
    if mentions:
        named = ", ".join(f"{name} mentions @{login}" for name, login in mentions)
        spans = ", ".join(f"`@{login}`" for _, login in mentions)
        found.append(
            Refusal(
                Code.MENTION,
                f"{what} is refused: {named} bare, which emails them; shipmill writes the one mention the record "
                f"carries itself (D-61), so write any other login in a code span: {spans}",
            )
        )
    markers = [name for name, text in texts if any(RECORD_LINE.fullmatch(line.strip()) for line in text.splitlines())]
    if markers:
        found.append(
            Refusal(
                Code.RECORD_MARKER,
                f"{what} is refused: {', '.join(markers)} holds a `<!-- shipmill... -->` marker line, so the text "
                "would read as another record (a question, a decided marker, a waits-on marker); shipmill writes the "
                "record's own markers, so leave them out",
            )
        )
    if len(body) > BODY_LIMIT:
        found.append(
            Refusal(
                Code.TOO_LONG,
                f"{what} is refused: the body would be {len(body):,} characters, over GitHub's limit of "
                f"{BODY_LIMIT:,}; shorten the text",
            )
        )
    return found


# -- decision ask ----------------------------------------------------------------------------------


def _bad(message: str) -> Refusal:
    return Refusal(Code.BAD_ARGUMENTS, f"{OPERATION} is refused: {message}")


def _one_line(name: str, text: str) -> str | None:
    """Why text, a flag's value, isn't one line of text; None when it is"""
    if not text.strip():
        return f"{name} is empty"
    if "\n" in text.strip() or "\r" in text:
        return f"{name} holds several lines; it is read as one"
    return None


def _argument_refusals(request: AskRequest, agents: bool) -> list[Refusal]:
    """The rules the arguments alone break, each independent of the others"""
    found: list[str] = []
    if (request.number is None) == (request.new is None):
        found.append("it takes the item's number or --new with a title, one of them")
    if request.new is not None and (why := _one_line("--new", request.new)) is not None:
        found.append(why)
    if LOGIN.fullmatch(request.to.removeprefix("@")) is None:
        found.append(f"--to {request.to!r} is no GitHub login")
    if (why := _one_line("--question", request.question)) is not None:
        found.append(why)
    if len(request.options) < 2:
        found.append(f"it lists {len(request.options)} option(s); a question offers at least two, each --option")
    found.extend(why for k, text in enumerate(request.options, 1) if (why := _one_line(f"--option {k}", text)))
    if not 1 <= request.recommended <= max(len(request.options), 1):
        found.append(f"--recommended {request.recommended} names no option (it lists {len(request.options)})")
    found.extend(why for text in request.asked_for if (why := _one_line("--asked-for", text)))
    option = triage_states.script().retro_module().OPTION
    numbered = [f"--asked-for {text.strip()!r}" for text in request.asked_for if option.match(text.strip())]
    numbered += [
        f"the details' line {line.strip()!r}"
        for line in (request.details or "").splitlines()
        if option.match(line) is not None
    ]
    if numbered:
        found.append(
            f"{', '.join(numbered)} reads as a numbered option, which `decision answer` and the retro would count "
            "among the question's options; reword it, or put the number in words"
        )
    if request.zone is not None and not agents:
        found.append("--zone is given, and the repo's config has no [agents], so its questions carry no zone line")
    refusals = [_bad(message) for message in found]
    if agents and (request.zone is None or request.zone not in known_zones()):
        said = "no --zone is given" if request.zone is None else f"--zone {request.zone} names no zone"
        ids = ", ".join(sorted(known_zones()))
        refusals.append(
            Refusal(
                Code.UNKNOWN_ZONE,
                f"{OPERATION} is refused: {said}, and in a repo whose config has [agents] every question names the "
                f"zone its decision falls in, `unknown` when none fits (D-130); zone ids: {ids}",
            )
        )
    return refusals


def _option_line(k: int, text: str, recommended: bool) -> str:
    """`<k>. <option>`, with ` (recommended)` on the recommended one: before its first `: `, as
    needs-decision.md writes `<option> (recommended): <why>`, else at its end"""
    text = text.strip()
    if recommended:
        name, colon, why = text.partition(": ")
        text = f"{name}{RECOMMENDED}{colon}{why}" if colon else f"{text}{RECOMMENDED}"
    return f"{k}. {text}"


def compose(request: AskRequest, zone: str | None, head: Head | None) -> str:
    """The question, as needs-decision.md (Asking) shows it, with the agent marker: the marker,
    the zone line when zone is given, the mention and the question, on a pull request its CI
    state and head lines from head, the `Asked for:` lines, the options with the recommended one
    first, the details, and the reply line"""
    lines = [QUESTION_MARKER]
    if zone is not None:
        lines.append(ZONE_LINE.format(zone=zone))
    lines.append(f"@{request.to.removeprefix('@')} Decision needed: {request.question.strip()}")
    if head is not None:
        lines += [CI_LINE.format(short=head.sha[:7], state=head.state()), HEAD_LINE.format(sha=head.sha)]
    lines += [ASKED_FOR.format(ask=ask.strip()) for ask in request.asked_for]
    first = request.recommended - 1
    ordered = [request.options[first], *(o for i, o in enumerate(request.options) if i != first)]
    lines.append("")
    lines += [_option_line(k, text, k == 1) for k, text in enumerate(ordered, 1)]
    if request.details is not None and request.details.strip():
        lines += ["", request.details.strip("\n").rstrip()]
    lines += ["", REPLY]
    return marked("\n".join(lines))


def _checks_refusals(number: int, head: Head) -> list[Refusal]:
    """#1028: a question on a pull request waits for its CI: CHECKS_PENDING while a check on its
    head is unfinished, CHECKS_FAILED when one failed, whose CI failure comes first"""
    found: list[Refusal] = []
    pending = [c.name for c in head.checks if not c.done]
    failed = [c.name for c in head.checks if c.done and not c.green]
    short = head.sha[:7]
    if pending:
        found.append(
            Refusal(
                Code.CHECKS_PENDING,
                f"{OPERATION} is refused: on #{number}'s head {short}, {', '.join(pending)} hasn't finished, and a "
                "question on a pull request waits for its CI (#1028); wait for it, then ask",
                f"pr_gate.py {number} --wait",
            )
        )
    if failed:
        found.append(
            Refusal(
                Code.CHECKS_FAILED,
                f"{OPERATION} is refused: on #{number}'s head {short}, {', '.join(failed)} failed, and the CI failure "
                "comes first (#1028): fix it or hand it back, and ask once the head is green",
                "skills/github-pr-triage/references/ci-failures.md",
            )
        )
    return found


def _comment_url(repo: str, item: Item, database_id: str) -> str:
    kind = "pull" if item.pull else "issues"
    return f"https://github.com/{repo}/{kind}/{item.number}#issuecomment-{database_id}" if database_id.isdigit() else ""


class _Everyone:
    """Every login: the relay's maintainer is the merge gate's to check, as shipmill gh's own
    repeat rule reads it (`hold_repeat_question`)"""

    def __contains__(self, login: object) -> bool:
        return True


def asked_before(repo: str, item: Item, body: str, bot_login: str) -> str | None:
    """D-182: the URL (or `an earlier question`) of the question on item that body asks again,
    by retro.py's `live` and `answered_before`, whose answer took its recommended option, at the
    same head (none on both, on an issue); None when body asks anew. A question with no zone
    line is never a repeat"""
    rt = triage_states.script().retro_module()
    if rt.zone_of(body) is None:
        return None
    bots = frozenset({bot_login, bot_login.removesuffix("[bot]")})
    nodes: list[dict[str, Any]] = [
        {
            "author": {
                "login": c.login.removesuffix("[bot]"),
                "__typename": "Bot" if c.login.endswith("[bot]") else "User",
            },
            "authorAssociation": c.association,
            "body": c.body,
            "url": _comment_url(repo, item, c.database_id),
        }
        for c in item.comments
    ]
    asking = {"author": {"login": "", "__typename": "User"}, "authorAssociation": "OWNER", "body": body}
    comments = [*rt.live(nodes, bots), asking]
    before = rt.answered_before(comments, len(comments) - 1, bots, _Everyone())
    if before is None or rt.head_of(str(comments[before]["body"])) != rt.head_of(body):
        return None
    return str(comments[before].get("url") or "an earlier question")


def run(request: AskRequest, hub: AskHub, say: Callable[[str], None]) -> Done:
    """Read, check every rule, then post the question and add the label (or file the issue);
    print its URL, or with --dry-run the question and the label step. Every independent refusal
    comes in one `Refused`, before any write; a label edit that fails after the post raises
    `Written` with the question's URL, so a caller adds the label and never posts again"""
    agents = hub.agents()
    found = _argument_refusals(request, agents)
    item: Item | None = None
    head: Head | None = None
    if request.number is not None and request.new is None:
        try:
            item = hub.item(request.number)
            head = hub.head(request.number) if item.pull else None
        except ReleaseError:
            collect(*found)  # the arguments' refusals first, when a read fails too
            raise
        if head is not None:
            if _SHA.fullmatch(head.sha) is None:
                raise ReleaseError(f"#{request.number}'s head reads {head.sha!r}, not a full SHA")
            found.extend(_checks_refusals(request.number, head))
    zone = request.zone if agents and request.zone is not None else None
    options = request.options or ("",)  # composed for the text checks alone: BAD_ARGUMENTS refuses it
    recommended = request.recommended if 1 <= request.recommended <= len(options) else 1
    body = compose(replace(request, options=options, recommended=recommended), zone, head)
    texts = [("--question", request.question)]
    texts += [(f"--option {k}", text) for k, text in enumerate(request.options, 1)]
    texts += [("--asked-for", text) for text in request.asked_for]
    if request.details is not None:
        texts.append(("--details-file", request.details))
    if request.new is not None:
        texts.append(("--new", request.new))
    found.extend(text_refusals(f"{OPERATION} {request.item()}", texts, body))
    if item is not None:
        earlier = asked_before(hub.repo, item, body, hub.viewer())
        if earlier is not None:
            found.append(
                Refusal(
                    Code.ASKED_BEFORE,
                    f"{OPERATION} is refused: #{item.number}'s question {earlier} asked the same (its zone, and every "
                    "ask on your `Asked for:` lines), at the same head, and the maintainer's answer to it took the "
                    "recommended option, so the merge gate reads that answer for this question too and the "
                    "maintainer would be asked twice (D-182); ask only when the gate still names the question open",
                    f"pr_gate.py {item.number}",
                )
            )
    found.extend(hub.vet(request.number, item is not None and item.pull, body, request.new))
    collect(*found)
    sha = None if head is None else head.sha
    if request.dry_run:
        lines = (body, f"{NEEDS_DECISION}: goes on")
        for line in lines:
            say(line)
        return Done(None, True, False, lines, (("label_added", False), ("head", sha)))
    if item is None:
        assert request.new is not None  # _argument_refusals refused neither
        url = hub.create(request.new.strip(), body)
    else:
        url = hub.comment(item, body)
        try:
            hub.label(item)
        except ReleaseError as exc:
            raise Written(
                f"the question is posted at {url}, but adding {NEEDS_DECISION} failed: {exc}; add it with "
                f"`{cli_command()} gh {'pr' if item.pull else 'issue'} edit {item.number} --add-label "
                f"{NEEDS_DECISION}` and never post the question again",
                url,
            ) from None
    say(url)
    return Done(url, False, False, extra=(("label_added", True), ("head", sha)))
