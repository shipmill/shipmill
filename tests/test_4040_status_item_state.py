"""#4040 (spec 009, S-009-66 to S-009-69): `status` takes an open item's state and holder from the derivation
`items show` uses, over the same facts of the item cache, so what a session did while it runs shows before the gate's
next walk. The walk, its sweep and triage's readings place an item only where the cache keeps no facts of it, or
older ones; a hand given for an item's earlier state gives no retry for its present one; and `unplaced` names the
items no read here places. None of it adds a call to GitHub."""

import dataclasses
import datetime as dt
from collections.abc import Iterator, Sequence
from pathlib import Path

import jsonschema
import pytest

from shipmill.commands import status
from shipmill.commands.item_read import ReadSettings, kept_rules
from shipmill.domain.author import Association, Author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import End, Hand, Handed
from shipmill.domain.gate.gate_session import GateSession
from shipmill.domain.gate.kept_report import Kept, KeptReport, KeptWalk, Open
from shipmill.domain.gate.status_report import Report, StepAction, UnplacedItems
from shipmill.domain.gate.status_schema import DEFS, schema
from shipmill.domain.gate.taken_again import Again, AgainOn
from shipmill.domain.gate.triage_line import issue_of
from shipmill.domain.gate.watch_row import WatchRow, made
from shipmill.domain.items import item, item_marks, item_rules
from shipmill.domain.items.change import Commented
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import ItemFacts, MergeState, PullFacts, Rollup
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.items.listing import Listed, Listing
from shipmill.domain.items.source import Known
from shipmill.domain.items.triage_shown import TriageRow
from shipmill.domain.items.walk import GateRecord
from shipmill.domain.marks import plan_marks
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_facts
from shipmill.ops import item_answer, status_items
from shipmill.ops.status_facts import TO_MERGE, Shown, together
from shipmill.ops.status_report import Pull, report
from shipmill.policy.triage_settings import TriageSettings
from shipmill.store.answers import ANSWER_AGE
from shipmill.store.cache import Cache, NoReads
from shipmill.store.gate_records import HANDED, save_handed
from shipmill.store.kept_report import save_report
from shipmill.views.status import answer as answer_text

from . import pairs, threads, triage_rules, verdicts
from . import test_4005_section_matches_whole as s4005
from . import test_s165_self_found_hold as s165
from . import test_s169_status as harness
from .test_3843_status_from_kept import GATED, gate_here, no_live
from .test_3967_status_answer import where
from .test_s158_item_cache import HEAD_A, LOCAL, T0, Clock, Forge, iso
from .test_s158_triage_facts import BOT, NODES
from .test_status_picture import facts as picture
from .test_status_picture import gate

REPO = "o/r"
OWNER = Author("amy", Association.OWNER)
MINUTE, HOUR, DAY = dt.timedelta(minutes=1), dt.timedelta(hours=1), dt.timedelta(days=1)
WALKED = T0 - HOUR  # the gate's last walk and triage's reading, before the session's writes
NOW = T0 + 4 * MINUTE
TRIAGED, BUILT, PULLED, ANSWERED = 10, 11, 12, 13
EVERY = (TRIAGED, BUILT, PULLED, ANSWERED)


def ref(number: int, repo: str = REPO) -> ItemRef:
    return ItemRef(repo, number)


def implement(repo: str = REPO) -> item.Remark:
    return threads.remark(verdicts.verdict("implement", repo=repo), OWNER, T0 - 10 * MINUTE, repo=repo)


def issue(number: int, repo: str = REPO, **fields: object) -> ItemFacts:
    return ItemFacts(ref(number, repo), Kind.ISSUE, title=f"issue {number}", updated_at=iso(T0), author=OWNER, **fields)  # type: ignore[arg-type]


def since() -> tuple[ItemFacts, ...]:
    """The four items as a session's writes left them: an issue triaged since, an issue whose pull request opened
    since, that pull request, and an issue whose question was answered since"""
    linked = item.LinkedPull(PULLED, item.PullState.OPEN, item.PullLink.WHOLE, author=OWNER)
    head = PullFacts(HEAD_A, "main", False, MergeState.CLEAN, Rollup.SUCCESS)
    pull = ItemFacts(ref(PULLED), Kind.PULL, title="pull 12", updated_at=iso(T0), pull=head, author=OWNER)
    answered = item_facts.issue_facts(NODES["answered, a second question withdrawn"], ("o", "r"), BOT)
    return (
        issue(TRIAGED, comments=(implement(),)),
        issue(BUILT, comments=(implement(),), closes=(ref(PULLED),), pulls=(linked,)),
        pull,
        dataclasses.replace(answered, ref=ref(ANSWERED), updated_at=iso(T0)),
    )


