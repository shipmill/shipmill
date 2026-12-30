"""Spec 173 slice 10 (S-173-14): `expected.json`, what the last release's start predicate, item
identity, waits and start record parse answer for each case of `cases()`. It runs the published
wheel, never this checkout, whose old modules are gone:

    uvx --from shipmill==0.415.1 python tests/fixtures/start_predicate/write.py

Slice 20 (#3636) then changed one answer in the file: an issue a `found` hold keeps is the maintainer's in
`status` (S-173-32), which that release said was people's. #3922 changed another: the maintainer's
recorded acceptance clears that hold (S-165-6), where that release said a `+1` on the issue.

`tests/test_s173_start.py` puts the same cases to `domain.gate`."""

import datetime as dt
import importlib
import itertools
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

REPO = "acme/app"
NOW = "2026-12-25T12:00:00+00:00"
LATER, EARLIER = "2026-12-26T12:00:00Z", "2026-12-24T12:00:00Z"
EXPECTED = Path(__file__).with_name("expected.json")


def hold(kind: str, on: str, state: str = "open", **more: object) -> dict[str, object]:
    return {"kind": kind, "on": on, "state": state, "until": None, "vetoed": None, "pr": None, **more}


HOLDS = {
    "blocker": hold("blocker", f"{REPO}#10"),
    "blocker closed": hold("blocker", f"{REPO}#10", "closed"),
    "blocker cased": hold("blocker", "Acme/App#10"),
    "blocker elsewhere": hold("blocker", "acme/lib#4"),
    "base": hold("blocker", f"{REPO}#11", pr="#12"),
    "base twin": hold("blocker", f"{REPO}#13", pr="#12"),
    "base elsewhere": hold("blocker", "acme/lib#11", pr="#12"),
    "base unopened": hold("blocker", f"{REPO}#14", pr="#15"),
    "spec": hold("spec", f"{REPO}#20"),
    "spec merged": hold("spec", f"{REPO}#20", "merged"),
    "revert": hold("revert", f"{REPO}#30"),
    "revert elsewhere": hold("revert", "acme/lib#30"),
    "window": hold("veto", f"{REPO}#40", "merged", until=LATER),
    "window over": hold("veto", f"{REPO}#40", "merged", until=EARLIER),
    "vetoed": hold("veto", f"{REPO}#41", "merged", vetoed="amy"),
    "found": hold("found", f"{REPO}#7"),
}
# each a set of facts: list read's blockers [repo, number, closed, source], and the rest by name
FACTS: dict[str, dict[str, Any]] = {
    "none": {},
    "listed": {"blockers": [[REPO, 10, False, "relation"], ["acme/lib", 9, False, "line"], [REPO, 8, True, "line"]]},
    "opened": {"opened": [12]},
    "asked pull": {"opened": [12], "asked_items": [12]},
    "asked issue": {"opened": [12], "asked_items": [11]},
    "claimed": {"claim": 7},
    "another claimed": {"claim": 8},
    "limits": {"asked": [1, [5, 6]], "wip": [2, [1, 2], 0], "held": [90, 91]},
    "room": {"wip": [3, [1], 1]},
    "all": {
        "blockers": [[REPO, 10, False, "line"], [REPO, 11, False, "relation"]],
        "opened": [12],
        "asked_items": [12, 11],
        "claim": 7,
        "asked": [2, [5, 6]],
        "wip": [1, [], 1],
        "held": [90],
    },
}


def cases() -> Iterator[tuple[str, tuple[str, ...], str]]:
    """Every single hold under every set of facts, and every pair under three of them"""
    for facts in FACTS:
        yield f"no hold / {facts}", (), facts
        for name in HOLDS:
            yield f"{name} / {facts}", (name,), facts
    for one, two in itertools.combinations(HOLDS, 2):
        for facts in ("opened", "asked pull", "all"):
            yield f"{one} + {two} / {facts}", (one, two), facts


