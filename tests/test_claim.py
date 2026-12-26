"""`shipmill claim` and the claims of a gate's tick (spec 171 slice 13, spec 102), each on the GitHub
`replay.Replay` keeps: git's commits and refs, moved only from where they are"""

import datetime as dt
import functools
import io
import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from shipmill import commands
from shipmill.commands import claim, entry
from shipmill.commands.gate import Machine
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.claim import CLAIM_MINUTES, PREFIX, Claim, ClaimNumber, Holder, Until
from shipmill.domain.gate.gate_records import Reader, ReadsAs
from shipmill.forge.claim_refs import EMPTY_TREE, MESSAGES_PER_QUERY, ClaimRefs
from shipmill.forge.tick_read import WITHOUT_APP, TickReads
from shipmill.ops.claim import (
    ClaimRead,
    claim_each,
    delete_lapsed,
    read_claims,
    release_held,
    renew_each,
    swap,
)
from shipmill.policy import Settings, load

from .gate_wiring import wiring
from .replay import Replay
from .replay_runs import kept, replays, world_of
from .write_world import CONFIG, NUMBER, REPO, Answered, World, landed

NOW = dt.datetime(2026, 12, 1, 10, 30, 45, tzinfo=dt.UTC)
MINE = Holder("8d6e3a1b-2c4f-4e5d-9a7b-0c1d2e3f4a5b")
GATE = Holder("gate 5f1c0d2e")
REF = f"{PREFIX}{NUMBER}"
REFUSED = "gh: Something went wrong while executing your query"
CUT = "gh: Server Error (HTTP 502)"


@dataclass
class Claims:
    """A checkout's claims, and the command run at a time of the test's"""

    world: World
    now: dt.datetime = NOW
    env: dict[str, str] = field(default_factory=dict)

    def run(self, *args: str) -> Answered:
        found = commands.find(("--repo", str(self.world.root), *args))
        assert found is not None
        run = functools.partial(claim.run, at=self.world.desk, environ=self.env, clock=lambda: self.now)
        out, err = io.StringIO(), io.StringIO()
        code = entry.execute(found, out, err, lambda name: SimpleNamespace(HELP=claim.HELP, run=run))
        return Answered(code, out.getvalue(), err.getvalue())

    def text(self, *args: str) -> tuple[int, str]:
        done = self.run("claim", *args, "--text")
        return done.code, done.out

    @property
    def hub(self) -> ClaimRefs:
        return ClaimRefs.of(self.world.writer(self.world.root, REPO, "claim"))

    @property
    def state(self) -> dict[str, Any]:
        return self.world.replay.state

    def hold(self, holder: Holder, minutes: int, number: int = NUMBER) -> ClaimRead:
        """Another writer's claim, until now plus minutes"""
        read = next((r for r in read_claims(self.hub) if r.number.value == number), None)
        assert swap(self.hub, read, said(holder, minutes, number)) is not None
        self.world.replay.writes.clear()
        self.state["calls"].clear()
        return self.read(number)

    def read(self, number: int = NUMBER) -> ClaimRead:
        return next(r for r in read_claims(self.hub) if r.number.value == number)

    @property
    def tip(self) -> dict[str, Any]:
        commit = self.state["commits"][self.state["refs"][REF]]
        assert isinstance(commit, dict)
        return commit


def said(holder: Holder, minutes: int, number: int = NUMBER) -> Claim:
    return Claim(ClaimNumber(number), holder, Until.at(NOW + dt.timedelta(minutes=minutes)))


@pytest.fixture
def claims(tmp_path: Path) -> Claims:
    return Claims(World.at(tmp_path))


def before_the_ref_is_written(claims: Claims, meanwhile: Callable[[], object]) -> None:
    """meanwhile runs once, after this run read the claims and before it writes the ref"""

    class Racing(Replay):
        raced = False

        def answer(self, args: Any, stdin: str | None = None) -> tuple[int, str, str]:
            if not self.raced and args[0] == "api" and stdin and ("updateRefs" in stdin or '"ref"' in stdin):
                self.raced = True
                meanwhile()
            return super().answer(args, stdin)

    claims.world.replay = Racing(claims.state)


# -- one wins


