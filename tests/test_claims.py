"""Claims as refs on GitHub (spec 102): the claim commit, the compare-and-swap writes, and what
a refused or failed write reads as"""

import datetime as dt
import hashlib
from collections.abc import Sequence
from dataclasses import dataclass, field

import pytest

from shipmill.claims import (
    PREFIX,
    Claim,
    ClaimNumber,
    ClaimRead,
    CommitSha,
    Holder,
    Pruned,
    Until,
    Written,
    delete_lapsed,
    read_claims,
    release,
    renew,
    take,
    take_over,
)
from shipmill.errors import ReleaseError
from shipmill.github import Missing, RefNotMoved, RefTip

NOW = dt.datetime(2026, 12, 1, 10, 30, 45, tzinfo=dt.UTC)
GATE = Holder("gate 5f1c0d2e")
OTHER = Holder("8d6e3a1b-2c4f-4e5d-9a7b-0c1d2e3f4a5b")
REF = "refs/shipmill/claims/12"


def claim(holder: Holder = GATE, minutes: int = 60, number: int = 12) -> Claim:
    return Claim(ClaimNumber(number), holder, Until.at(NOW + dt.timedelta(minutes=minutes)))


@dataclass
class Commit:
    message: str
    parents: tuple[str, ...]


@dataclass
class FakeHub:
    """GitHub's git refs and commits in memory. race, when set, is a commit another writer moves
    the ref to just before this writer's updateRefs, which GitHub then refuses; landed makes
    updateRefs move the ref and still answer an error; tip_after sets what the read-back sees"""

    refs: dict[str, str] = field(default_factory=dict)
    commits: dict[str, Commit] = field(default_factory=dict)
    calls: list[str] = field(default_factory=list)
    race: str | None = None
    landed: bool = False
    refuse_for_nothing: bool = False
    commit_fails: bool = False
    create_fails: bool = False
    tip_missing: bool = False
    delete_refused: frozenset[str] = frozenset()  # S-102-18: refs whose delete GitHub refuses, whatever their tip

    def create_commit(self, message: str, parents: Sequence[str]) -> str:
        self.calls.append("commit")
        if self.commit_fails:
            raise ReleaseError("gh api -X POST failed: gh: Server Error (HTTP 500)")
        sha = hashlib.sha1(f"{message}{parents}{len(self.commits)}".encode()).hexdigest()
        self.commits[sha] = Commit(message, tuple(parents))
        return sha

    def create_ref(self, ref: str, sha: str) -> bool:
        self.calls.append("create")
        if self.create_fails:
            raise ReleaseError("gh api -X POST failed: gh: Server Error (HTTP 500)")
        if ref in self.refs:
            return False
        self.refs[ref] = sha
        return True

    def update_ref(self, ref: str, before: str, after: str) -> None:
        self.calls.append("update")
        if self.race is not None:
            self.refs[ref] = self.race
        if self.landed:
            self.refs[ref] = after
            raise RefNotMoved(f"updateRefs moving {ref} from {before} to {after} failed: timeout")
        if self.refuse_for_nothing or self.refs.get(ref) != before:
            raise RefNotMoved(f"updateRefs moving {ref} from {before} to {after} failed: Something went wrong")
        self.refs[ref] = after

    def ref_tip(self, ref: str) -> str:
        self.calls.append("read-back")
        if self.tip_missing or ref not in self.refs:
            raise Missing("gh api -X GET failed: gh: Not Found (HTTP 404)")
        return self.refs[ref]

    def matching_refs(self, prefix: str) -> list[RefTip]:
        self.calls.append("matching-refs")
        return [RefTip(ref, sha) for ref, sha in self.refs.items() if ref.startswith(prefix)]

    def commit_messages(self, shas: Sequence[str]) -> dict[str, str]:
        self.calls.append("messages")
        return {sha: self.commits[sha].message for sha in shas}

    def delete_refs(self, tips: Sequence[RefTip]) -> None:
        """S-102-18: updateRefs deleting each ref at its tip, all or none: refused when any tip moved"""
        self.calls.append("delete")
        if any(t.ref in self.delete_refused or self.refs.get(t.ref) != t.sha for t in tips):
            raise RefNotMoved(f"updateRefs deleting {', '.join(t.ref for t in tips)} failed: Something went wrong")
        for t in tips:
            del self.refs[t.ref]