# the start records' parse: whole `start` objects of a row
RECORDS: dict[str, object] = {
    "none": {},
    "every hold": {
        "7": {"unheld": "NEEDS_PR", "holds": list(HOLDS.values())},
        "9": {"unheld": "UNBLOCKED", "holds": []},
    },
    "a list": [],
    "a word for a number": {"x": {"unheld": "NEEDS_PR", "holds": []}},
    "a zero number": {"07": {"unheld": "NEEDS_PR", "holds": []}},
    "no holds": {"7": {"unheld": "NEEDS_PR"}},
    "a key more": {"7": {"unheld": "NEEDS_PR", "holds": [], "more": 1}},
    "holds no list": {"7": {"unheld": "NEEDS_PR", "holds": {}}},
    "another state": {"7": {"unheld": "BLOCKED", "holds": []}},
    "a state no text": {"7": {"unheld": ["NEEDS_PR"], "holds": []}},
    "a hold short of keys": {"7": {"unheld": "NEEDS_PR", "holds": [{"kind": "blocker"}]}},
    **{
        f"a hold's {key} {value!r}": {"7": {"unheld": "NEEDS_PR", "holds": [{**HOLDS["base"], key: value}]}}
        for key, value in (
            ("kind", "label"),
            ("state", "gone"),
            ("on", "#10"),
            ("until", 3),
            ("until", "soon"),
            ("until", "2026-12-26T12:00:00"),
            ("vetoed", ""),
            ("pr", 12),
            ("pr", "12"),
        )
    },
}
# the walk's rows: state, subject, detail
ROWS = (
    ("ISSUES", REPO, "NEEDS_PR #7 #9"),
    ("ISSUES", REPO, "NEEDS_PR #7 #7"),
    ("ISSUES", REPO, "UNBLOCKED #7 stack on #12 stack on #14"),
    ("ISSUES", REPO, "UNBLOCKED #7 stack on"),
    ("ISSUES", REPO, "UNBLOCKED stack on #12"),
    ("ISSUES", REPO, "SPEC_UNSPLIT S-173 The gate (docs/specs/173.md): said"),
    ("ISSUES", REPO, "UPGRADE_PENDING"),
    ("ISSUES", REPO, "NEEDS_PR #07"),
    ("ISSUES", REPO, f"NEEDS_PR #{10**18}"),
    ("PRS_OPEN", REPO, "#12 #13"),
    ("PRS_OPEN", REPO, ""),
    ("AGENT_DRAFT", REPO, "#20"),
    ("VETOED", REPO, "#21"),
    ("LAND_DUE", "#5", "the land window is open"),
    ("LAND_DUE", REPO, "the land window is open"),
    ("INCIDENT_OPEN", "#60", "open 2 h"),
    ("BOT_FAILED", REPO, "#3"),
)
NOTES = (
    ("BLOCKED", f"waits on {REPO}#11:open, {REPO}#12:closed, acme/lib#2:OPEN, acme/lib#3:merged"),
    ("BLOCKED", f"{REPO}#11:unknown, {REPO}#11:open, {REPO}#13:not_planned"),
    ("IN_PROGRESS", "#9:open #10:merged #8:draft #9:open acme/lib#4:open"),
    ("AGENT_DRAFT", "#9:draft"),
    ("AGENT_DRAFT_HELD", "#9:open(part)"),
    ("NEEDS_PR", f"{REPO}#11:open #9:open"),
)
BRANCHES = ("feat/10-base", "-x", "/x", "a..b", "a//b", "a b", "a@{b", "base.lock", "x/", "x.", "")
KEYS = ("ISSUES NEEDS_PR #7", "PRS_OPEN #12", "0123456789abcdef", "ISSUES #", "issues #7")