def rules() -> item_rules.TriageRules:
    return item_rules.TriageRules(item_rules.Setup(bot_login=BOT), triage_rules.Answers(), DAY)


@pytest.fixture
def cache(tmp_path: Path) -> Iterator[Cache]:
    forge = Forge()
    for one in since():
        forge.put(one)
    found = Cache(tmp_path / "shipmill", forge, Clock(NOW), listed_mounts=LOCAL)
    found.read([ref(n) for n in EVERY], max_age=DAY)
    yield found
    found.close()


def known_of(cache: Cache) -> status_items.KnownOf:
    def of(refs: Sequence[ItemRef]) -> dict[ItemRef, Known]:
        return {r: k for r in refs if (k := cache.known(r)) is not None}

    return of


def cached(cache: Cache) -> dict[int, status_items.CachedReading]:
    """What `status` reads of the open items from the cache, as `commands.status.item_readings` reads it"""
    known = status_items.gathered([ref(n) for n in EVERY], known_of(cache), BOT)
    return status_items.readings(known, GateRecord(), NOW, rules(), REPO, BOT)


def shown(cache: Cache, number: int) -> tuple[str | None, str | None]:
    """The state and holder `items show N` gives"""
    graph = item_answer.answer(
        cache,
        ref(number),
        GateRecord(),
        rules(),
        NOW,
        DAY,
        start_of=lambda derivation: lambda facts: None,
        listed=cache.refresh,
        later=ANSWER_AGE,
        open_age=DAY,
    )
    node = graph.nodes[ref(number)]
    return node.state, None if node.holder is None else node.holder.value


def row(number: int, state: str) -> TriageRow:
    fields = {"tier": None, "place": None, "holder": "agent", "step": None}
    return TriageRow.of({"number": number, "state": state, "title": f"issue {number}", "note": "", **fields})


def listed(number: int, kind: Kind = Kind.ISSUE) -> Listed:
    return Listed(number, kind, f"{'pull' if kind is Kind.PULL else 'issue'} {number}", T0, Labels.of(()))


# the walk's and triage's record, kept before the session's writes: #10 new, #11 to build, #13 asks the maintainer
BEFORE = KeptReport(
    WALKED,
    (made("NEEDS_DECISION", REPO, f"#{ANSWERED}", "answer it", named=(ANSWERED,)),),
    (row(TRIAGED, "NEW"), row(BUILT, "NEEDS_PR"), row(ANSWERED, "NEEDS_DECISION")),
    (),
    None,
)
LISTED = Open(T0, Listing({n: listed(n, Kind.PULL if n == PULLED else Kind.ISSUE) for n in EVERY}), {})


def placed(found: Shown, **changes: object) -> Report:
    """The answer over the facts put together, as `status` reads them"""
    return report(
        picture(
            *found.rows,
            repo=REPO,
            issues=[issue_of(r) for r in found.issues],
            pulls=list(found.pulls),
            unplaced={n: LISTED.listing.items[n].kind for n in found.unplaced},
            apart=found.apart,
            **changes,
        )
    )


# -- S-009-66 -------------------------------------------------------------------------------------------------


def test_s009_66_status_reads_the_state_items_show_gives(cache: Cache) -> None:
    # D-270: status and items show share the state; status keeps spec 149's holder, items show works its own out
    # from the item's conditions (D-268), so the two may name different holders
    found = cached(cache)
    assert {n: r.state for n, r in found.items()} == {n: shown(cache, n)[0] for n in EVERY}
    assert {n: r.state for n, r in found.items()} == {
        TRIAGED: "NEEDS_PR",
        BUILT: "IN_PROGRESS",
        PULLED: None,  # in no waiting row: to land
        ANSWERED: "DECIDED",
    }