# proves: S-171-25
@pytest.mark.parametrize("before", [None, -5], ids=["free", "lapsed"])
def test_s171_25_of_two_claims_at_once_one_wins_and_the_other_exits_1_naming_it(
    claims: Claims, before: int | None
) -> None:
    if before is not None:
        claims.hold(Holder("gone"), before)
    first: list[Answered] = []
    before_the_ref_is_written(claims, lambda: first.append(claims.run("claim", "7", "--holder", str(GATE))))
    second = claims.run("claim", "7", "--holder", str(MINE))
    assert (first[0].code, first[0].json["outcome"]) == (0, "claimed")
    assert second.code == 1
    assert second.json == {
        "ok": True,
        "command": "claim",
        "item": f"{REPO}#7",
        "outcome": "held",
        "holder": str(GATE),
        "until": "2026-12-01T11:30Z",
        "take": None,
    }
    assert claims.read().claim == said(GATE, 60)


# proves: S-171-25
def test_s171_25_the_tick_claims_renews_and_releases_by_the_commands_write(claims: Claims) -> None:
    hub = claims.hub
    claims.hold(MINE, 30, number=8)
    claims.hold(GATE, -1, number=9)
    reads = read_claims(hub)
    assert claim_each(hub, reads, (7, 8, 9), GATE, said(GATE, 60).until, NOW) == (7, 9)
    assert claims.text("7", "--holder", str(MINE)) == (1, f"#7 claimed by {GATE} until 2026-12-01T11:30Z\n")
    later = NOW + dt.timedelta(minutes=40)
    assert renew_each(hub, (7, 8), GATE, said(GATE, 100).until, later, dt.timedelta(minutes=30)) == 1
    assert renew_each(hub, (7,), GATE, said(GATE, 100).until, later, dt.timedelta(minutes=30)) == 0  # not due
    assert claims.read().claim == said(GATE, 100)
    done = release_held(hub, read_claims(hub), GATE, later)
    assert not done.beaten and list(done.reads) == read_claims(hub)
    claims.now = later
    assert claims.text("--list") == (0, "")
    assert claims.text("7", "--holder", str(MINE))[0] == 0


def test_s157_2_a_claim_another_writer_moved_is_left_by_a_release_and_said(claims: Claims) -> None:
    read = claims.hold(GATE, 30)
    assert swap(claims.hub, read, said(GATE, 60)) is not None  # the session renewed it after the tick's read
    done = release_held(claims.hub, [read], GATE, NOW)
    assert done.beaten and done.reads == (read,) and claims.read().claim == said(GATE, 60)


# -- the released CLI beside this one


CLAIM_RUNS = kept("claim")


# proves: S-171-8
def test_s171_8_the_release_and_the_branch_read_and_write_each_others_claims(tmp_path: Path) -> None:
    """Each run starts on the refs and commits the release left, so the branch reads the release's
    claims; and it leaves the same bytes, so the release reads the branch's"""
    left: dict[str, Any] = {}
    for run, replay in replays(CLAIM_RUNS):
        if run.get("then"):
            replay.state |= json.loads(json.dumps(left))
        claims = Claims(world_of(CLAIM_RUNS, tmp_path, replay), Until.parse(run["at"]).value)
        done = claims.run(*run["args"], "--text")
        assert (done.code, replay.sent()) == (run["code"], run["writes"]), run["name"]
        if done.code != 2:
            assert done.out.splitlines() == run["answer"]["lines"], run["name"]
        left = {name: replay.state[name] for name in ("refs", "commits")}
        assert left == run["left"], run["name"]
        assert replay.state["unknown"] == []


# -- claim


def test_s102_1_a_claim_is_a_parentless_commit_and_a_renewal_its_child(claims: Claims) -> None:
    assert claims.run("claim", "7", "--holder", str(GATE)).code == 0
    first = claims.state["refs"][REF]
    message = "shipmill claim #7\nholder: gate 5f1c0d2e\nuntil: 2026-12-01T11:30Z"
    assert claims.tip == {"message": message, "tree": EMPTY_TREE, "parents": []}
    assert claims.run("claim", "7", "--holder", str(GATE), "--minutes", "90").code == 0
    assert claims.tip["parents"] == [first]
    assert claims.world.steps == [
        f"POST repos/{REPO}/git/commits",
        f"POST repos/{REPO}/git/refs",
        f"POST repos/{REPO}/git/commits",
        "MOVE updateRefs",
    ]
    assert claims.world.replay.writes[-1]["body"] == {
        "refUpdates": [{"name": REF, "beforeOid": first, "afterOid": claims.state["refs"][REF]}]
    }


