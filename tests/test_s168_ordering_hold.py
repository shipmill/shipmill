"""Spec 168 (#3304): a build left unstarted for an ordering rule the start predicate doesn't read
waits on the build in progress through `shipmill wait`, and the walk ends an ISSUES subject's hand
once what it depends on closed after the hand, as spec 137 ends a pull request's"""

import contextlib
import datetime as dt
import io
import re
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

from shipmill import item_rules
from shipmill.findings import Finding
from shipmill.gate import Action, state_dir
from shipmill.gitrepo import Git
from shipmill.item_list import Blocker, Listed, Listing
from shipmill.model import Action as TakeAction
from shipmill.model import Answer, ItemRef, Take
from shipmill.start import (
    Candidate,
    Clause,
    Hold,
    HoldState,
    IssueTake,
    Kind,
    Start,
    clauses,
    gather,
    holds,
    parse_start,
    take,
)
from shipmill.walk import Changes, Hand, Handed, ListedMark, Pick, Swept, Walked, due_items, freed_issue, walk

from .test_app_gh import Host
from .test_chains import Forge
from .test_chains import ch as ch  # noqa: F401  (the fixture)
from .test_gate import FakeClaude
from .test_gate_walk import NOW, tick
from .test_gate_walk import checkout as checkout  # noqa: F401  (the fixture)
from .test_progress_wait import Chains, Item, shipmill
from .test_progress_wait import as_app as as_app  # noqa: F401  (the fixture)
from .test_progress_wait import host as host  # noqa: F401  (the fixture)
from .test_state_from_labels import Listed4, item, listing

ROOT = Path(__file__).resolve().parent.parent
REPO = "romamo/demo"
RETRY = dt.timedelta(hours=24)
HANDED_AT = NOW - dt.timedelta(hours=1)  # B's hand, within retry_hours of NOW
READY = Start("NEEDS_PR")


def build_row(*records: tuple[int, Start]) -> Finding:
    """tier 6's build row of these candidates, as watch_state.py prints it (S-130-11)"""
    return Finding(
        "ISSUES", REPO, "NEEDS_PR " + " ".join(f"#{n}" for n, _ in records), True, (), "triage", start=records
    )


def blocked_row(*records: tuple[int, Start]) -> Finding:
    return Finding("ISSUES_OPEN", REPO, "BLOCKED " + " ".join(f"#{n}" for n, _ in records), False, start=records)


def waits_on(number: int, state: HoldState) -> Start:
    return Start("NEEDS_PR", (Hold(Kind.BLOCKER, f"{REPO}#{number}", state),))


# -- S-168-1, S-168-2: the skills


