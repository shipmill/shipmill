"""Spec 173 slice 15 (S-173-20): `expected.json`, what the last release's listing and tick's items answer for
each case of `cases()`: the JSON record, the text in both views, and tick.json's items. It runs the published
wheel, never this checkout, whose `walk.py` is gone:

    uvx --from shipmill==0.417.0 python tests/fixtures/gate_listing/write.py

Slice 20 (#3636) then changed one answer in the file: #28, which a `found` hold keeps, is the maintainer's
(S-173-32), which that release said was the agent's. #4028 then changed the words of when
#3, handed, and #27, idle, are handed again: they are `taken_again`'s (S-141-2).

`tests/test_s173_listing.py` builds the same cases with v2's types and compares its answers"""

import datetime as dt
import importlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO = "acme/app"
NOW = dt.datetime(2026, 12, 25, 12, tzinfo=dt.UTC)
AT = NOW - dt.timedelta(hours=3)
RETRY = dt.timedelta(hours=24)
SHA = "a" * 40
FLAGS = ("--role", "maintainer=romamo,@acme/leads", "--role", "legal=amy", "--trusted-only")
EXPECTED = Path(__file__).with_name("expected.json")


def reading(number: int, state: str, note: str = "", **more: object) -> dict[str, Any]:
    line = {"number": number, "state": state, "note": note, "title": f"issue {number}", "updated": AT.isoformat()}
    return line | more


TRIAGE = {
    line["number"]: line
    for line in (
        reading(7, "NEW"),
        reading(8, "NEW"),
        reading(9, "NEEDS_PR"),
        # S-094-18: a BLOCKED line names its relations beside its note, which the last release ignored
        reading(
            10,
            "BLOCKED",
            f"waits on {REPO}#7:open",
            title="\x1b[31m of \x9b two  lines " + "that runs on " * 7,
            blocked_by=[f"{REPO}#7"],
        ),
        reading(11, "POSTPONED", "later", parent=f"{REPO}#7"),
        reading(12, "UNBLOCKED"),
        reading(13, "BLOCKED", "waits on acme/lib#4:open", blocked_by=["acme/lib#4"]),
        reading(14, "WITH_PERSON", assignees=["amy"], teams=[]),
        reading(15, "TRIAGED", verdict="opportunity", proposal=True),
        reading(16, "TRIAGED", verdict="opportunity", proposal=True),
        reading(17, "BLOCKED", f"waits on {REPO}#10:open, {REPO}#99:closed", blocked_by=[f"{REPO}#10"]),
        reading(18, "BLOCKED", "project #17: check waits on its work 1 of 2"),
        reading(19, "NEEDS_PR"),
        reading(24, "NEEDS_PR"),
        reading(26, "WITH_PERSON", assignees=["romamo"]),
        reading(27, "UNBLOCKED"),
        reading(28, "NEEDS_PR"),
    )
}
PULLS = (3, 4, 5, 6, 20, 21, 22, 23, 25, 29, 42)
PRS = [
    {"number": 23, "isDraft": True},
    {"number": 20, "labels": [{"name": "role:maintainer"}], "assignees": [{"login": "Romamo"}]},
]
VERDICTS = {
    3: ("BLOCKED", SHA, (f"#3 BLOCKED head={SHA}", "  refused: an open incident: #1", "  behind: origin/main moved")),
    4: ("READY", None, ("#4 READY head=none",)),
}


@dataclass(frozen=True)
class Types:
    """The modules a release declares the listing's types and functions in, and what differs between them"""

    walk: Any  # Walked, Met, Changes, Pull, ListingReads, Verdicts, GateVerdict, Snapshot, listing, ...
    row: Any  # a watch row's type
    records: Any  # Hand, Head, End
    claim: Any
    model: Any  # ItemRef, Walk, Holder, Clause
    session: Callable[[str], Any]
    held: Callable[[str, str, str, int | str | None], Any]
    swept: Callable[[dt.datetime], Any]
    reads: Callable[[Any, Any], Any]  # the readings' roles, from (pull waits, verdicts)
    lines: Callable[[Any, str], list[str]]
    items: Callable[..., Any]  # tick_items, given the snapshot's roles where it takes them
    still: Callable[[Any], Any]