def held(hub: FakeHub, c: Claim) -> ClaimRead:
    """The hub with c taken, read back"""
    assert take(hub, c) is Written.WRITTEN
    hub.calls.clear()
    (read,) = read_claims(hub)
    hub.calls.clear()
    return read


def test_s102_1_a_take_creates_the_ref_at_a_parentless_claim_commit_of_three_lines() -> None:
    hub = FakeHub()

    assert take(hub, claim()) is Written.WRITTEN

    commit = hub.commits[hub.refs[REF]]
    assert commit.parents == ()
    assert commit.message == "shipmill claim #12\nholder: gate 5f1c0d2e\nuntil: 2026-12-01T11:30Z"
    assert hub.calls == ["commit", "create"]


def test_s102_1_renew_take_over_and_release_move_the_ref_to_a_child_of_the_commit_read() -> None:
    hub = FakeHub()
    first = held(hub, claim())

    assert renew(hub, first, claim(minutes=90), NOW) is Written.WRITTEN
    assert hub.calls == ["commit", "update"]
    (renewed,) = read_claims(hub)
    assert hub.commits[str(renewed.tip)].parents == (str(first.tip),)
    assert renewed.claim == claim(minutes=90)

    assert release(hub, renewed, GATE, NOW) is Written.WRITTEN
    (released,) = read_claims(hub)
    assert hub.commits[str(released.tip)].parents == (str(renewed.tip),)
    assert released.claim is not None and str(released.claim.until) == "2026-12-01T10:30Z"
    assert not released.live(NOW)

    assert take_over(hub, released, claim(OTHER), NOW) is Written.WRITTEN
    (taken,) = read_claims(hub)
    assert hub.commits[str(taken.tip)].parents == (str(released.tip),)
    assert taken.claim is not None and taken.claim.holder == OTHER


def test_the_read_names_each_claim_and_a_message_that_isnt_one_as_unreadable() -> None:
    hub = FakeHub()
    take(hub, claim())
    sha = hub.create_commit("hello", [])
    hub.refs["refs/shipmill/claims/7"] = sha
    other = hub.create_commit(claim(number=3).message, [])
    hub.refs["refs/shipmill/claims/4"] = other  # a claim on #3 written at #4's ref holds nothing

    reads = read_claims(hub)

    assert [(r.number.value, r.claim) for r in reads] == [(4, None), (7, None), (12, claim())]


@pytest.mark.parametrize(
    "message",
    [
        "shipmill claim #12\nholder: gate 1\nuntil: 2026-13-01T10:00Z",
        "shipmill claim #12\nholder: gate 1\nuntil: 2026-12-01T10:00",
        "shipmill claim #012\nholder: gate 1\nuntil: 2026-12-01T10:00Z",
        "shipmill claim #12\nholder:  gate 1\nuntil: 2026-12-01T10:00Z",
        "shipmill claim #12\nholder: gate 1\nuntil: 2026-12-01T10:00Z\nmore",
        "shipmill claim #12\nuntil: 2026-12-01T10:00Z\nholder: gate 1",
        "shipmill claim #12\nholder: gate 1\nuntil: ٢026-12-01T10:00Z",  # an Arabic-Indic digit
        "shipmill claim #1٢\nholder: gate 1\nuntil: 2026-12-01T10:00Z",
    ],
)
def test_a_message_that_isnt_the_three_lines_is_no_claim(message: str) -> None:
    assert Claim.parse(message) is None


def test_a_claim_reads_back_from_its_message() -> None:
    assert Claim.parse(claim().message) == claim()
    assert Claim.parse(claim().message + "\n") == claim()


def test_s102_2_a_create_refused_with_422_reads_as_taken_and_writes_nothing_more() -> None:
    hub = FakeHub()
    take(hub, claim(OTHER))
    before = dict(hub.refs)
    hub.calls.clear()

    assert take(hub, claim()) is Written.TAKEN

    assert hub.calls == ["commit", "create"]
    assert hub.refs == before