def test_s102_11_a_claim_with_no_holder_named_prints_a_new_one(claims: Claims) -> None:
    done = claims.run("claim", "7").json
    assert re.fullmatch(r"[0-9a-f-]{36}", done["holder"]) and claims.read().claim == said(Holder(done["holder"]), 60)


@pytest.mark.parametrize("before", [-1, None], ids=["lapsed", "no claim"])
def test_s102_11_a_claim_that_holds_nothing_is_taken_over(claims: Claims, before: int | None) -> None:
    if before is None:
        claims.hub.create_ref(REF, claims.hub.create_commit("not a claim", []))
    else:
        claims.hold(GATE, before)
    claims.env = {"SHIPMILL_CLAIM_HOLDER": str(MINE)}
    assert claims.text("7", "--minutes", "15") == (0, f"claimed #7 until 2026-12-01T10:45Z as {MINE}\n")
    assert claims.read().claim == said(MINE, 15) and len(claims.tip["parents"]) == 1


def test_s102_11_the_holder_renews_by_the_flag_or_the_environment_and_the_flag_wins(claims: Claims) -> None:
    claims.hold(GATE, 10)
    claims.env = {"SHIPMILL_CLAIM_HOLDER": str(GATE)}
    assert claims.text("7", "--holder", str(MINE)) == (1, f"#7 claimed by {GATE} until 2026-12-01T10:40Z\n")
    assert claims.world.steps == []
    assert claims.text("7") == (0, f"claimed #7 until 2026-12-01T11:30Z as {GATE}\n")


@pytest.mark.parametrize(
    ("asked", "until"), [((), "2026-12-01T12:30Z"), (("--minutes", "15"), "2026-12-01T10:45Z")], ids=["plain", "asked"]
)
def test_s102_11_a_renewal_ends_a_longer_lease_sooner_only_when_minutes_ask_it(
    claims: Claims, asked: tuple[str, ...], until: str
) -> None:
    claims.hold(MINE, 120)
    assert claims.text("7", "--holder", str(MINE), *asked) == (0, f"claimed #7 until {until} as {MINE}\n")
    read = claims.read().claim
    assert read is not None and str(read.until) == until


def test_s102_11_a_renewal_the_same_holder_beat_reads_as_its_own_claim(claims: Claims) -> None:
    """The gate's tick renews the claim while its session, which claims as the same holder, does too"""
    read = claims.hold(GATE, 10)
    hub = claims.hub
    before_the_ref_is_written(claims, lambda: swap(hub, read, said(GATE, 70)))
    assert claims.text("7", "--holder", str(GATE)) == (0, f"claimed #7 until 2026-12-01T11:40Z as {GATE}\n")


def test_s102_11_a_race_lost_to_a_claim_that_cant_be_read_names_no_holder(claims: Claims) -> None:
    hub = claims.hub
    before_the_ref_is_written(claims, lambda: hub.create_ref(REF, hub.create_commit("not a claim", [])))
    assert claims.text("7") == (1, "#7 claimed by another holder meanwhile\n")


def test_s102_15_the_lease_is_the_configs_claim_minutes(claims: Claims) -> None:
    landed(claims.world.root, CONFIG.replace('prompt = "/t"', 'prompt = "/t"\nclaim_minutes = 90'))
    assert claims.text("7", "--holder", "ann") == (0, "claimed #7 until 2026-12-01T12:00Z as ann\n")
    assert claims.text("7", "--holder", "ann", "--minutes", "15")[1] == "claimed #7 until 2026-12-01T10:45Z as ann\n"


@pytest.mark.parametrize("value", ["14", "1441", '"60"', "60.0", "true"])
def test_s102_15_the_config_refuses_claim_minutes_that_isnt_an_integer_from_15_to_1440(value: str) -> None:
    assert _minutes(load(CONFIG, "x")) == CLAIM_MINUTES == 60
    with pytest.raises(ShipmillError, match="claim_minutes must be"):
        load(CONFIG.replace('prompt = "/t"', f'prompt = "/t"\nclaim_minutes = {value}'), "x")


def _minutes(settings: Settings) -> int:
    assert settings.agents is not None
    return settings.agents.claim_minutes


# -- release and list