def test_s009_66_status_places_each_item_by_the_state_the_item_cache_gives(cache: Cache) -> None:
    walked = placed(together(REPO, Kept(BEFORE, open=LISTED)))
    assert where(walked) == {TRIAGED: "next triage", BUILT: "next build", ANSWERED: "you answer"}
    assert walked.unplaced.refs == (ref(PULLED),)  # no read placed the pull request opened since
    now = placed(together(REPO, Kept(BEFORE, open=LISTED), cached=cached(cache)))
    assert where(now) == {TRIAGED: "next build", PULLED: "next land", ANSWERED: "next triage"}
    assert (now.folded, now.unplaced.total) == (1, 0)  # #11 is folded into its pull request


def test_s009_66_the_walk_places_an_item_the_cache_keeps_older_facts_of(cache: Cache) -> None:
    later = dataclasses.replace(BEFORE, at=NOW + HOUR)  # a walk after the cache's facts were read
    found = placed(
        together(REPO, Kept(later, open=dataclasses.replace(LISTED, at=NOW + 2 * HOUR)), cached=cached(cache))
    )
    assert where(found) == {TRIAGED: "next triage", BUILT: "next build", ANSWERED: "you answer", PULLED: "next land"}


APP = Author(BOT, Association.NONE, True)


def written_through(tmp_path: Path) -> dict[int, status_items.CachedReading]:
    """#10 read into the item cache before the walk, reading new, then triaged by the App's implement verdict after
    it, the verdict reaching the cache through `Cache.apply` as every shipmill write does: the row keeps the read's
    `read_at`, from before the walk"""
    forge = Forge()
    forge.put(issue(TRIAGED))
    clock = Clock(WALKED - HOUR)
    kept = Cache(tmp_path / "shipmill", forge, clock, listed_mounts=LOCAL, login=lambda: BOT)
    try:
        kept.read([ref(TRIAGED)], max_age=DAY)
        clock.at = NOW
        url = f"https://github.com/{REPO}/issues/{TRIAGED}#issuecomment-1001"
        verdict = verdicts.verdict("implement", repo=REPO)
        assert kept.apply([Commented(ref(TRIAGED), 1001, APP, verdict, NOW - MINUTE, url)]) == {ref(TRIAGED)}
        read = kept.known(ref(TRIAGED))
        assert read is not None and read.read_at == WALKED - HOUR  # a write-through keeps read_at (S-158-32)
        known = status_items.gathered([ref(TRIAGED)], known_of(kept), BOT)
        return status_items.readings(known, GateRecord(), NOW, rules(), REPO, BOT)
    finally:
        kept.close()


def test_s009_66_an_item_written_through_after_the_walk_is_placed_by_its_new_state(tmp_path: Path) -> None:
    found = written_through(tmp_path)
    assert found[TRIAGED].state == "NEEDS_PR"
    now = placed(together(REPO, Kept(BEFORE, open=LISTED), cached=found))
    assert where(now)[TRIAGED] == "next build"


def test_s009_67_a_write_through_after_the_walk_drops_the_earlier_hands_retry(tmp_path: Path) -> None:
    hands = gate(again={f"ISSUES NEW #{TRIAGED}": Again(AgainOn.TIME, NOW + 3 * HOUR)})
    now = placed(together(REPO, Kept(BEFORE, open=LISTED), cached=written_through(tmp_path)), gate=hands)
    (work,) = [w for w in now.next.items if w.ref == ref(TRIAGED)]
    assert (work.retry_on, work.retry_at, work.retry_when) == (None, None, None)


def test_s009_66_a_question_asked_since_is_the_maintainers_step_to_answer(tmp_path: Path) -> None:
    asked = item_facts.issue_facts(NODES["asked, a second question answered and withdrawn"], ("o", "r"), BOT)
    forge = Forge()
    forge.put(dataclasses.replace(asked, ref=ref(14), updated_at=iso(T0)))
    with_cache = Cache(tmp_path / "shipmill", forge, Clock(NOW), listed_mounts=LOCAL)
    try:
        with_cache.read([ref(14)], max_age=DAY)
        known = status_items.gathered([ref(14)], known_of(with_cache), BOT)
        found = status_items.readings(known, GateRecord(), NOW, rules(), REPO, BOT)
        assert (found[14].state, found[14].holder.value) == shown(with_cache, 14) == ("NEEDS_DECISION", "maintainer")
    finally:
        with_cache.close()
    walked = dataclasses.replace(BEFORE, rows=(), issues=(row(14, "NEW"),))
    listing = Open(T0, Listing({14: listed(14)}), {})
    assert where(placed(together(REPO, Kept(walked, open=listing)))) == {14: "next triage"}
    now = placed(together(REPO, Kept(walked, open=listing), cached=found))
    (step,) = now.waits_on_you.items
    assert (step.ref, step.action, step.step) == (ref(14), StepAction.ANSWER, "answer its question")


