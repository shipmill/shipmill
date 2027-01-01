"""#3967 (S-009-40): the JSON Schema of `shipmill status --json`, which `status --schema` prints. Its descriptions are
the reference of each field. The closed values come from the types of `domain.gate.status_report`, so a value added
there is in the schema; a test holds each object's fields against its dataclass"""

from collections.abc import Iterable, Mapping, Sequence
from enum import StrEnum

from shipmill.domain.gate.status_report import (
    GoalState,
    On,
    Releases,
    RunKind,
    Section,
    StatusVerdict,
    StepAction,
    TakenBy,
    WorkKind,
)

type Word = str | int | bool | None | Sequence[Word] | Mapping[str, Word]  # what a schema is written in
type Schema = dict[str, Word]

DIALECT = "https://json-schema.org/draft/2020-12/schema"
TOTAL = "All of them, whatever the limit"
SPLIT = "The total by kind, without the kinds that have none; adds up to it"
FIRST = "The first of them, at most --limit"


def values(kind: Iterable[StrEnum], said: str | None = None) -> Schema:
    found: Schema = {"enum": [one.value for one in kind]}
    return found if said is None else {**found, "description": said}


def text(said: str) -> Schema:
    return {"type": "string", "description": said}


def text_or_null(said: str) -> Schema:
    return {"type": ["string", "null"], "description": said}


def count(said: str) -> Schema:
    return {"type": "integer", "minimum": 0, "description": said}


def flag(said: str) -> Schema:
    return {"type": "boolean", "description": said}


def ref(name: str) -> Schema:
    return {"$ref": f"#/$defs/{name}"}


def or_null(name: str, said: str) -> Schema:
    return {"oneOf": [ref(name), {"type": "null"}], "description": said}


def many(name: str, said: str) -> Schema:
    return {"type": "array", "items": ref(name), "description": said}


def fields(said: str, **properties: Schema) -> Schema:
    """An object with exactly these fields, each always there"""
    return {
        "type": "object",
        "description": said,
        "additionalProperties": False,
        "required": list(properties),
        "properties": properties,
    }


def split(kinds: Iterable[StrEnum]) -> Schema:
    return {
        "type": "object",
        "propertyNames": values(kinds),
        "additionalProperties": {"type": "integer", "minimum": 1},
        "description": SPLIT,
    }