def cases() -> dict[str, dict[str, Any]]:
    """Each case: whether the repo lands, the idle days, whether the walk stopped, and the verdicts' read"""
    return {
        "read": {"lands": True, "idle": 14, "stopped": True, "verdicts": "read"},
        "refused": {"lands": True, "idle": 0, "stopped": True, "verdicts": "refused"},
        "observe": {"lands": False, "idle": 14, "stopped": False, "verdicts": "missing"},
    }


def answers(types: Types) -> dict[str, Any]:
    """What the listing and the tick's items answer in each case, as JSON reads it back"""
    found: dict[str, Any] = {name: answer(types, case) for name, case in cases().items()}
    found["still"] = {
        "items": types.still(types.walk.Snapshot(TRIAGE, FLAGS, NOW.isoformat())).record(),
        "none": types.still(None),
    }
    read: dict[str, Any] = json.loads(json.dumps(found))
    return read


def answer(types: Types, case: dict[str, Any]) -> dict[str, Any]:
    walk, model, records = types.walk, types.model, types.records
    row = types.row
    prs = row("PRS_OPEN", REPO, "#3 #4 #5 #6", True, tuple((n, SHA) for n in (3, 4, 5, 6)))
    new = row("ISSUES", REPO, "NEW #7 #8", True, (), "triage")
    build = row("ISSUES", REPO, "NEEDS_PR #9 #19 #24 #28", True, (), "triage")
    due = row("ISSUES", REPO, "UNBLOCKED #12 #27", True, (), "triage")
    asked = row("NEEDS_DECISION", REPO, "#16 #29", False, (), "answer")
    parked = row("PRS_PARKED", REPO, "WITH_PERSON #20 (@amy); TO_MERGE #21; WAITS_ON #22 (acme/lib#5)", False)
    land = row("LAND_DUE", "#42", "queued", True, (), "land #42")
    plan = row("PLAN_OPEN", REPO, "#60", False)
    dates = row("PLAN_STATE", REPO, "#60 PLAN_OPEN answer_by=2027-01-08; #61 PLAN_REPLACED replaced_by=#60", False)
    into = row("OPPORTUNITY_STATE", REPO, "#15 ACCEPTED_INTO goal=G-4", False)
    rows = (land, prs, parked, asked, new, due, build, plan, dates, into)

    def hand(session: str, **more: Any) -> Any:
        return records.Hand(types.session(session), AT, **more)

    def met(status: str, on: Any, tier: int, **more: Any) -> Any:
        return walk.Met(model.Walk(status), on, tier, **more)

    end = records.End
    claim = types.claim.Claim(
        types.claim.ClaimNumber(12),
        types.claim.Holder("8d6e3a1b-2c4f-4e5d-9a7b-0c1d2e3f4a5b"),
        types.claim.Until(NOW + dt.timedelta(minutes=30)),
    )
    until = NOW + dt.timedelta(hours=1)
    trace = {
        3: met("handed", prs, 3, hand=hand("s3", ended=end.OK)),
        4: met("backoff", prs, 3, hand=hand("s4", ended=end.ERROR, errors=1, until=until)),
        5: met("idle", prs, 3, hand=hand("s5", idle=True, waits=model.ItemRef("acme/lib", 9))),
        6: met("running", prs, 3, hand=hand("s6")),
        7: met("hand", new, 6),
        8: met("hand", new, 6),
        12: met("claimed", due, 6, claim=claim),
        27: met("idle", due, 6, hand=hand("s27", idle=True)),
        9: met("held", build, 6, held=(types.held("questions", "2 wait", "an answer", None),)),
        19: met("held", build, 6, held=(types.held("blocker", "waits on #10", "#10 closes", 10),)),
        24: met("held", build, 6, held=(types.held("blocker", "waits on acme/lib#4", "it closes", "elsewhere"),)),
        28: met("held", build, 6, held=(types.held("found", "a session found it", "the maintainer", "maintainer"),)),
    }
    questions = walk.Questions(2, (16, 29), (9,))
    common = {"rows": rows, "swept": types.swept(NOW - dt.timedelta(hours=1)), "questions": questions}
    stopped = {"item": walk.cut(new, (7,)), "tier": 6, "taken": None, "hand": None, "tiers": (1, 2, 3, 6)}
    whole = {"item": None, "tier": None, "taken": None, "hand": None, "tiers": (1, 2, 3, 4, 5, 6, 7)}
    decided = walk.Walked(**(stopped if case["stopped"] else whole), **common)
    listed = walk.Walked(**(stopped | {"item": new, "tiers": whole["tiers"]}), **common)
    head = records.Head(SHA, "SUCCESS")
    pulls = {n: walk.Pull(head, AT) for n in PULLS}
    changes = walk.Changes("sig", known={"prs": PRS}, pulls=pulls)
    waits = {6: (model.ItemRef(REPO, 7),), 21: (model.ItemRef("acme/lib", 5),)}
    judged = {n: walk.GateVerdict(*v) for n, v in VERDICTS.items()}
    verdicts = {
        "read": walk.Verdicts(judged),
        "refused": walk.Verdicts({}, "pr_gate.py exited 2: gh failed for #3: rate limited"),
        "missing": walk.Verdicts({}),
    }[case["verdicts"]]
    reads = types.reads(waits, verdicts)
    found = walk.listing(REPO, decided, listed, trace, changes, reads, case["lands"], RETRY, case["idle"])
    unmet = {8} if case["stopped"] else {7, 8}  # the tick's own walk stopped at #7, or handed none
    own = {n: seen for n, seen in trace.items() if n not in unmet}
    ticked = types.items(
        decided, own, changes, walk.Snapshot(TRIAGE, FLAGS, AT.isoformat()), waits, case["lands"], case["idle"]
    )
    bare = types.items(decided, {}, changes, None, waits, case["lands"], case["idle"])
    return {
        "json": found.record(),
        "holder": types.lines(found, "holder"),
        "tier": types.lines(found, "tier"),
        "tick": ticked.record(),
        "bare": bare.record(),
    }