def test_s009_66_an_item_linked_to_a_row_the_cache_lacks_is_left_to_the_walk(cache: Cache) -> None:
    """`items show` would read the missing row from GitHub (S-158-14); status reads none, so it doesn't guess"""
    known = status_items.gathered([ref(n) for n in (TRIAGED, BUILT, ANSWERED)], known_of(cache), BOT)
    del known[ref(PULLED)]
    found = status_items.readings(known, GateRecord(), NOW, rules(), REPO, BOT)
    assert set(found) == {TRIAGED, ANSWERED}


def test_s009_66_a_question_a_later_walk_still_names_stays_the_walks(cache: Cache) -> None:
    """The walk's tier 4, after the cache's facts were read, still names #13 asked: its placement is the newer one,
    though it gives the state triage's older reading gave"""
    asked = made("NEEDS_DECISION", REPO, f"#{ANSWERED}", "answer it", named=(ANSWERED,))
    walk = KeptWalk(NOW + HOUR, (4,), (asked,))
    listing = dataclasses.replace(LISTED, at=NOW + 2 * HOUR)
    found = placed(together(REPO, Kept(BEFORE, walk=walk, open=listing), cached=cached(cache)))
    assert where(found)[ANSWERED] == "you answer"


def test_s009_66_a_pull_requests_question_a_later_walk_still_names_stays_the_walks(cache: Cache) -> None:
    """The walk's tier 4 reads a pull request's question too: one it names asked after the cache's facts were read
    stays asked, though that walk read no tier 3"""
    asked = made("NEEDS_DECISION", REPO, f"#{PULLED}", "answer it", named=(PULLED,))
    walk = KeptWalk(NOW + HOUR, (4,), (asked,))
    listing = dataclasses.replace(LISTED, at=NOW + 2 * HOUR)
    found = placed(together(REPO, Kept(BEFORE, walk=walk, open=listing), cached=cached(cache)))
    assert where(found)[PULLED] == "you answer"


@pytest.mark.usefixtures("tmp_checkout")  # the plan item's body is filed as `shipmill gh issue create` sends it
def test_s009_66_a_plan_the_cache_keeps_no_answer_of_leaves_every_item_to_the_walk(tmp_path: Path) -> None:
    """A self-found plan item asks its plan's state, which status reads none of: it refuses, as a spec's read does,
    and doesn't read the item held, which `items show` (reading the plan) wouldn't give (S-009-66, S-009-69)"""
    pair = pairs.pair(plan_marks.ITEM, "o/r", plan="#5", work="W-1")
    body = s165.filed(f"{item_marks.pair('o/r', serves=('G-15',))}\n{pair}\nThe item.")
    (found,) = s165.facts_of(s165.node(body)).values()
    kept = Cache(tmp_path / "shipmill", NoReads(), clock=lambda: s165.NOW, listed_mounts="")
    said: list[str] = []
    try:
        assert kept.write(found, s165.NOW)
        settings = ReadSettings(triage=TriageSettings(self_found_since=s165.SINCE))
        listing = Listing({found.ref.number: Listed(found.ref.number, Kind.ISSUE, "t", s165.NOW, Labels.of(()))})
        rules = kept_rules(settings, tmp_path, REPO, kept, BOT, (), listing, said.append)
        known = status_items.gathered([found.ref], known_of(kept), BOT)
        with pytest.raises(ShipmillError, match="status reads none from GitHub"):
            status_items.readings(known, GateRecord(), s165.NOW, rules, REPO, BOT)
    finally:
        kept.close()


def test_s009_66_the_cache_places_a_pull_request_in_a_waiting_row_the_walk_gave_another(cache: Cache) -> None:
    asked = dataclasses.replace(BEFORE, rows=(made("NEEDS_DECISION", REPO, "#12 #13", "answer", named=(12, 13)),))
    walked = placed(together(REPO, Kept(asked, open=LISTED)))
    assert where(walked)[PULLED] == "you answer"
    now = placed(together(REPO, Kept(asked, open=LISTED), cached=cached(cache)))
    assert where(now)[PULLED] == "next land"


