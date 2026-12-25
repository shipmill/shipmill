"""`decision decide`: the decided comment of a decision taken at `notify`, which the maintainer may veto,
and the `decided` label"""

import datetime as dt
from dataclasses import dataclass

from shipmill import cli_command, policy
from shipmill.domain.grammar import ADVISORY
from shipmill.domain.items.head_hub import Heads
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label_registry import DECIDED
from shipmill.domain.marks import question_family
from shipmill.ops.composed import (
    ZONES,
    RecordHub,
    RepoLabels,
    bad,
    in_words,
    login,
    nobody,
    standing,
    unknown_zone,
    unsendable,
    write,
)
from shipmill.ops.done import NOTHING
from shipmill.ops.effect import Effect, Recorded
from shipmill.ops.refusal import Code, Refusal, collect
from shipmill.ops.relay import one_line
from shipmill.policy.decide import Level, Zone
from shipmill.policy.zone_levels import levels

NAME = "decision decide"
PATHS = {
    Level.ACT: "an `act` decision goes on with no comment",
    Level.ASK: "an `ask` decision is asked",
    Level.NEVER: "a `never` decision is the maintainer's item: assign it and label it `role:maintainer`",
    None: "agents take no part there, so nothing is written",
}
"""What a decision at each level but `notify` takes in place of a decided comment"""


@dataclass(frozen=True, slots=True, kw_only=True)
class Decide:
    """The decision, why, and the option not taken, in the zone it falls in"""

    number: int
    to: str
    zone: str
    text: str
    why: str
    not_taken: str
    dry_run: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class DecideRecorded(Recorded):
    """The decided comment as posted: when its veto window ends, and in the zone `accepted-spec` the
    pull request's head it names"""

    label_added: bool
    until: str
    head: str | None


def decide(
    hub: RecordHub,
    labels: RepoLabels,
    heads: Heads,
    settings: policy.Settings | None,
    given: Decide,
    now: dt.datetime,
) -> Effect[DecideRecorded]:
    """Post the decided comment and add its label. Run again, it finds the comment it posted, whose
    window stands, and adds the label that is left"""
    thread = hub.thread(given.number)
    broken = [
        nobody(given.to),
        one_line(NAME, "text", given.text, "S-107-8"),
        None if given.why.strip() else bad("--why is empty"),
        None if given.not_taken.strip() else bad("--not-taken is empty"),
    ]
    texts = (given.text, given.why, given.not_taken)
    told = (thread.opened.body, *(post.body for post in thread.posts), *texts)
    found = [*broken, _level(settings, given), *in_words(texts), _advisory(given, told)]
    if settings is None or given.zone not in ZONES or any(broken):  # no body can be composed from them
        collect(*found)
    assert settings is not None  # a config without [agents] has no zone, which _level refused
    named = given.zone == Zone.ACCEPTED_SPEC and thread.kind is Kind.PULL
    head = heads.pull_head(given.number).sha if named else None

    def body(until: dt.datetime) -> str:
        return decided_body(given.zone, until, given.to, *texts, head)

    def then(text: str) -> str:
        earlier = question_family.decided(text)
        return "" if earlier is None else body(earlier.until)

    until = (now.astimezone(dt.UTC) + dt.timedelta(hours=int(settings.decisions.veto_hours))).replace(microsecond=0)
    posted = standing(thread, body(until), then)
    if posted is not None and (earlier := question_family.decided(posted.body)) is not None:
        until = earlier.until
    collect(*found, *([] if posted is not None else unsendable(hub, body(until))))
    stamp = until.strftime("%Y-%m-%dT%H:%M:%SZ")
    already = posted is not None
    if given.dry_run:
        lines = (body(until),) if posted is None else (f"already posted: {posted.url}",)
        shown = DecideRecorded(
            NAME,
            item=thread.ref,
            comment=None,
            dry_run=True,
            already=already,
            lines=lines,
            label_added=False,
            until=stamp,
            head=head,
        )
        return Effect(shown, NOTHING)
    url, done = write(hub, labels, thread, body(until), posted, DECIDED)
    adds = DECIDED not in thread.labels
    made = DecideRecorded(NAME, item=thread.ref, comment=url, already=already, label_added=adds, until=stamp, head=head)
    return Effect(made, done)


def _level(settings: policy.Settings | None, given: Decide) -> Refusal | None:
    """The refusal of a zone that isn't at `notify` on the default branch"""
    if settings is None or settings.agents is None:
        said = "a decided comment names its zone, and the config has no [agents], so there are no zones"
        return Refusal(Code.UNKNOWN_ZONE, said)
    unknown = unknown_zone(given.zone)
    if unknown is not None:
        return unknown
    level = next(
        row.level for row in levels(settings.decisions, settings.autonomy) if row.zone.value == given.zone
    )  # every zone has a row, the release side's too (#2815)
    if level is Level.NOTIFY:
        return None
    said = f"the zone {given.zone} is at `{level or 'observe'}` on the default branch, and only a decision at `notify`"
    fix = None
    if level is Level.ASK:
        fix = f"{cli_command()} {_asking(given, given.zone)}"
    return Refusal(Code.NOT_NOTIFY, f"{said} is written so; {PATHS[level]}", fix)


def _advisory(given: Decide, texts: tuple[str, ...]) -> Refusal | None:
    """The refusal of a decision on a known vulnerability, which is asked whatever its zone's level"""
    named = next((found[0] for text in texts if (found := ADVISORY.search(text)) is not None), None)
    if named is None:
        return None
    said = f"#{given.number} names {named}, and a decision on a known vulnerability is always asked"
    return Refusal(Code.ADVISORY, said, f"{cli_command()} {_asking(given, Zone.SECURITY)}")


def _asking(given: Decide, zone: str) -> str:
    words = '--question "<the decision>" --option "<recommended>" --option "<other>"'
    return f"decision ask {given.number} --to {login(given.to)} --zone {zone} {words}"


def decided_body(
    zone: str, until: dt.datetime, to: str | None, text: str, why: str, not_taken: str, head: str | None = None
) -> str:
    """The decided comment: its pair, the decision, why, and until when a veto reverses it. `to` is None
    for one that mentions nobody"""
    end = until.astimezone(dt.UTC).replace(microsecond=0)
    keys: dict[str, object] = {"zone": zone, "until": end} | ({} if head is None else {"head": head})
    lines = [
        question_family.pair(question_family.DECIDED_KIND, **keys),
        f"{f'@{login(to)} ' if to else ''}Decided without waiting: {text.strip()}",
        "",
        f"Why: {why.strip()}",
        f"Not taken: {not_taken.strip()}",
        "",
        f"Reply with a comment starting with `veto` before {end:%Y-%m-%d %H:%M} UTC to reverse it, "
        "adding what you want instead if you like. A later veto still counts and gets a follow-up.",
    ]
    return "\n".join(lines) + "\n"