def test_s102_2_a_move_refused_with_the_tip_moved_elsewhere_reads_as_taken() -> None:
    hub = FakeHub()
    read = held(hub, claim())
    elsewhere = hub.create_commit(claim(OTHER).message, [str(read.tip)])
    hub.race = elsewhere
    hub.calls.clear()

    assert renew(hub, read, claim(minutes=90), NOW) is Written.TAKEN

    assert hub.calls == ["commit", "update", "read-back"]
    assert hub.refs[REF] == elsewhere


def test_s102_2_a_failed_move_whose_tip_is_the_new_commit_landed() -> None:
    hub = FakeHub(landed=True)
    read = held(hub, claim())

    assert renew(hub, read, claim(minutes=90), NOW) is Written.WRITTEN

    assert hub.calls == ["commit", "update", "read-back"]
    assert hub.commits[hub.refs[REF]].parents == (str(read.tip),)


def test_s102_2_a_failed_move_with_the_tip_still_read_raises_naming_the_ref() -> None:
    hub = FakeHub(refuse_for_nothing=True)
    read = held(hub, claim())

    with pytest.raises(ReleaseError, match=f"{REF} is still at {read.tip}"):
        renew(hub, read, claim(minutes=90), NOW)

    assert hub.refs[REF] == str(read.tip)


def test_s102_2_a_failed_move_whose_ref_is_gone_raises_naming_the_ref() -> None:
    hub = FakeHub(refuse_for_nothing=True, tip_missing=True)
    read = held(hub, claim())

    with pytest.raises(ReleaseError, match=f"claim {REF}: .*HTTP 404"):
        release(hub, read, GATE, NOW)


@pytest.mark.parametrize("hub", [FakeHub(commit_fails=True), FakeHub(create_fails=True)])
def test_s102_2_another_failed_write_raises_naming_the_ref(hub: FakeHub) -> None:

    with pytest.raises(ReleaseError, match=f"claim {REF}: .*HTTP 500"):
        take(hub, claim())

    assert hub.refs == {}


def test_s102_2_a_failed_commit_on_a_move_raises_naming_the_ref() -> None:
    hub = FakeHub()
    read = held(hub, claim())
    hub.commit_fails = True

    with pytest.raises(ReleaseError, match=f"claim {REF}: .*HTTP 500"):
        renew(hub, read, claim(minutes=90), NOW)

    assert hub.calls == ["commit"]


def test_only_the_holder_renews_or_releases_and_only_a_lapsed_claim_is_taken_over() -> None:
    hub = FakeHub()
    read = held(hub, claim())

    with pytest.raises(ReleaseError, match="only its holder's own live claim is renewed"):
        renew(hub, read, claim(OTHER), NOW)
    with pytest.raises(ReleaseError, match="only its holder's own live claim is released"):
        release(hub, read, OTHER, NOW)
    with pytest.raises(ReleaseError, match="a live claim isn't taken over"):
        take_over(hub, read, claim(OTHER), NOW)
    with pytest.raises(ReleaseError, match="isn't written there"):
        take_over(hub, read, claim(number=13), NOW + dt.timedelta(hours=2))
    assert hub.calls == []


def test_an_unreadable_claim_holds_nothing_and_is_taken_over() -> None:
    hub = FakeHub()
    tip = hub.create_commit("not a claim", [])
    hub.refs[REF] = tip
    (read,) = read_claims(hub)

    assert take_over(hub, read, claim(), NOW) is Written.WRITTEN
    assert hub.commits[hub.refs[REF]].parents == (tip,)


@pytest.mark.parametrize(
    ("make", "value"),
    [
        (ClaimNumber, 0),
        (ClaimNumber, True),
        (Holder, ""),
        (Holder, " gate 1"),
        (Holder, "gate\n1"),
        (CommitSha, "abc"),
        (Until, dt.datetime(2026, 12, 1, 10, 30, tzinfo=dt.timezone(dt.timedelta(hours=1)))),
        (Until, dt.datetime(2026, 12, 1, 10, 30, 5, tzinfo=dt.UTC)),
        (Until, dt.datetime(2026, 12, 1, 10, 30)),
    ],
)
def test_a_malformed_value_is_refused(make: type, value: object) -> None:
    with pytest.raises(ReleaseError):
        make(value)