@pytest.mark.parametrize(
    "rows",
    [(), (made("NEEDS_DECISION", REPO, f"#{PULLED}", "answer it", named=(PULLED,)),)],
    ids=["opened since", "its question answered since"],
)
def test_s009_66_d239_a_ready_pull_request_the_walk_didnt_park_to_merge_is_no_merge_of_yours(
    rows: tuple[WatchRow, ...],
) -> None:
    """D-239: status lists to merge only what the watch places in TO_MERGE. The cached reading of a shipmill-ready
    pull request under propose gives TO_MERGE without asking the merge gate whether a session reviews it first"""
    ready = status_items.CachedReading(PULLED, Kind.PULL, TO_MERGE, "", Holder.MAINTAINER, Holder.MAINTAINER, NOW)
    walked = dataclasses.replace(BEFORE, rows=rows)
    now = placed(together(REPO, Kept(walked, open=LISTED), cached={PULLED: ready}))
    assert where(now)[PULLED] == "next land"


# -- S-009-67 -------------------------------------------------------------------------------------------------


def test_s009_67_a_hand_of_an_earlier_state_gives_no_retry_for_the_present_one(cache: Cache) -> None:
    later = NOW + 3 * HOUR
    again = {
        f"ISSUES NEW #{TRIAGED}": Again(AgainOn.TIME, later),
        f"ISSUES NEEDS_PR #{BUILT}": Again(AgainOn.TIME, later),
    }
    hands = gate(again=again)
    walked = placed(together(REPO, Kept(BEFORE, open=LISTED)), gate=hands)
    retried = {w.ref.number: w.retry_at for w in walked.next.items if w.ref is not None}
    assert retried == {TRIAGED: later, BUILT: later}
    now = placed(together(REPO, Kept(BEFORE, open=LISTED), cached=cached(cache)), gate=hands)
    works = {w.ref.number: w for w in now.next.items if w.ref is not None}
    assert set(works) == {TRIAGED, PULLED, ANSWERED}
    assert all((w.retry_on, w.retry_at, w.retry_when) == (None, None, None) for w in works.values())


def test_s009_67_an_unchanged_state_keeps_its_hands_retry(cache: Cache) -> None:
    later = NOW + 3 * HOUR
    still = dataclasses.replace(BEFORE, issues=(row(TRIAGED, "NEEDS_PR"), *BEFORE.issues[1:]))
    hands = gate(again={f"ISSUES NEEDS_PR #{TRIAGED}": Again(AgainOn.TIME, later)})
    now = placed(together(REPO, Kept(still, open=LISTED), cached=cached(cache)), gate=hands)
    (work,) = [w for w in now.next.items if w.ref == ref(TRIAGED)]
    assert (work.retry_on, work.retry_at) == (AgainOn.TIME, later)


# -- S-009-68 -------------------------------------------------------------------------------------------------


def test_s009_68_unplaced_names_each_item_no_read_places() -> None:
    found = report(picture(unplaced={30: Kind.ISSUE, 31: Kind.PULL}, pulls=[Pull(31, False, MergeState.CLEAN, "main")]))
    repo = found.repo
    assert found.unplaced == UnplacedItems(2, (ItemRef(repo, 31), ItemRef(repo, 30)))
    answered = status.Status.of(found, 0)
    assert answered.unplaced == found.unplaced  # every one, whatever the limit
    assert "  not placed yet: 2 (#31 #30)" in answer_text(answered, ())
    properties = DEFS["unplaced"]["properties"]
    assert isinstance(properties, dict)
    assert list(properties) == [f.name for f in dataclasses.fields(UnplacedItems)]
    record = {"total": 2, "refs": [f"{repo}#31", f"{repo}#30"]}
    jsonschema.validate(record, {"$schema": schema()["$schema"], "$defs": dict(DEFS), "$ref": "#/$defs/unplaced"})
    with pytest.raises(ValueError, match="names each item"):
        UnplacedItems(1, ())


# -- S-009-69 -------------------------------------------------------------------------------------------------


WEB = harness.REPO


