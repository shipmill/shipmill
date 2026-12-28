"""Spec 171 (S-171-37): `pool review`, `pool propose cluster` and `pool take` as commands, on a checkout and
a GitHub in memory, and a take that broke at any of its writes finished by the same command"""

import datetime as dt
import itertools
import math
import re
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.items import pool_findings
from shipmill.domain.items.change import Commented, CommentEdited, ItemClosed, Labelled, Linked
from shipmill.domain.items.hub import Unsettled
from shipmill.domain.items.item import Closed
from shipmill.domain.items.link import LinkKind
from shipmill.domain.items.pool_item import Pool
from shipmill.domain.items.pool_record import OPEN_CAP, body, events_of
from shipmill.domain.items.relations import Linkable
from shipmill.domain.items.thread import Thread
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.reference import ItemRef
from shipmill.forge import pool_reads
from shipmill.forge.pool_hub import PoolWriter
from shipmill.forge.writer import Gh
from shipmill.ops import Partial

from .pool_world import (
    BOT,
    RECORD,
    Forge,
    Hub,
    Settings,
    cluster_forge,
    codes,
    dup_forge,
    dup_id,
    propose,
    reader,
    refused,
    run_review,
    settings,
    take,
    touch,
    words,
)
from .replay import differences
from .replay_runs import kept, replays, world_of
from .test_pool import fixture_pool, issue, pool_of
from .test_s171_link import product
from .test_s171_replay import flat, unversioned
from .write_world import BOT as APP
from .write_world import CONFIG, NUMBER, REPO, World, app_env, item

TEXT = words(0, 30)
DIRECTION = (
    "# Demo\n\n## Mission\n\nShip widgets.\n\n## Users\n\n- U-1: Buyers\n\n## Goals\n\n"
    "- G-1: Buyers can return a widget. Check: `return` files it. By: 2027-12-31\n"
    "\n## Non-goals\n\n- N-1: Gadgets\n\n## Quality bar\n\n- Q-1: Tested\n"
)


def world(tmp_path: Path, **kw: Any) -> World:
    """A world whose items 7 and 8 hold the same thirty words, 8 the newer"""
    held = World.at(tmp_path, body=TEXT, **kw)
    second = item(body=TEXT, title="Again") | {"number": 8, "created_at": "2026-12-21T10:00:00Z"}
    held.replay.state["items"]["8"] = {"issue": second, "comments": []}
    return held


# -- the commands -----------------------------------------------------------------------------------


# proves: S-171-37, S-145-1, S-145-11
def test_s171_37_review_opens_the_record_and_prints_one_flat_object(tmp_path: Path) -> None:
    held = world(tmp_path)
    done = held.run("pool", "review")
    assert done.code == 0, done.out
    assert (done.json["ok"], done.json["command"], done.json["repo"]) == (True, "pool review", REPO)
    (found,) = done.json["proposals"]
    assert (found["kind"], found["items"], found["state"]) == ("duplicate", ["#8", "#7"], "open")
    route = f"repos/{REPO}/issues"
    assert held.steps == [
        "LABEL shipmill-pool-review",
        f"POST {route}",
        f"PATCH {route}/9",
        f"POST {route}/9/comments",
    ]
    assert done.json["record"] == 9 and len(done.json["writes"]) == 2
    assert held.run("pool", "review").json["unchanged"] is True and len(held.steps) == 4


# proves: S-171-37, S-145-4, S-145-9
def test_s171_37_propose_and_take_link_the_members_as_shipmill_link_does(tmp_path: Path) -> None:
    held = world(tmp_path, config=CONFIG + '\n[decisions]\nimplementation = "notify"\n')
    made = held.run("pool", "propose", "cluster", "--root", "7", "--member", "#8", "--case", "one cause").json
    assert made["item"] == f"{REPO}#7" and made["proposal"]["kind"] == "cluster"
    before = len(held.steps)
    done = held.run("pool", "take", made["proposal"]["id"])
    assert done.code == 0, done.out
    route = f"repos/{REPO}/issues"
    assert held.steps[before:] == [
        "RELATE addBlockedBy",
        "PATCH " + f"{route}/comments/{held.replay.state['items']['9']['comments'][0]['id']}",
        f"POST {route}/7/comments",
        "LABEL decided",
        f"POST {route}/7/comments",
        "EDIT issue 7",
        f"PATCH {route}/9",
    ]
    assert held.replay.state["blocked_by"] == [[f"{REPO}#8", f"{REPO}#7"]]
    assert "Decided without waiting" in held.bodies[-1] and "@amy" in held.bodies[-1]
    assert held.labels == ["decided"] and made["proposal"]["id"] not in held.replay.state["items"]["9"]["issue"]["body"]
    assert (done.json["zone"], done.json["zone_level"], done.json["resumed"]) == ("implementation", "notify", False)