def text(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def test_s168_1_spec_gate_dispatch_the_build_names_the_ordering_rule_and_its_wait() -> None:
    gate = text("skills/github-issue-triage/references/spec-gate.md")
    dispatch = gate.split("### Dispatch the build", 1)[1].split("\n## ", 1)[0]
    [bullet] = [line for line in dispatch.splitlines() if "An ordering rule the gate doesn't read" in line]
    assert bullet.startswith("- **An ordering rule the gate doesn't read:**")
    assert "wait <left> --on <owner/repo#building>" in bullet
    assert "the build issue in progress, never its pull request" in bullet
    assert "spec 166 section 12" in bullet
    assert '[comments.md](comments.md)\'s "Name the item it waits on for the gate"' in bullet
    # the section it points to is there to follow
    assert "Name the item it waits on for the gate" in text("skills/github-issue-triage/references/comments.md")


def test_s168_2_both_skills_state_the_case_and_point_to_the_bullet() -> None:
    resolve = text("skills/github-issue-resolve/SKILL.md")
    [said] = [p for p in resolve.split("\n\n") if "spec 168, D-222" in p]
    assert "wait <left> --on <owner/repo#building>" in said and "never its pull request" in said
    assert "spec 166 section 12" in said
    assert '"An ordering rule the gate doesn\'t read"' in said
    assert "(../github-issue-triage/references/spec-gate.md#dispatch-the-build)" in said

    triage = text("skills/github-issue-triage/SKILL.md")
    [step] = [
        p for p in triage.split("\n\n") if p.startswith("Whether build work starts is the gate's start predicate")
    ]
    assert "spec 166 section 12" in step and "shipmill wait <left> --on <owner/repo#building>" in step
    assert "never prose alone" in step
    assert 'spec-gate.md, Dispatch the build, "An ordering rule the gate doesn\'t read"' in step


# -- S-168-6: the decision


def test_s168_6_d222_refines_d186_with_the_rule_under_the_decision() -> None:
    log = text("docs/decisions.md")
    entry = log.split("## D-222:", 1)[1].split("\n## ", 1)[0]
    rule = next(line for line in entry.splitlines() if line.startswith("- Rule: "))
    assert "refines D-186" in rule and "shipmill wait <left> --on <the build issue in progress>" in rule
    assert "never naming its pull request" in rule
    spec = text("docs/specs/168-ordering-hold-links-build.md")
    decision = spec.split("### The decision", 1)[1].split("\n## ", 1)[0]
    assert "D-222 refines D-186" in decision


# -- S-168-3: `shipmill wait` against a fake forge, read by the start predicate

A, B = 7, 5  # B is #5: the gh stand-in posts the hold comment on #5


class ForgeChains(Chains):
    """chains.py run in process against the fake forge, as `shipmill wait` runs it, in place of
    the stand-in that prints set answers"""

    def __init__(self, module: ModuleType, forge: Forge) -> None:
        super().__init__()
        self.module, self.forge = module, forge

    def __call__(self, cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        self.calls.append(cmd[2:])
        out = io.StringIO()
        forge = self.forge
        with contextlib.redirect_stdout(out):
            code: int = self.module.main(
                cmd[2:],
                run=forge,
                write=forge,
                edit=forge.edit,
                comment=forge.comment,
                label=forge.write_label,
                wait=forge.post_wait,
                delete=forge.delete,
            )
        return subprocess.CompletedProcess(cmd, code, out.getvalue(), "")


def candidate_of(forge: Forge, number: int) -> Candidate:
    """The issue's start record as triage builds it from its blocked-by relations on the forge"""
    owner, name = REPO.split("/")
    node = forge.item(forge.issues[(owner, name, number)], native=True)
    found = []
    for related in node["blockedBy"]["nodes"]:
        on_owner, on_name = related["repository"]["nameWithOwner"].split("/")
        found.append(item_rules.start_hold("blocker", (on_owner, on_name, related["number"]), related["state"]))
    state = "BLOCKED" if any(h["state"] == "open" for h in found) else "NEEDS_PR"
    record = item_rules.start_record(state, "NEEDS_PR", found)
    [(n, start)] = parse_start({str(number): record})
    return Candidate(n, start)


def take_of(forge: Forge, number: int) -> Take:
    return take(
        IssueTake(ItemRef(REPO, number), True, candidate=candidate_of(forge, number), facts=gather(REPO, (), ())), NOW
    )


def test_s168_3_the_wait_holds_b_on_a_while_a_is_open_and_frees_it_once_a_closes(
    ch: ModuleType,  # noqa: F811
    host: Host,  # noqa: F811
    as_app: tuple[Path, Path],  # noqa: F811
    capsys: pytest.CaptureFixture[str],
) -> None:
    root, key = as_app
    forge = Forge(ch)
    forge.add(f"{REPO}#{A}")
    forge.add(f"{REPO}#{B}")
    # both build issues have every dependency closed: the predicate takes each, so both are handed at once
    for n in (A, B):
        found = take_of(forge, n)
        assert (found.answer, found.action) == (Answer.YES, TakeAction.BUILD)

    item_ = Item(items={(REPO, A): (True, False), (REPO, B): (True, False)})
    chains = ForgeChains(ch, forge)
    why = "spec 166 section 12: one build at a time, after #7"
    assert shipmill(root, host, item_, ["wait", str(B), "--on", f"{REPO}#{A}", "--why", why], key, chains) == 0
    capsys.readouterr()
    assert [c[:5] for c in chains.calls] == [["link", f"{REPO}#{B}", "--blocked-by", f"{REPO}#{A}", "--by-wait"]]
    assert forge.writes() == ["addBlockedBy"] and len(item_.writes) == 1  # the relation and the hold comment
    writes = (list(forge.calls), list(item_.writes))

    held = holds(candidate_of(forge, B), gather(REPO, (), ()), NOW)
    assert clauses(held) == (Clause.BLOCKER,) and held[0].on == ItemRef(REPO, A)
    found = take_of(forge, B)
    assert found.answer is Answer.NO and [(b.clause, b.on) for b in found.because] == [("blocker", ItemRef(REPO, A))]
    assert take_of(forge, A).answer is Answer.YES  # the wait wrote nothing on A

    forge.issues[("romamo", "demo", A)]["state"] = "CLOSED"  # A's pull request merged
    found = take_of(forge, B)
    assert (found.answer, found.action, found.because) == (Answer.YES, TakeAction.BUILD, ())
    assert (list(forge.calls), list(item_.writes)) == writes  # no other write on B


# -- S-168-4: the walk hands B on the first walk after A closes, within retry_hours


@pytest.mark.parametrize("walked_while_open", [False, True], ids=["first-walk-after-the-close", "a-walk-between"])
def test_s168_4_a_tick_launches_b_once_a_closes_within_retry_hours_and_not_before(
    checkout: Git,  # noqa: F811
    walked_while_open: bool,
) -> None:
    claude = FakeClaude()
    both = build_row((A, READY), (B, READY))
    source = Listed4({6: [both]}, listed=listing(item(A), item(B)))
    first = tick(checkout, source, NOW, claude=claude)
    assert first.action is Action.LAUNCH and first.work == (both,)  # handed at once
    (state_dir(checkout) / "gate.json").unlink()  # the session built A and waited B on it, then ended

    waited = NOW + dt.timedelta(minutes=10)
    if walked_while_open:
        source.tiers = {6: [blocked_row((B, waits_on(A, HoldState.OPEN)))]}  # A is in progress
        source.listed = listing(item(A), item(B, updated=waited, blockers=(Blocker(REPO, A, False, None),)))
        source.signature = "waited"
        while_open = tick(checkout, source, NOW + dt.timedelta(minutes=20), claude=claude)
        assert while_open.action is not Action.LAUNCH

    closed = NOW + dt.timedelta(minutes=34)
    source.tiers = {6: [build_row((B, waits_on(A, HoldState.CLOSED)))]}
    source.listed = listing(item(B, updated=waited, blockers=(Blocker(REPO, A, True, closed),)))
    source.signature = "closed"
    after = tick(checkout, source, closed + dt.timedelta(minutes=5), claude=claude)
    assert after.action is Action.LAUNCH, after  # not UNCHANGED naming B
    assert [f.detail for f in after.work] == [f"NEEDS_PR #{B}"]


def walked(row: Finding, listed: Listing | None, hand: Hand) -> Walked:
    source = Listed4({6: [row]}, listed=listed or Listing({}))
    pick = None if listed is None else Pick(source.listing, None, always=True)
    handed = Handed({f"ISSUES NEEDS_PR #{B}": hand})
    return walk(source, Changes("sig"), Swept(NOW, (), None), handed, NOW, RETRY, True, pick=pick)


def blockers(*closes: dt.datetime | None) -> tuple[Blocker, ...]:
    return tuple(Blocker(REPO, 10 + i, at is not None, at) for i, at in enumerate(closes))


def test_s168_4_several_dependencies_free_the_hand_once_all_closed_the_latest_after_it() -> None:
    hand = Hand("s", HANDED_AT)
    row = build_row((B, READY))
    after, before = HANDED_AT + dt.timedelta(minutes=34), HANDED_AT - dt.timedelta(hours=2)
    found = walked(row, listing(item(B, blockers=blockers(before, after))), hand)
    assert found.item == row and found.taken is None
    # one still open: the predicate's blocker clause holds it, no item
    found = walked(row, listing(item(B, blockers=blockers(after, None))), hand)
    assert found.item is None and dict(found.held)[B][0].clause is Clause.BLOCKER


def test_s168_4_due_items_names_an_issue_whose_dependencies_freed_its_hand() -> None:
    """A listed.json written after the close (a walk that handed nothing from tiers 4 and 6) still
    has the walk read tier 6 for the freed hand"""
    closed = HANDED_AT + dt.timedelta(minutes=34)
    freed = listing(item(B, blockers=(Blocker(REPO, A, True, closed),)))
    pick = Pick(lambda: freed, ListedMark(closed + dt.timedelta(minutes=1), frozenset({B})))
    hands = Handed({f"ISSUES NEEDS_PR #{B}": Hand("s", HANDED_AT)})
    assert due_items(freed, pick, hands, NOW, RETRY, 3, {}) == (B,)
    later = Handed({f"ISSUES NEEDS_PR #{B}": Hand("s", closed + dt.timedelta(minutes=1))})
    assert due_items(freed, pick, later, NOW, RETRY, 3, {}) == ()


# -- S-168-5: no qualifying close, held within retry_hours as before


@pytest.mark.parametrize(
    "listed",
    [
        listing(item(B, blockers=blockers(HANDED_AT - dt.timedelta(minutes=5), HANDED_AT))),
        listing(item(B)),
        None,  # no list read: nothing to read the closes from
    ],
    ids=["closed-before-the-hand", "no-dependency", "no-list-read"],
)
def test_s168_5_an_issue_with_no_close_after_its_hand_stays_held(listed: Listing | None) -> None:
    row = build_row((B, READY))
    found = walked(row, listed, Hand("s", HANDED_AT))
    assert found.item is None and found.taken == row and found.subject == f"ISSUES NEEDS_PR #{B}"


def test_s168_5_freed_issue_reads_only_a_close_after_the_hand() -> None:
    hand = Hand("s", HANDED_AT)
    listed = Listed(B, item(B).kind, "b", NOW, item(B).labels)
    assert not freed_issue(hand, None) and not freed_issue(hand, listed)
    assert not freed_issue(hand, item(B, blockers=blockers(HANDED_AT)))
    assert not freed_issue(hand, item(B, blockers=(Blocker(REPO, A, True, None),)))
    assert freed_issue(hand, item(B, blockers=blockers(HANDED_AT + dt.timedelta(seconds=1))))
    assert re.search(r"S-061-3", freed_issue.__doc__ or "")