def world(tmp_path: Path, facts: bool) -> Path:
    """A checkout of WEB whose gate walked an hour ago, reading #4 new, and whose item cache keeps the open items'
    list and, with facts, #4 triaged since"""
    root = harness.checkout(tmp_path / "repo", GATED)
    state = gate_here(root)
    walked = harness.NOW - HOUR
    save_report(state, KeptReport(walked, (), (row(4, "NEW"),), (), None))
    kept = Cache(state, NoReads(), clock=lambda: harness.NOW, listed_mounts="")
    try:
        assert kept.keep(WEB, Listing({4: Listed(4, Kind.ISSUE, "four", walked, Labels.of(()))}), harness.NOW, None)
        if facts:
            triaged = dataclasses.replace(issue(4, WEB, comments=(implement(WEB),)), updated_at=iso(harness.NOW))
            assert kept.write(triaged, harness.NOW)
    finally:
        kept.close()
    return root


def test_s009_69_a_plain_status_makes_no_more_github_calls_than_before(tmp_path: Path) -> None:
    runs = {}
    for facts in (False, True):
        (tmp_path / str(facts)).mkdir()
        given, reads = no_live(tmp_path / str(facts))
        ran = harness.shipmill(given, "--repo", str(world(tmp_path / str(facts), facts)), "status", "--json")
        kinds = {w["ref"]: w["kind"] for w in ran.answer["next"]["items"] if w["ref"] is not None}
        runs[facts] = (reads.gh, kinds)
    assert runs[False][1] == {f"{WEB}#4": "triage"}  # as the walk left it
    assert runs[True][1] == {f"{WEB}#4": "build"}  # as the item cache has it now
    assert runs[True][0] == runs[False][0]  # the same GitHub calls, through the injected runner


def test_s009_67_the_machinery_section_names_no_retry_of_the_earlier_states_hand(tmp_path: Path) -> None:
    """#4 handed while new and triaged since: `--section machinery` is the part as the whole answer has it (S-009-43),
    so it names no retry of the earlier state's hand either"""
    root = world(tmp_path, True)
    held = Hand(GateSession("s0"), harness.NOW - HOUR, ended=End.ERROR, errors=1, until=harness.NOW + 23 * HOUR)
    save_handed(root / ".git" / "shipmill" / HANDED, Handed({"ISSUES NEW #4": held}))
    given, _ = no_live(tmp_path)
    whole = harness.shipmill(given, "--repo", str(root), "status", "--json").answer
    assert [(w["ref"], w["kind"], w["retry_at"]) for w in whole["next"]["items"]] == [(f"{WEB}#4", "build", None)]
    part = harness.shipmill(given, "--repo", str(root), "status", "--section", "machinery", "--json").answer
    assert part["machinery"] == whole["machinery"]


def test_s009_66_the_goals_section_counts_an_item_folded_since_as_the_whole_answer_does(tmp_path: Path) -> None:
    """#4 read new by the walk, and since then its pull request #5 opened: the whole answer folds #4 into #5, so a
    goal's open work counts #5 alone, and `--section goals` is the part as the whole answer has it (S-009-43)"""
    root = world(tmp_path, False)
    (root / "docs").mkdir()
    (root / "docs" / "product.md").write_text(s4005.DIRECTION, encoding="utf-8")
    harness.commit(root, GATED, "direction")
    harness.git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    state = root / ".git" / "shipmill"
    kept = Cache(state, NoReads(), clock=lambda: harness.NOW, listed_mounts="")
    try:
        opened = item.LinkedPull(5, item.PullState.OPEN, item.PullLink.WHOLE, author=OWNER)
        head = PullFacts(HEAD_A, "main", False, MergeState.CLEAN, Rollup.SUCCESS)
        pull = ItemFacts(ref(5, WEB), Kind.PULL, title="five", updated_at=iso(harness.NOW), pull=head, author=OWNER)
        built = issue(4, WEB, comments=(implement(WEB),), closes=(ref(5, WEB),), pulls=(opened,))
        listing = Listing({4: listed(4), 5: listed(5, Kind.PULL)})
        assert kept.keep(WEB, listing, harness.NOW, None)
        assert kept.write(dataclasses.replace(built, updated_at=iso(harness.NOW)), harness.NOW)
        assert kept.write(pull, harness.NOW)
    finally:
        kept.close()
    given, _ = no_live(tmp_path)
    whole = harness.shipmill(given, "--repo", str(root), "status", "--json").answer
    assert whole["folded"] == 1
    part = harness.shipmill(given, "--repo", str(root), "status", "--section", "goals", "--json").answer
    assert part["goals"] == whole["goals"]