# proves: S-145-15
@pytest.mark.parametrize("how", ["--dry-run", "observe"])
def test_s145_15_a_dry_run_and_observe_write_nothing_and_need_no_identity(tmp_path: Path, how: str) -> None:
    config = CONFIG.replace('identity = "host"', 'identity = "none"')
    if how == "observe":
        config += '\n[autonomy]\ntriage = "observe"\n'
    held = world(tmp_path, config=config)
    done = held.run("pool", "review", *(["--dry-run"] if how == "--dry-run" else []))
    assert done.code == 0 and done.json["dry_run"] is True and held.steps == [], done.out
    assert done.json["writes"][0].startswith("open: `Pool review`")
    shown = held.run("pool", "review", "--dry-run", "--text").out
    assert "would write: open: `Pool review`" in shown and "duplicate #8, #7 (open, fingerprint " in shown


# proves: S-145-15, S-145-17
def test_s145_15_with_no_identity_or_no_settings_it_is_refused_before_any_read(tmp_path: Path) -> None:
    none = world(tmp_path / "none", config=CONFIG.replace('identity = "host"', 'identity = "none"'))
    assert none.run("pool", "review").code == 2
    single = world(tmp_path / "single")
    refusal = single.run("pool", "review", "--product")
    assert refusal.code == 2 and "[product] repos" in refusal.json["refusals"][0]["message"]
    for held in (none, single):
        assert [call for call in held.replay.state["calls"] if "graphql" in call] == []


# proves: S-145-7
def test_s145_7_the_direction_is_the_default_branchs(tmp_path: Path) -> None:
    held = world(tmp_path, files={"docs/product.md": DIRECTION})
    (held.root / "docs" / "product.md").write_text("nothing", encoding="utf-8")  # the work tree's is not read
    done = held.run("pool", "review", "--dry-run")
    assert [p["evidence"]["goal"] for p in done.json["proposals"] if p["kind"] == "idle-goal"] == ["G-1"], done.out


# proves: S-145-17
def test_s145_17_a_component_is_read_with_the_products_token_and_never_written(tmp_path: Path) -> None:
    held = product(tmp_path)
    sent: list[tuple[str, str]] = []

    def gh(args: list[str], env: Mapping[str, str], stdin: str | None) -> subprocess.CompletedProcess[str]:
        named = dict(a.split("=", 1) for a in args if a.startswith(("owner=", "name=")))
        if "graphql" in args and named:
            sent.append((f"{named['owner']}/{named['name']}", env.get("GH_TOKEN", "")))
        return held.replay.gh(args, env, stdin)

    done = Seen(held.root, held.home, held.replay, held.environ, held.reach, answers=gh).run(
        "pool", "review", "--product"
    )
    assert done.code == 0, done.out
    tokens = {repo: {token for asked, token in sent if asked == repo} for repo, _ in sent}
    assert set(tokens) == {REPO, "romamo/api", "other-org/sdk"}
    assert all(token for found in tokens.values() for token in found)
    assert tokens[REPO].isdisjoint(tokens["romamo/api"] | tokens["other-org/sdk"])
    assert held.steps and all(f"repos/{REPO}/" in step or step.startswith("LABEL") for step in held.steps)


@dataclass
class Seen(World):
    """A world whose gh is the test's own"""

    answers: Gh | None = None

    @property
    def gh(self) -> Gh:
        assert self.answers is not None
        return self.answers


# proves: S-145-10
def test_s145_10_the_app_tells_its_own_close_and_link_from_a_persons(tmp_path: Path) -> None:
    held = World.at(tmp_path)
    held.environ.update(app_env(held.root, held.home, 1))
    hub = PoolWriter(held.desk(held.root, "pool take", write=False).writer)
    one, two = ItemRef(REPO, NUMBER), ItemRef(REPO, 8)
    assert hub.closed(one) is None and hub.linked_by(one, two) is None
    held.item["issue"] |= {
        "state": "closed",
        "state_reason": "duplicate",
        "closed_at": "2026-12-24T12:00:00Z",
        "closed_by": {"login": APP},
    }
    held.replay.state["linked"] = {f"{one} {two}": APP}
    held.replay.state["items"]["8"] = {"issue": item() | {"number": 8}, "comments": []}
    closed = hub.closed(one)
    assert closed is not None and (closed.actor, closed.reason) == (APP, Closed.DUPLICATE)
    assert hub.linked_by(one, two) == APP and held.steps == []