def test_s102_12_release_ends_the_holders_own_live_claim_now(claims: Claims) -> None:
    assert claims.text("7", "--release", "--holder", str(MINE)) == (0, "#7 not claimed\n")
    claims.hold(MINE, 30)
    assert claims.text("7", "--release", "--holder", str(GATE))[0] == 1
    assert claims.world.steps == []
    assert claims.text("7", "--release", "--holder", str(MINE)) == (0, f"released #7 as {MINE}\n")
    assert claims.read().claim == said(MINE, 0) and claims.text("--list") == (0, "")
    assert claims.run("claim", "7", "--release", "--holder", str(MINE)).json["outcome"] == "not claimed"


def test_s102_12_a_release_another_writer_beat_names_the_claim_that_stands(claims: Claims) -> None:
    read = claims.hold(MINE, 30)
    hub = claims.hub
    before_the_ref_is_written(claims, lambda: swap(hub, read, said(MINE, 60)))
    line = f"#7 claimed by {MINE} until 2026-12-01T11:30Z\n"
    assert claims.text("7", "--release", "--holder", str(MINE)) == (1, line)


@pytest.mark.parametrize("identity", ["host", "none"])
def test_s102_13_list_shows_the_live_claims_and_the_unreadable_ones(tmp_path: Path, identity: str) -> None:
    """One object off a terminal (spec 171 section 5); a repo no agent writes to lists its claims too"""
    writes = Claims(World.at(tmp_path))
    writes.hold(GATE, 50, number=7)
    writes.hold(MINE, 20, number=31)
    writes.hold(GATE, -3, number=4)  # lapsed
    for number, message in ((9, "not a claim"), (8, said(GATE, 60, number=3).message)):  # #3's, at #8's ref
        writes.hub.create_ref(f"{PREFIX}{number}", writes.hub.create_commit(message, []))
    landed(writes.world.root, CONFIG.replace('identity = "host"', f'identity = "{identity}"'))
    writes.world.replay.writes.clear()
    listed = f"#31 {MINE} until 2026-12-01T10:50Z\n#7 {GATE} until 2026-12-01T11:20Z\n#8 unreadable\n#9 unreadable\n"
    assert writes.text("--list") == (0, listed)
    found = writes.run("claim", "--list").json
    assert (found["ok"], found["command"], len(found["claims"])) == (True, "claim", 4)
    assert found["claims"][1:3] == [
        {"number": 7, "holder": str(GATE), "until": "2026-12-01T11:20Z", "unreadable": False},
        {"number": 8, "holder": None, "until": None, "unreadable": True},
    ]
    assert writes.world.steps == []


def listed_states(claims: Claims) -> list[list[str]]:
    """The calls that read whether items are open"""
    return [call for call in claims.state["calls"] if any("issueOrPullRequest" in word for word in call)]


def test_s102_13_list_leaves_out_the_claims_of_closed_items_by_one_read(claims: Claims) -> None:
    """#2860: a claim outlives its item by up to its lease, and says nobody else may take done work"""
    claims.hold(GATE, 50, number=7)
    claims.hold(MINE, 20, number=31)
    claims.hold(GATE, -3, number=4)
    claims.hub.create_ref(f"{PREFIX}9", claims.hub.create_commit("not a claim", []))
    claims.state["closed"] = [7, 9]
    claims.state["calls"].clear()
    found = claims.run("claim", "--list").json
    assert [row["number"] for row in found["claims"]] == [31] and found["unread"] is None
    (read,) = listed_states(claims)
    assert "number: 4)" not in " ".join(read)  # a lapsed claim is listed for no item
    assert f"{PREFIX}7" in claims.state["refs"]  # the sweep's to delete (S-102-18)


def test_s102_13_a_failed_read_of_the_items_lists_every_claim_and_says_so(claims: Claims) -> None:
    claims.hold(GATE, 50, number=7)
    claims.hold(MINE, 20, number=31)

    class Cut(Replay):
        def answer(self, args: Any, stdin: str | None = None) -> tuple[int, str, str]:
            if any("issueOrPullRequest" in word for word in args):
                return 1, "", CUT
            return super().answer(args, stdin)

    claims.world.replay = Cut(claims.state)
    done = claims.run("claim", "--list")
    assert done.code == 0 and [row["number"] for row in done.json["claims"]] == [31, 7]
    assert "HTTP 502" in done.json["unread"]
    code, text = claims.text("--list")
    assert code == 0 and text.splitlines()[-1].startswith("can't tell which of these items are closed: ")