def test_until_is_the_minute_in_utc() -> None:
    moment = dt.datetime(2026, 12, 1, 12, 30, 59, tzinfo=dt.timezone(dt.timedelta(hours=2)))

    assert str(Until.at(moment)) == "2026-12-01T10:30Z"
    with pytest.raises(ReleaseError, match="needs a time zone"):
        Until.at(dt.datetime(2026, 12, 1, 10, 30))


def test_a_ref_under_the_prefix_naming_no_number_is_refused() -> None:
    hub = FakeHub(refs={"refs/shipmill/claims/x": "a" * 40})

    with pytest.raises(ReleaseError, match="names no issue or pull request number"):
        read_claims(hub)


# -- S-102-18: a sweep deletes the lapsed claims of closed items


def taken(hub: FakeHub, *claims: Claim) -> list[ClaimRead]:
    """The hub with each claim taken, read back, its calls cleared"""
    for c in claims:
        assert take(hub, c) is Written.WRITTEN
    reads = read_claims(hub)
    hub.calls.clear()
    return reads


def test_s102_18_deletes_the_lapsed_claims_of_numbers_not_open_in_one_call() -> None:
    hub = FakeHub()
    reads = taken(
        hub,
        claim(OTHER, -5, number=10),  # lapsed, closed
        claim(OTHER, -5, number=11),  # lapsed, open
        claim(GATE, 30, number=12),  # live, closed
        claim(OTHER, -1, number=13),  # lapsed this minute, closed
    )

    done = delete_lapsed(hub, reads, {11}, NOW)

    assert done == Pruned((10, 13))
    assert done.line() == "deleted 2 of 2 lapsed claims of closed items"
    assert hub.calls == ["delete"]
    assert set(hub.refs) == {f"{PREFIX}11", f"{PREFIX}12"}


def test_s102_18_an_unreadable_claim_is_kept_and_with_nothing_to_delete_nothing_is_called() -> None:
    hub = FakeHub()
    hub.commits["a" * 40] = Commit("not a claim", ())
    hub.refs[f"{PREFIX}14"] = "a" * 40
    reads = taken(hub, claim(number=15))

    assert delete_lapsed(hub, reads, set(), NOW) is None
    assert hub.calls == [] and set(hub.refs) == {f"{PREFIX}14", f"{PREFIX}15"}


def test_s102_18_a_claim_moved_since_the_read_is_never_deleted_and_the_others_still_are() -> None:
    hub = FakeHub()
    reads = taken(hub, *(claim(OTHER, -5, number=n) for n in (10, 11, 12)))
    assert take_over(hub, reads[1], claim(GATE, 60, number=11), NOW) is Written.WRITTEN  # after the read
    moved = hub.refs[f"{PREFIX}11"]
    hub.calls.clear()

    done = delete_lapsed(hub, reads, set(), NOW)

    refused = f"updateRefs deleting {PREFIX}11 failed: Something went wrong"
    assert done == Pruned((10, 12), (11,), refused)
    assert done.line() == f"deleted 2 of 3 lapsed claims of closed items; not deleted: #11: {refused}"
    assert hub.calls == ["delete", "delete", "delete", "delete"]  # the batch refused, then one ref a call
    assert hub.refs == {f"{PREFIX}11": moved}


def test_s102_18_a_delete_github_refuses_is_a_line_and_raises_nothing() -> None:
    hub = FakeHub(delete_refused=frozenset({f"{PREFIX}10"}))
    reads = taken(hub, claim(OTHER, -5, number=10))

    done = delete_lapsed(hub, reads, set(), NOW)

    assert done is not None and (done.deleted, done.failed) == ((), (10,))
    assert done.line().startswith("deleted 0 of 1 lapsed claim of closed items; not deleted: #10: updateRefs")
    assert f"{PREFIX}10" in hub.refs


def test_s102_18_deletes_100_refs_a_call() -> None:
    hub = FakeHub()
    reads = taken(hub, *(claim(OTHER, -5, number=n) for n in range(1, 102)))

    done = delete_lapsed(hub, reads, set(), NOW)

    assert done is not None and len(done.deleted) == 101 and not done.failed
    assert hub.calls == ["delete", "delete"] and hub.refs == {}