# -- against the release ------------------------------------------------------------------------------

LAST = "S-171-3: the record's body goes last, so that a take which broke is still listed for its rerun"
PARTIAL = "S-171-3: `written` lists what landed, the message says what GitHub answered, `fix` that a rerun finishes"
CHANGED = {
    "take a duplicate": LAST,
    "take a cluster": LAST,
    "close fails": "the message says what GitHub answered",
    "third write fails": PARTIAL,
    "take, retry": "S-171-3: the rerun makes the steps that are left, where the release found no proposal",
}


def minute(write: dict[str, Any]) -> str:
    """A write with a veto window's end to the minute, since a run's own second is not recorded"""
    return re.sub(r"(until=\S{16}):\d\dZ", r"\1", str(write))


def as_now(answer: dict[str, Any]) -> dict[str, Any]:
    """The release's object as these commands print it: flat, the review's repo named so, and a take's zone
    and its level apart; a take's item was the proposal's id"""
    found = flat(answer)
    if answer["ok"] and found["command"] == "pool review":
        found["repo"] = found.pop("item")
    if answer["ok"] and found["command"] == "pool take":
        del found["item"]
        found |= {"zone": found["zone"]["zone"], "zone_level": found["zone"]["level"]}
    return found


# proves: S-171-37, S-171-8
def test_s171_37_the_commands_write_what_the_release_wrote(tmp_path: Path) -> None:
    held, changed = kept("pool"), set()
    for run, replay in replays(held):
        world = world_of(held, tmp_path, replay)
        world.now = dt.datetime.fromisoformat(run["at"])
        done = world.run(*run["args"])
        assert replay.state["unknown"] == [], run["name"]
        was, now = unversioned(as_now(run["answer"])), unversioned(done.json)
        for gained in {"item", "resumed"} if now["ok"] and now["command"] == "pool take" else ():
            now.pop(gained)
        wrote, writes = unversioned(run["writes"]), unversioned(replay.sent())
        if done.code != run["code"] or wrote != writes or was != now:
            changed.add(run["name"])
            assert run["name"] in CHANGED, (run["name"], differences(wrote, writes), was, now)
        if CHANGED.get(run["name"]) == LAST:  # the same writes, in another order
            assert sorted(map(minute, wrote)) == sorted(map(minute, writes))
            assert {**was, "writes": sorted(was["writes"])} == {**now, "writes": sorted(now["writes"])}
    assert changed == set(CHANGED)


# -- a take that broke ------------------------------------------------------------------------------


def duplicate() -> tuple[Forge, Settings, str]:
    forge = dup_forge()
    run_review(forge, Hub(forge))
    return forge, settings(verdict="notify"), dup_id()


def joined() -> tuple[Forge, Settings, str]:
    forge = cluster_forge()
    return forge, settings(implementation="notify"), propose(forge, Hub(forge), "1", "2", "5")["proposal"]["id"]


class Breaks(Hub):
    """A hub whose write at a place breaks before it lands"""

    def __init__(self, forge: Forge, at: int) -> None:
        super().__init__(forge)
        self.at = at

    def wrote(self, *what: Any) -> None:
        if len(self.writes) == self.at:
            self.fail = what[0]
        super().wrote(*what)


class Loses(Hub):
    """A hub whose write at a place lands, and whose answer is lost"""

    def __init__(self, forge: Forge, at: int) -> None:
        super().__init__(forge)
        self.at = at

    def lose[T](self, made: T) -> T:
        if len(self.writes) == self.at + 1:
            raise Unsettled(None, "gh exited 1: no answer", landed=False)
        return made

    def comment(self, ref: ItemRef, body: str) -> Commented:
        return self.lose(super().comment(ref, body))

    def edit_comment(self, ref: ItemRef, comment: int, body: str) -> CommentEdited:
        return self.lose(super().edit_comment(ref, comment, body))

    def close_issue(self, ref: ItemRef, reason: Closed) -> ItemClosed:
        return self.lose(super().close_issue(ref, reason))

    def relate(self, one: Linkable, other: Linkable, kind: LinkKind) -> Linked:
        return self.lose(super().relate(one, other, kind))

    def add_label(self, thread: Thread, label: str) -> Labelled:
        return self.lose(super().add_label(thread, label))