def test_s102_13_with_no_claim_to_list_no_item_is_read(claims: Claims) -> None:
    claims.hold(GATE, -3)
    claims.state["calls"].clear()
    assert claims.run("claim", "--list").json["claims"] == [] and listed_states(claims) == []


def test_s102_13_the_items_are_read_100_a_query(claims: Claims) -> None:
    for number in range(1, 102):
        claims.hold(GATE, 50, number=number)
    claims.state["calls"].clear()
    assert len(claims.run("claim", "--list").json["claims"]) == 101 and len(listed_states(claims)) == 2


def test_a_ref_that_names_no_number_is_refused(claims: Claims) -> None:
    claims.state["refs"][f"{PREFIX}x"] = "a" * 40
    assert "names no issue or pull request number" in claims.run("claim", "--list").json["refusals"][0]["message"]


# -- arguments and identity


@pytest.mark.parametrize(
    ("args", "env"),
    [
        *[((number,), None) for number in ("0", "12a", "#12", "1.5", "١٢")],
        *[(("7", "--minutes", minutes), None) for minutes in ("14", "1441", "60.5", "x")],
        ((), None),
        (("7", "--release"), None),
        (("7", "--release", "--holder", "x", "--minutes", "30"), None),
        (("7", "--release", "--holder", "x", "--build"), None),
        (("--list", "7"), None),
        (("--list", "--holder", "x"), None),
        (("--list", "--build"), None),
        (("7", "--holder", " gate 1"), None),
        (("7",), ""),
    ],
)
def test_s102_14_a_misuse_exits_2_before_any_read(claims: Claims, args: tuple[str, ...], env: str | None) -> None:
    claims.env = {} if env is None else {"SHIPMILL_CLAIM_HOLDER": env}
    assert claims.run("claim", *args).code == 2
    assert claims.state["calls"] == []


@pytest.mark.parametrize(
    ("agents", "reason"),
    [
        ("", "sets no [agents] app_id"),
        ('identity = "none"', 'sets [agents] identity = "none"'),
        ("app_id = 4242", "4242"),  # its key is missing, and nothing falls back to the host's login
    ],
)
def test_s102_11_a_claim_is_written_as_the_config_chose_or_not_at_all(claims: Claims, agents: str, reason: str) -> None:
    landed(claims.world.root, CONFIG.replace('identity = "host"', agents))
    done = claims.run("claim", "7")
    assert done.code == 2 and reason in done.json["refusals"][0]["message"]
    assert claims.state["calls"] == []


# -- a write that failed


@pytest.mark.parametrize("held", [None, 30], ids=["create", "move"])
def test_s102_2_a_write_that_landed_unanswered_reads_as_claimed(claims: Claims, held: int | None) -> None:
    if held is not None:
        claims.hold(GATE, held)
    claims.world.fail(1, CUT, landed=True)
    assert claims.text("7", "--holder", str(GATE)) == (0, f"claimed #7 until 2026-12-01T11:30Z as {GATE}\n")


# proves: S-171-3
@pytest.mark.parametrize(
    ("held", "write", "stderr", "said"),
    [
        (None, 0, CUT, "HTTP 502"),
        (None, 1, CUT, f"{REF} isn't there"),
        (None, 1, "gh: Forbidden (HTTP 403)", "HTTP 403"),
        (30, 0, CUT, "HTTP 502"),
        (30, 1, REFUSED, f"{REF} is still at"),
    ],
)
def test_s102_2_a_failed_write_names_the_ref_and_the_holder_a_rerun_claims_as(
    claims: Claims, held: int | None, write: int, stderr: str, said: str
) -> None:
    """A rerun with a new id would read this run's own claim, had it landed, as another holder's"""
    if held is not None:
        claims.hold(GATE, held)
    refs = dict(claims.state["refs"])
    claims.world.fail(write, stderr)
    done = claims.run("claim", "7", "--holder", str(GATE))
    (refusal,) = done.json["refusals"]
    assert done.code == 2 and said in refusal["message"] and REF in refusal["message"]
    assert refusal["fix"].endswith(f"claim 7 --holder '{GATE}'` again")
    assert claims.state["refs"] == refs
    assert claims.run("claim", "7", "--holder", str(GATE)).code == 0