def last_release() -> dict[str, Any]:
    walk, model, records, claim = map(
        importlib.import_module,
        ("shipmill.walk", "shipmill.model", "shipmill.domain.gate.gate_records", "shipmill.domain.gate.claim"),
    )

    def held(clause: str, reason: str, clears: str, on: int | str | None) -> Any:
        ref = model.ItemRef(REPO, on) if isinstance(on, int) else None
        return walk.Held(walk.Clause(clause), reason, clears, f"#{on}" if ref else on or "maintainer", ref)

    def items(found: Any, trace: Any, changes: Any, snapshot: Any, waits: Any, lands: bool, idle: int) -> Any:
        return walk.tick_items(REPO, found, trace, changes, snapshot, waits, lands, RETRY, idle, NOW)

    return answers(
        Types(
            walk,
            walk.Finding,
            records,
            claim,
            model,
            str,
            held,
            lambda at: walk.Swept(at, (), None),
            lambda waits, verdicts: walk.ListingReads("/checkout", TRIAGE, FLAGS, waits, verdicts),
            lambda found, view: found.lines(view),
            items,
            lambda snapshot: walk.still_items(REPO, snapshot),
        )
    )


if __name__ == "__main__":
    parts = [
        f"{json.dumps(name)}: {{\n" + ",\n".join(f"{json.dumps(k)}: {json.dumps(v)}" for k, v in part.items()) + "\n}"
        for name, part in last_release().items()
    ]
    EXPECTED.write_text("{\n" + ",\n".join(parts) + "\n}\n", encoding="utf-8")