def last_release() -> dict[str, Any]:
    """Each case's answer by the modules the last release had"""
    start, walk, findings, records, item_list, claims, model, triage, errors = (
        importlib.import_module(f"shipmill.{name}")
        for name in (
            "start",
            "walk",
            "findings",
            "item_records",
            "item_list",
            "claim_lease",
            "model",
            "domain.gate.triage_line",
            "domain.errors",
        )
    )
    now = dt.datetime.fromisoformat(NOW)

    def facts_of(given: dict[str, Any]) -> Any:
        claim = None
        if "claim" in given:
            until = claims.Until(now + dt.timedelta(minutes=30))
            claim = claims.Claim(claims.ClaimNumber(given["claim"]), claims.Holder("someone"), until)
        blockers = tuple(
            item_list.Blocker(repo, n, closed, None, item_list.Source(source))
            for repo, n, closed, source in given.get("blockers", ())
        )
        return start.Facts(
            REPO,
            {7: blockers} if blockers else {},
            claim,
            start.Asked(given["asked"][0], tuple(given["asked"][1])) if "asked" in given else None,
            frozenset(given.get("opened", ())),
            frozenset(given.get("asked_items", ())),
            start.Room(given["wip"][0], tuple(given["wip"][1]), given["wip"][2]) if "wip" in given else None,
            tuple(given.get("held", ())),
        )

    def said(call: Any) -> object:
        try:
            return call()
        except errors.ShipmillError as exc:
            return f"refused: {exc}"

    ref = model.ItemRef(REPO, 7)
    holders = {model.ItemRef(REPO, 10): model.Holder.PEOPLE, model.ItemRef(REPO, 20): model.Holder.MAINTAINER}
    held: dict[str, object] = {}
    for name, named, given in cases():
        ((_, record),) = start.parse_start({"7": {"unheld": "UNBLOCKED", "holds": [HOLDS[n] for n in named]}})
        candidate, facts = start.Candidate(7, record), facts_of(FACTS[given])
        found = start.holds(candidate, facts, now)
        took = start.take(start.IssueTake(ref, True, candidate=candidate, facts=facts), now, holders)
        answer: dict[str, object] = {
            "holds": [[h.clause.value, h.reason, h.clears, h.holder, h.on and str(h.on)] for h in found],
            "who": [b.who.value for b in took.because],
            "answer": took.answer.value,
        }
        if found:
            status = walk.held_status(found, model.Holder.PEOPLE, None, REPO)
            answer["status"] = [status.reason, status.own.value, status.clause.clause.value, status.clause.on]
        held[name] = answer

    def row(state: str, subject: str, detail: str) -> dict[str, object]:
        item = findings.Finding(state, subject, detail, True)
        return {
            "key": walk.item_key(item),
            "subjects": walk.subjects(item),
            "claimable": walk.claimable(item),
            "stack_on": walk.stack_on(item),
            "subject_key": walk.subject_key(item, 7),
            "cut": walk.cut(item, (7,)).detail,
        }

    return {
        "held": held,
        "records": {
            name: said(lambda r=record: start.start_json(start.parse_start(r))) for name, record in RECORDS.items()
        },
        "rows": [row(*given) for given in ROWS],
        "notes": [
            [str(r) for r in records.waits_on(REPO, triage.TriageIssue(1, state, note))] for state, note in NOTES
        ],
        "branches": {name: start.safe_branch(name) for name in BRANCHES},
        "keys": {key: walk.hand_subject(key) for key in KEYS},
    }


if __name__ == "__main__":
    found = last_release()
    parts = []
    for part, value in found.items():
        rows = value.items() if isinstance(value, dict) else None
        lines = [f"{json.dumps(k)}: {json.dumps(v)}" for k, v in rows] if rows else [json.dumps(v) for v in value]
        opened, closed = ("{", "}") if rows else ("[", "]")
        parts.append(f"{json.dumps(part)}: {opened}\n" + ",\n".join(lines) + f"\n{closed}")
    EXPECTED.write_text("{\n" + ",\n".join(parts) + "\n}\n", encoding="utf-8")