def state(forge: Forge) -> dict[str, Any]:
    """What the take leaves on GitHub"""
    items = forge.issues | forge.closed
    assert forge.record is not None
    return {
        "open": sorted(forge.issues),
        "links": sorted(forge.links),
        "said": {n: [c["body"] for c in node["comments"]["nodes"]] for n, node in items.items()},
        "labels": {n: [x["name"] for x in node["labels"]["nodes"]] for n, node in items.items()},
        "record": forge.record["body"],
        "events": [events_of(c["body"]) for c in forge.record_comments],
    }


# proves: S-171-37, S-171-3
@pytest.mark.parametrize("start", [duplicate, joined])
def test_s171_3_a_take_that_broke_at_any_write_is_finished_by_the_same_command(start: Any) -> None:
    forge, s, pid = start()
    whole = Hub(forge)
    take(s, reader(forge), whole, pid, False)
    wanted, count = state(forge), len(whole.writes)
    assert count >= 7
    for at in range(count):
        forge, s, pid = start()
        broken = Breaks(forge, at)
        with pytest.raises((Partial, Exception)) as raised:
            take(s, reader(forge), broken, pid, False)
        assert "exited 1" in str(raised.value)
        again = Hub(forge)
        done = take(s, reader(forge), again, pid, False)
        assert state(forge) == wanted, (at, broken.writes, again.writes)
        assert [w[:2] for w in broken.writes + again.writes] == [w[:2] for w in whole.writes], at
        assert done["proposal"]["state"] == "taken"
        assert codes(refused(lambda f=forge, s=s, p=pid: take(s, reader(f), Hub(f), p, False))) == ["PROPOSAL_UNKNOWN"]


# proves: S-171-3
@pytest.mark.parametrize("start", [duplicate, joined])
def test_s171_3_a_take_whose_answer_was_lost_repeats_no_write(start: Any) -> None:
    forge, s, pid = start()
    whole = Hub(forge)
    take(s, reader(forge), whole, pid, False)
    wanted = state(forge)
    for at, write in enumerate(whole.writes):
        if write[0] in ("create-label", "body"):
            continue  # a label's create reads as made, and a body written twice is the same body
        forge, s, pid = start()
        lost = Loses(forge, at)
        with pytest.raises(Partial):
            take(s, reader(forge), lost, pid, False)
        again = Hub(forge)
        take(s, reader(forge), again, pid, False)
        assert state(forge) == wanted, (write, again.writes)
        assert [w[:2] for w in lost.writes + again.writes] == [w[:2] for w in whole.writes], write


# proves: S-171-3, S-145-12
@pytest.mark.parametrize("start", [duplicate, joined])
def test_s171_3_a_review_between_keeps_an_unfinished_take_open_and_writes_no_by_hand_line(start: Any) -> None:
    forge, s, pid = start()
    with pytest.raises(Partial):
        take(s, reader(forge), Hub(forge, fail="comment"), pid, False)
    touch(forge, 1)
    found = run_review(forge, Hub(forge), s)
    assert pid in [p["id"] for p in found["proposals"]] and not [e for e in found["events"] if pid in e]
    take(s, reader(forge), Hub(forge), pid, False)
    assert forge.record is not None and pid not in forge.record["body"]


# proves: S-145-10, S-145-12
def test_s145_10_a_close_or_a_link_someone_else_made_is_stale_as_before() -> None:
    forge, s, pid = duplicate()
    forge.close(2, "amy", Closed.DUPLICATE)
    assert codes(refused(lambda: take(s, reader(forge), Hub(forge), pid, False))) == ["PROPOSAL_STALE"]
    forge, s, pid = duplicate()
    forge.close(2, BOT, Closed.COMPLETED)  # the App's, by a merge: no duplicate's close
    assert codes(refused(lambda: take(s, reader(forge), Hub(forge), pid, False))) == ["PROPOSAL_STALE"]
    forge, s, pid = joined()
    forge.link(2, 1, BOT)
    forge.link(5, 1, "amy")
    assert codes(refused(lambda: take(s, reader(forge), Hub(forge), pid, False))) == ["PROPOSAL_STALE"]