def test_s102_11_the_rerun_of_a_failed_write_keeps_the_minutes_asked_for(claims: Claims) -> None:
    """Without them it would keep the longer lease the holder asked to end sooner"""
    claims.hold(GATE, 90)
    claims.world.fail(0, CUT)
    done = claims.run("claim", "7", "--holder", str(GATE), "--minutes", "30")
    (refusal,) = done.json["refusals"]
    assert done.code == 2 and refusal["fix"].endswith(f"claim 7 --minutes 30 --holder '{GATE}'` again")


# -- the calls


def test_s102_16_a_claim_asks_only_for_commits_and_refs(claims: Claims) -> None:
    """So it notifies nobody and leaves the item's updatedAt alone"""
    claims.hold(GATE, -1)
    before_the_ref_is_written(claims, lambda: None)
    for args in (("7", "--holder", "a"), ("7", "--holder", "b"), ("7", "--release", "--holder", "a"), ("--list",)):
        claims.run("claim", *args)
    assert claims.state["unknown"] == []
    routes = {next((w for w in call if w.startswith("repos/")), call[1]) for call in claims.state["calls"]}
    assert routes == {
        f"repos/{REPO}/git/matching-refs/shipmill/claims/?per_page=100",
        f"repos/{REPO}/git/commits",
        "graphql",
    }


def test_s102_10_the_claims_are_one_paged_read_and_a_query_per_100(claims: Claims) -> None:
    for n in range(1, MESSAGES_PER_QUERY + 2):
        sha = f"{n:040x}"
        claims.state["commits"][sha] = {"message": said(MINE, 30, n).message}
        claims.state["refs"][f"{PREFIX}{n}"] = sha
    assert all(r.claim is not None for r in read_claims(claims.hub))
    listing, *queries = claims.state["calls"]
    assert "--paginate" in listing
    assert [" ".join(q).count("object(oid:") for q in queries] == [MESSAGES_PER_QUERY, 1]


@pytest.mark.parametrize(
    "answer",
    [
        '{"data": {"repository": {"c0": null}}}',
        '{"data": {"repository": {"c0": {"message": 3}}}}',
        '{"data": null, "errors": [{"message": "boom"}]}',
        "<html>",
    ],
)
def test_a_malformed_answer_is_refused(answer: str) -> None:
    class Said:
        def read(self, *args: str) -> str:
            return answer

    with pytest.raises(ShipmillError):
        ClaimRefs(REPO, Said(), unmade).commit_messages(["a" * 40])


def unmade() -> Any:
    raise AssertionError("no writer is made for a read")


# -- S-102-18: the lapsed claims of closed items


def test_s102_18_lapsed_claims_of_closed_items_are_deleted_at_their_tips_in_one_call(claims: Claims) -> None:
    for number, minutes in ((10, -5), (11, -5), (12, 30), (13, -1)):
        claims.hold(MINE, minutes, number)
    claims.hub.create_ref(f"{PREFIX}14", claims.hub.create_commit("not a claim", []))
    reads = read_claims(claims.hub)
    claims.world.replay.writes.clear()
    done = delete_lapsed(claims.hub, reads, {11}, NOW)
    assert done is not None and done.line() == "deleted 2 of 2 lapsed claims of closed items"
    assert set(claims.state["refs"]) == {f"{PREFIX}{n}" for n in (11, 12, 14)}
    assert claims.world.steps == ["MOVE updateRefs"]
    assert delete_lapsed(claims.hub, read_claims(claims.hub), {11}, NOW) is None


def test_s102_18_a_claim_moved_since_the_read_stays_and_the_others_go(claims: Claims) -> None:
    for number in (10, 11, 12):
        claims.hold(MINE, -5, number)
    reads = read_claims(claims.hub)
    claims.hold(GATE, 60, number=11)
    done = delete_lapsed(claims.hub, reads, (), NOW)
    assert done is not None and (done.deleted, done.failed) == ((10, 12), (11,))
    assert done.line().startswith("deleted 2 of 3 lapsed claims of closed items; not deleted: #11: updateRefs deleting")
    assert set(claims.state["refs"]) == {f"{PREFIX}11"}