DEFS: Mapping[str, Schema] = {
    "ref": {"type": "string", "pattern": r"^[^/\s]+/[^/#\s]+#[1-9][0-9]*$", "description": "owner/name#N"},
    "time": {"type": "string", "format": "date-time"},
    "run": fields(
        "One thing that runs",
        what=values(RunKind, "session: an agent's session the gate started. workflow: a GitHub workflow run"),
        title=text("What it is and does, in words"),
        refs=many("ref", "The items it was handed, none when it names none"),
        since=or_null("time", "When it started, null when not known"),
        url=text_or_null("The workflow run's page"),
    ),
    "step": fields(
        "One step of the maintainer's",
        ref=or_null("ref", "The item it is about, null for a step about none, which title names"),
        title=text_or_null("The item's title, or what the step is about"),
        action=values(
            StepAction,
            "answer: a question. merge: a pull request to read and merge. approve_promotion: a release waiting to go"
            " to an environment. lift_hold: a hold that stops the factory. accept: a goal's plan, an opportunity, or"
            " an issue an agent found and holds until it is accepted. do: any other step",
        ),
        step=text("How to take it: the command, the link or the words"),
        frees=count("The open items that wait behind it, through any number of links"),
        since=or_null("time", "When its question was asked, null when not known or not a question"),
    ),
    "wait": fields(
        "One open item that waits on something else",
        ref=ref("ref"),
        title=text_or_null("Its title"),
        on=values(
            On,
            "item: another open item, one of the maintainer's steps included. person: an assignee or an author."
            " project: its project is held. change: postponed until a file or a named condition changes. time: a date"
            " or a window. upstream: an item of another repository. nothing: no condition moves it, only a person",
        ),
        waits_for=text_or_null(
            "The item (owner/name#N), login, project's issue, file patterns or date; null when nothing is named"
        ),
    ),
    "work": fields(
        "One piece of work an agent can take",
        ref=or_null("ref", "The item, null for work about none, such as a goal without a plan, which title names"),
        title=text_or_null("The item's title, or what the work is"),
        kind=values(
            WorkKind,
            "land: review a pull request and merge it. triage: decide what an item needs. build: write the change."
            " verify: run an item's check. plan: plan a goal, or write or split a spec",
        ),
        taken_by=values(
            TakenBy,
            "gate: a tick of the gate starts it. session: a session is on it now. nobody: no gate takes it as"
            " things are, so someone starts it by hand",
        ),
    ),
    "goal": fields(
        "An open goal of the direction, docs/product.md",
        id={"type": "string", "pattern": "^G-[1-9][0-9]*$", "description": "Its id in the direction, G-n"},
        title=text("Its outcome, or what a standing measure holds, cut when long"),
        state=values(
            GoalState,
            "written: no project of it is open. planned: one is. overdue: past its date and not reviewed"
            " as of the goals' last read; a review since shows on the next full read. For a standing measure"
            " met, not_met, no_data, or held when it has no measure to read. unread: no read here covers it",
        ),
        reading=text_or_null("The measure's last value"),
        by=text_or_null("Its horizon, a date or a release; null for a standing measure"),
        open_work=or_null("open_work", "The open items triage says serve it; null when this host keeps none of them"),
    ),
    "open_work": fields(
        "The open items that serve a goal", total=count(TOTAL), refs=many("ref", f"{FIRST}, the newest first")
    ),
    "landed": fields(
        "A merged pull request",
        ref=ref("ref"),
        title=text_or_null("Its title, null when the gate kept none"),
        at={**ref("time"), "description": "When it merged"},
    ),
    "problem": fields(
        "Something about the machinery",
        what=text("What it is, in words"),
        fix=text_or_null("The command or the words that clear it, null when nothing has to be done"),
    ),
    "waits_on_you": fields(
        "Steps only the maintainer can take, each one now, the one that frees most first. An item that waits behind"
        " one is in waits_on_others",
        total=count(TOTAL),
        by_action=split(StepAction),
        items=many("step", FIRST),
    ),
    "waits_on_others": fields(
        "Open items that wait on something else, those behind a step of the maintainer's included, the one that holds"
        " most first",
        total=count(TOTAL),
        by_on=split(On),
        items=many("wait", FIRST),
    ),
    "next": fields(
        "Work an agent can take now, in the order the gate takes it",
        total=count(TOTAL),
        by_kind=split(WorkKind),
        items=many("work", FIRST),
    ),
    "running": many("run", "What runs now: the gate's sessions, and on a live read (--fresh) the workflow runs"),
    "goals": many("goal", "The direction's open goals, in its order; none without a direction"),
    "last_landed": or_null("landed", "The newest pull request the gate saw merge; null when it recorded none"),
    "releases": values(
        Releases,
        "off: turned off in the config, by choice. none: the repository has no release policy or workflow. ok: nothing"
        " is wrong. problem: a fault, which machinery.problems names. unread: no read here covers them",
    ),
    "machinery": fields(
        "The gate, its App, the installed shipmill, the checkout, the releases and the environments",
        ok=flag("Whether problems is empty"),
        problems=many("problem", "What stops the factory or breaks what it delivers, each a reason for STUCK"),
        notices=many("problem", "Worth knowing, never a verdict, such as a newer shipmill release"),
    ),
    "complete": flag("Whether every part was read and every open item is placed"),
    "unread": {
        "type": "array",
        "items": {"type": "string"},
        "description": "The parts no read on this host covers; `status --fresh` reads every one",
    },
}
HEAD: Mapping[str, Schema] = {
    "ok": {"const": True, "description": "Always true; a refusal prints ok false and its refusals instead"},
    "command": {"const": "status", "description": "The command that answered"},
    "repo": text("owner/name"),
}


def whole() -> Schema:
    """The whole answer. Each open item is counted once, in waits_on_you, waits_on_others, next, folded or unplaced"""
    return fields(
        "The whole answer. Each open item is counted exactly once, whatever the limit: in waits_on_you,"
        " waits_on_others, next, folded or unplaced",
        **HEAD,
        verdict=values(
            StatusVerdict,
            "The first that holds. STUCK: machinery.problems is not empty. WAITS_ON_YOU: waits_on_you is not empty."
            " WORKING: running is not empty. READY: next is not empty. IDLE: nothing to do, and complete. UNKNOWN:"
            " nothing found, but not complete",
        ),
        summary=text("The verdict's reason in one line"),
        action=flag(
            "Whether something waits to be done, by the maintainer or an agent: machinery.problems, waits_on_you or"
            " next is not empty. The command then exits 1"
        ),
        **{section.value: ref(section.value) for section in Section},
        complete=ref("complete"),
        unread=ref("unread"),
        folded=count("Open issues left out because the open pull request that closes them is counted instead"),
        unplaced=count("Open items no read has placed yet; complete is false while there are any"),
        oldest_fact_at=or_null("time", "When the oldest fact used here was read; null when nothing was"),
    )


def section(named: Section) -> Schema:
    """What `--section` prints for one part"""
    return fields(
        f"The answer of `status --section {named.value}`: that part alone, with the totals of the whole answer",
        **HEAD,
        **{named.value: ref(named.value)},
        complete=ref("complete"),
        unread=ref("unread"),
    )


def schema() -> Schema:
    return {
        "$schema": DIALECT,
        "title": "shipmill status",
        "oneOf": [whole(), *(section(one) for one in Section)],
        "$defs": dict(DEFS),
    }