# proves: S-145-12
def test_s145_12_an_unfinished_take_someone_undid_is_declined_not_taken_again() -> None:
    forge, s, pid = duplicate()
    with pytest.raises(Partial):
        take(s, reader(forge), Hub(forge, fail="comment"), pid, False)
    forge.issues[2] = forge.closed.pop(2)
    hub = Hub(forge)
    error = refused(lambda: take(s, reader(forge), hub, pid, False))
    assert codes(error) == ["PROPOSAL_DECLINED"] and "undone" in str(error) and hub.writes == []


# proves: S-171-3, S-145-13
def test_s171_3_a_review_whose_run_comment_failed_records_its_proposals_on_the_next_run() -> None:
    forge = dup_forge()
    with pytest.raises(Partial):
        run_review(forge, Hub(forge, fail="comment"))
    assert forge.record is not None and dup_id() in forge.record["body"] and forge.record_comments == []
    found = run_review(forge, Hub(forge))
    assert [e.split(" (")[0].split(":")[0] for e in found["events"]] != [] and dup_id() in found["events"][0]
    assert f"- proposed {dup_id()} " in forge.record_comments[-1]["body"]


# -- #2776 ------------------------------------------------------------------------------------------


# proves: S-145-10
def test_2776_a_duplicate_linked_since_it_was_proposed_is_not_closed() -> None:
    forge, s, pid = duplicate()
    forge.link(2, 1, "amy")
    hub = Hub(forge)
    error = refused(lambda: take(s, reader(forge), hub, pid, False))
    assert codes(error) == ["PROPOSAL_STALE"] and "linked since" in str(error)
    assert hub.writes == [] and 2 in forge.issues


# proves: S-145-12
def test_2776_the_declines_of_a_closed_record_still_hold() -> None:
    forge = dup_forge()
    run_review(forge, Hub(forge))
    forge.note("romamo", f"decline {dup_id()}: they differ", None)
    forge.close_record()
    hub = Hub(forge)
    assert run_review(forge, hub)["proposals"] == []
    assert forge.record is not None and forge.record["number"] == RECORD
    record = pool_reads.read_record(forge.repo, pool_reads.Meter(forge.graphql))
    assert record.number == RECORD and len(record.runs) == 1 and [p.value for p in record.declines] == [dup_id()]


# proves: S-145-11
def test_2776_thirty_duplicates_that_cite_long_lines_fit_the_records_body() -> None:
    found = []
    for k in range(OPEN_CAP):
        text = words(1000 * k, 30)
        cites = f"see #{2 * k + 1} " + "x" * 4000
        found += [issue(2 * k + 1, text), issue(2 * k + 2, f"{text}\n\n{cites}", day=2)]
    proposals = pool_findings.duplicates(pool_of(*found), {})
    assert len(proposals) == OPEN_CAP
    assert max(len(str(p.evidence["cites"])) for p in proposals) == pool_findings.CITED
    assert len(marked(body(1, proposals, "shipmill"))) < 65536


# proves: S-145-1
def test_2776_near_finds_what_a_comparison_of_every_pair_finds() -> None:
    def every_pair(pool: Pool) -> list[tuple[str, ...]]:
        held = pool_findings.Spans.read(pool)
        issues = sorted(i.ref for i in pool.issues())
        total = len(issues)
        weights = {r: {span: held.weight(span, total) for span in held.of[r]} for r in issues}
        norms = {r: math.sqrt(sum(w * w for w in found.values())) for r, found in weights.items()}
        return [
            (a.shown(pool.home), b.shown(pool.home))
            for a, b in itertools.combinations(issues, 2)
            if norms[a]
            and norms[b]
            and sum(w * w for span, w in weights[a].items() if span in weights[b]) / (norms[a] * norms[b])
            >= pool_findings.NEAR
        ]

    spans = [f"`span_{k}.py`" for k in range(12)]
    mixed = pool_of(
        *(issue(n, " ".join(spans[(n * k + k * k) % 12] for k in range(1, 2 + n % 5)) + " `all`") for n in range(1, 60))
    )
    for pool in (mixed, fixture_pool()[0]):
        found = pool_findings.near(pool, {}, pool_findings.Spans.read(pool))
        assert sorted(tuple(n["items"]) for n in found) == sorted(every_pair(pool)) != []