def test_s102_18_100_refs_are_deleted_a_call(claims: Claims) -> None:
    for n in range(1, 102):
        claims.state["commits"][f"{n:040x}"] = {"message": said(MINE, -5, n).message}
        claims.state["refs"][f"{PREFIX}{n}"] = f"{n:040x}"
    done = delete_lapsed(claims.hub, read_claims(claims.hub), (), NOW)
    assert done is not None and len(done.deleted) == 101 and claims.state["refs"] == {}
    assert claims.world.steps == ["MOVE updateRefs"] * 2


# -- what a gate's tick is handed


def gate_at(environ: dict[str, str], home: Path) -> Machine:
    unreached: Any = Unreached()
    return Machine(environ=environ, home=home, api=unreached, signer=unreached, web=unreached)


class Unreached:
    def __getattr__(self, name: str) -> object:
        raise AssertionError(f"{name} was reached")


@pytest.mark.parametrize("agents", ["", 'identity = "none"'])
def test_s102_8_a_gate_on_a_repo_no_agent_writes_to_has_no_claims(claims: Claims, agents: str) -> None:
    landed(claims.world.root, CONFIG.replace('identity = "host"', agents))
    assert wiring(claims.world.root, REPO, machine=gate_at({}, claims.world.home)).claims() is None


def test_2201_a_tick_reads_its_claims_as_its_reads_and_writes_them_as_shipmill_claim(
    claims: Claims, tmp_path: Path
) -> None:
    claims.hold(MINE, -5)
    bin_ = claims.world.replay.install(tmp_path / "host")
    gh = bin_ / "gh"
    log = tmp_path / "log"
    gh.write_text(gh.read_text().replace("exec ", f'echo "${{GH_TOKEN:-host}}" >> {log}\nexec ', 1), encoding="utf-8")
    env = {"PATH": f"{bin_}:{os.environ['PATH']}", "XDG_STATE_HOME": str(tmp_path / "state")}
    reading = TickReads(lambda: (ReadsAs(Reader.APP), "read"), environ=env)
    hub = wiring(claims.world.root, REPO, machine=gate_at(env, claims.world.home), reads=reading).claims()
    assert hub is not None
    reads = read_claims(hub)
    assert claim_each(hub, reads, (NUMBER,), GATE, said(GATE, 60).until, NOW) == (NUMBER,)
    assert log.read_text().split() == ["read", "read", "host", "host", "host"]


def test_2201_a_tick_that_writes_no_claim_asks_for_no_write_token(claims: Claims, tmp_path: Path) -> None:
    claims.hold(MINE, 30)
    landed(claims.world.root, CONFIG.replace('identity = "host"', "app_id = 4242"))
    bin_ = claims.world.replay.install(tmp_path / "host")
    env = {"PATH": f"{bin_}:{os.environ['PATH']}", "XDG_STATE_HOME": str(tmp_path / "state")}
    key = tmp_path / "gate.pem"
    hub = wiring(
        claims.world.root,
        REPO,
        *("--app-key", str(key)),
        machine=gate_at(env, claims.world.home),
        reads=TickReads(lambda: (WITHOUT_APP, None), environ=env),
    ).claims()
    assert hub is not None and [r.number.value for r in read_claims(hub)] == [NUMBER]
    with pytest.raises(ShipmillError, match=re.escape(f"no App private key at {key}")):
        swap(hub, None, said(GATE, 60, number=8))


# -- values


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
    found = said(GATE, 60)
    assert Claim.parse(found.message) == Claim.parse(found.message + "\n") == found


@pytest.mark.parametrize(
    ("make", "value"),
    [
        (ClaimNumber, 0),
        (ClaimNumber, True),
        (Holder, ""),
        (Holder, " gate 1"),
        (Holder, "gate\n1"),
        (Until, dt.datetime(2026, 12, 1, 10, 30, tzinfo=dt.timezone(dt.timedelta(hours=1)))),
        (Until, dt.datetime(2026, 12, 1, 10, 30, 5, tzinfo=dt.UTC)),
        (Until, dt.datetime(2026, 12, 1, 10, 30)),
        (Until.at, dt.datetime(2026, 12, 1, 10, 30)),
    ],
)
def test_a_malformed_value_is_refused(make: Callable[[object], object], value: object) -> None:
    with pytest.raises(ShipmillError):
        make(value)


def test_until_is_the_minute_in_utc() -> None:
    moment = dt.datetime(2026, 12, 1, 12, 30, 59, tzinfo=dt.timezone(dt.timedelta(hours=2)))
    assert str(Until.at(moment)) == "2026-12-01T10:30Z"
