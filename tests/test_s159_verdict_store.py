"""Spec 159: pr_gate.py's verdicts kept for reuse in the item cache, keyed by every input they read,
and read back by `items show` while that key matches"""

import ast
import dataclasses
import datetime as dt
import io
import json
import os
import sqlite3
import subprocess
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import shipmill
from shipmill.commands import window as window_command
from shipmill.commands.gate import listing_verdicts
from shipmill.commands.item_read import verdict_inputs
from shipmill.commands.script_pr__gate import Asked, Place, PrGate, stored
from shipmill.commands.script_pr__gate import read as pr_gate_read
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.listing import Verdicts
from shipmill.domain.gate.merge_verdict import VERDICT_NAMES, Check
from shipmill.domain.gate.verdict_inputs import INPUTS, Inputs, cut_off
from shipmill.domain.items import graph, item, kind
from shipmill.domain.items import verdict as items_verdict
from shipmill.domain.items.item import Rollup
from shipmill.domain.items.verdict import BaseHead, StoredRefusal, StoredVerdict, VerdictKey
from shipmill.domain.items.walk import GateRecord
from shipmill.domain.items.window import queued
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_list
from shipmill.forge.gate_base import docs_since
from shipmill.forge.gate_gh import EXECUTE, Execute
from shipmill.forge.gate_incidents import Incidents, open_holds
from shipmill.forge.gate_shipmill import parse_window
from shipmill.forge.maintainers import Maintainers
from shipmill.host.installed import source_checkout
from shipmill.host.origin_head import state_folder
from shipmill.ops import item_answer
from shipmill.ops.refusal import HOLD_CODES
from shipmill.ops.verdict_key import BaseTip, Rules, verdict_key
from shipmill.policy.land_window import read as read_window
from shipmill.policy.merge_base import BaseSettings
from shipmill.policy.table import Table, loads
from shipmill.present import json_of
from shipmill.store import verdict_row
from shipmill.store.answers import ANSWER_AGE
from shipmill.store.cache import Cache, NoReads, verdict_store
from shipmill.store.codec import SCHEMA, TABLES
from shipmill.store.files import NAME

from . import gate_command as gate
from . import item_commands, source_tree
from . import test_pr_gate as pg
from .conftest import Repo, at_origin_head
from .test_app import REPO as APP_REPO
from .test_land_window import FakeGraphql
from .test_land_window import pr as merged_pull
from .test_s158_item_cache import GIT_ENV, LOCAL, T0, Clock, Forge, pull
from .test_s158_items_show import NOW, S149_3, Store

SRC = Path(shipmill.__file__).parent
ROOT = SRC.parent.parent
REPO = "demo/app"
BASE40 = "ba5e" + "0" * 36
POLICY40 = "c0" * 20
UPDATED = "2026-12-15T09:00:00Z"
RULES = ("shipmill 0.336.0", "uvx shipmill==0.336.0")


# -- a fake store, and pr_gate.py run in process with one ------------------------------------------


class Kept:
    """A fake `model.VerdictStore` in memory: each pull request's key and verdict, refusing an
    older judgment as the cache does, every put recorded"""

    def __init__(self, broken: bool = False) -> None:
        self.rows: dict[ItemRef, tuple[VerdictKey, StoredVerdict]] = {}
        self.puts: list[tuple[ItemRef, VerdictKey, StoredVerdict]] = []
        self.broken = broken
        self.gets = 0

    def get(self, pull: ItemRef, key: VerdictKey) -> StoredVerdict | None:
        self.gets += 1
        found = self.rows.get(pull)
        return found[1] if found is not None and found[0] == key else None

    def put(self, pull: ItemRef, key: VerdictKey, verdict: StoredVerdict) -> bool:
        if self.broken:
            raise ShipmillError("the item cache can't keep it: disk I/O error")
        self.puts.append((pull, key, verdict))
        stored = self.rows.get(pull)
        if stored is not None and verdict.judged_at < stored[1].judged_at:
            return False
        self.rows[pull] = (key, verdict)
        return True

    def forget(self, pulls: Iterable[ItemRef]) -> None:
        for p in pulls:
            self.rows.pop(p, None)

    def threads(self, pull: ItemRef) -> tuple[ItemRef, ...]:
        found = self.rows.get(pull)
        return () if found is None else tuple(r for r, _ in found[0].threads)


def keyed(
    *comments: dict[str, Any],
    updated: str = UPDATED,
    rollup: str = "SUCCESS",
    base_rollup: str = "SUCCESS",
    whole: bool = True,
) -> dict[str, Any]:
    """A pull request's thread as GraphQL answers pr_gate.py's read of it, with the parts a key holds:
    its repo, head, head's rollup, updatedAt, and its base branch's head and rollup"""
    return {
        **pg.thread(*comments, whole=whole),
        "repository": {"nameWithOwner": REPO},
        "headRefOid": pg.HEAD_SHA,
        "updatedAt": updated,
        "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": rollup}}}]},
        # the base's green check, as the fake base's check runs list it (#3009 review F-2)
        "baseRef": {"target": {"oid": BASE40, "statusCheckRollup": {"state": base_rollup}}},
    }


def issue(updated: str = UPDATED) -> dict[str, Any]:
    return {**pg.thread(), "updatedAt": updated}


def run(
    tmp_path: Path,
    work: Path | None,
    prs: dict[int, dict[str, Any]],
    *args: str,
    store: items_verdict.VerdictStore | None,
    threads: dict[int, dict[str, Any]] | None = None,
    issues: dict[int, dict[str, Any]] | None = None,
    base_runs: list[dict[str, Any]] | None = None,
    opened: tuple[dict[str, Any], ...] = (),
    read: Callable[[Execute, dict[str, str], Path], None] | None = None,
) -> subprocess.CompletedProcess[str]:
    """pr_gate.py in process, as test_pr_gate's run_gate runs it, with store as its verdict store
    (None: its own, which a source checkout, as the tests run from, never opens); read, given what it runs
    commands through, its environment and its folder, judges in place of the command"""
    tmp_path.mkdir(parents=True, exist_ok=True)
    fake: dict[str, Any] = {
        **{str(n): {"updatedAt": UPDATED, **p} for n, p in prs.items()},  # gh pr view's, as the thread's (F-1)
        "repo": REPO,
        "issues": {str(n): i for n, i in (issues or {}).items()},
        "base": {
            "sha": BASE40,
            "statuses": [],
            "check_runs": [pg.base_run("success")] if base_runs is None else base_runs,
        },
        "threads": {str(n): (threads or {}).get(n, keyed()) for n in prs},
        "permissions": {},
        "reviews": {str(n): [pg.APPROVED] for n in prs},
        "holds": [],
        "deployments": {},
        "incidents": {},
        "behind": {},
        "gained": {},
        "open": list(opened),
    }
    fakes = tmp_path / "fakes"
    fakes.mkdir(exist_ok=True)
    env = {
        **os.environ,
        "PATH": os.pathsep.join([str(fakes), "/usr/bin", "/bin"]),
        "GIT_CEILING_DIRECTORIES": str(tmp_path),
    }
    where = ["--checkout", str(work)] if work is not None else []
    cwd = work if work is not None else tmp_path / "outside"
    cwd.mkdir(exist_ok=True)
    argv = [*map(str, prs), *where, *args]
    out, err = io.StringIO(), io.StringIO()
    execute = pg.in_process(fake, tmp_path / "gh-calls", env, cwd)
    if read is not None:
        read(execute, env, cwd)
        return subprocess.CompletedProcess(argv, 0, "", "")
    with pg.environ(env):
        code = gate.main(argv, execute=execute, cwd=str(cwd), out=out, err=err, store=store)
    return subprocess.CompletedProcess(argv, code, out.getvalue(), err.getvalue())


def test_3260_a_fork_judged_beside_another_keeps_the_inputs_it_keeps_alone(tmp_path: Path) -> None:
    """Fork #5, refused for its title closing #13, which has a check: its kept verdict names #13 whether
    #5 is judged alone or first as the fork beside #7, whose judgment reads it"""
    fork = {**person(), "title": "fixes #13", "closingIssuesReferences": [], "labels": []}
    issues = {13: {**pg.CHECKED, "updatedAt": UPDATED}}
    alone, beside = Kept(), Kept()
    run(tmp_path / "alone", None, {5: fork}, store=alone, issues=issues)
    proc = run(tmp_path / "beside", None, {7: person(), 5: fork}, store=beside, issues=issues, opened=(pg.listed(5),))
    pull = ItemRef(REPO, 5)
    assert proc.returncode == gate.REFUSED, proc.stdout + proc.stderr
    assert [str(ref) for ref in alone.threads(pull)] == ["demo/app#13"]
    assert beside.rows[pull][0] == alone.rows[pull][0]


# what a judgment read of the head's and the base's checks, agreeing with keyed()'s rollups
GREEN = (Check("test", True, "SUCCESS"),)


def person() -> dict[str, Any]:
    """A person's pull request naming no issue: CI decides, with gh pr view's updatedAt (F-1)"""
    return {**pg.pr(body="Plain", login="amy"), "updatedAt": UPDATED}


def conflicting() -> dict[str, Any]:
    return {**person(), "mergeable": "CONFLICTING"}


# -- the key -------------------------------------------------------------------------------------


def key(**parts: Any) -> VerdictKey:
    found: dict[str, Any] = {
        "pull": ItemRef(REPO, 7),
        "head": pg.HEAD_SHA,
        "checks": Rollup.SUCCESS,
        "updated": dt.datetime(2026, 12, 15, 9, 0, tzinfo=dt.UTC),
        "threads": ((ItemRef(REPO, 3), dt.datetime(2026, 12, 14, 8, 0, tzinfo=dt.UTC)),),
        "base": BaseHead("main", BASE40, Rollup.SUCCESS),
        "policy": POLICY40,
        "rules": RULES,
        "args": ("--bot-login", pg.BOT),
    }
    return VerdictKey(**(found | parts))


def verdict(word: str = "READY", **fields: Any) -> StoredVerdict:
    found: dict[str, Any] = {
        "word": word,
        "lines": (f"#7 {word} state=OPEN mergeable=MERGEABLE base=main head={pg.HEAD_SHA}",),
        "refusals": (),
        "held": (),
        "last_held_merge": None,
        "judged_at": T0,
    }
    return StoredVerdict(**(found | fields))


def test_s159_1_the_key_has_exactly_its_parts_and_round_trips_through_its_json() -> None:
    names = [f.name for f in dataclasses.fields(VerdictKey)]
    assert names == ["pull", "head", "checks", "updated", "threads", "base", "policy", "rules", "args", "schema"]
    one = key()
    assert one == key() and one.schema == items_verdict.VERDICT_KEY_SCHEMA == 1
    assert key(pull=ItemRef("Demo/App", 7)) == one  # the repo compares case-blind, as ItemRef does
    assert key(updated=dt.datetime(2026, 12, 15, 11, 0, tzinfo=dt.timezone(dt.timedelta(hours=2)))) == one
    for part, other in (("head", "1" * 40), ("checks", None), ("policy", None), ("args", ()), ("schema", 2)):
        assert key(**{part: other}) != one, part
    text = verdict_row.key_json(one)
    assert verdict_row.key_of(text) == one and verdict_row.key_json(verdict_row.key_of(text)) == text
    assert json.loads(text)["schema"] == 1


S159_2_CHANGES: dict[str, dict[str, Any]] = {
    "a new head": {"head": "1" * 40},
    "another rollup state": {"checks": Rollup.FAILURE},
    "a later updatedAt": {"updated": dt.datetime(2026, 12, 15, 9, 1, tzinfo=dt.UTC)},
    "a later updatedAt of an issue it closes": {
        "threads": ((ItemRef(REPO, 3), dt.datetime(2026, 12, 14, 8, 5, tzinfo=dt.UTC)),)
    },
    "a new base head": {"base": BaseHead("main", "2" * 40, Rollup.SUCCESS)},
    "a new base rollup state": {"base": BaseHead("main", BASE40, Rollup.PENDING)},
    "a new policy commit": {"policy": "3" * 40},
    "another shipmill version": {"rules": ("shipmill 0.337.0", RULES[1])},
    "another --bot-login": {"args": ("--bot-login", "other[bot]")},
}


@pytest.fixture
def cache(tmp_path: Path) -> Iterator[Cache]:
    found = Cache(tmp_path / "shipmill", Forge(), Clock(NOW), listed_mounts=LOCAL)
    yield found
    found.close()


@pytest.mark.parametrize("change", list(S159_2_CHANGES))
def test_s159_2_a_change_of_one_part_alone_makes_get_return_nothing(cache: Cache, change: str) -> None:
    pull_ref = ItemRef(REPO, 7)
    assert cache.put(pull_ref, key(), verdict())
    assert cache.get(pull_ref, key()) == verdict()
    assert cache.get(pull_ref, key(**S159_2_CHANGES[change])) is None


# -- S-159-3: an input no key names, and a source checkout ---------------------------------------


class Answers:
    """gh answered by one fixed output per command's path, every call recorded"""

    def __init__(self, answers: dict[str, str]) -> None:
        self.answers = answers
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str], env: dict[str, str] | None) -> subprocess.CompletedProcess[str]:
        self.calls.append(cmd)
        found = next((out for part, out in self.answers.items() if any(part in word for word in cmd)), None)
        if found is None:
            return subprocess.CompletedProcess(cmd, 1, "", f"unexpected: {cmd}")
        return subprocess.CompletedProcess(cmd, 0, found, "")


@contextmanager
def judging(answers: dict[str, str]) -> Iterator[Any]:
    """One judgment in progress, its gh answered by answers: what it reads goes to its inputs"""
    inputs = Inputs()
    executed = EXECUTE.set(Answers(answers))
    reading = INPUTS.set(inputs)
    try:
        yield inputs
    finally:
        INPUTS.reset(reading)
        EXECUTE.reset(executed)


S159_3_READS: dict[str, tuple[dict[str, str], Callable[[], object]]] = {
    "a deployment": (
        {"deployments": "[]"},
        lambda: Incidents(REPO).holds(BaseSettings(environments=("production",)), 7),
    ),
    "a collaborator's permission": (
        {"permission": json.dumps({"permission": "admin"})},
        lambda: Maintainers(frozenset(), REPO).admin_or_unread("roman"),
    ),
    "the open shipmill-hold issues": ({"shipmill-hold": "[]"}, lambda: open_holds(7, REPO)),
    "a thread cut off at 100 comments": ({}, lambda: cut_off(7, keyed(whole=False))),
    "a compare of 300 files": (
        {"compare": json.dumps([[f"docs/{i}.md", None, None] for i in range(300)])},
        lambda: docs_since(BASE40, pg.HEAD_SHA, 7, REPO),
    ),
}


@pytest.mark.parametrize("read", list(S159_3_READS))
def test_s159_3_a_judgment_that_read_an_input_no_key_names_has_no_key(read: str) -> None:
    answers, reads = S159_3_READS[read]
    with judging(answers) as inputs:
        reads()
    assert inputs.unkeyed, read
    rest = (POLICY40, Rules(RULES, ()), BaseTip(BASE40, GREEN), GREEN)
    assert verdict_key(7, person(), keyed(), inputs, *rest) is None
    assert verdict_key(7, person(), keyed(), Inputs(), *rest) is not None


def test_s159_3_a_run_that_read_a_cut_off_thread_records_nothing(tmp_path: Path) -> None:
    store = Kept()
    proc = run(tmp_path, None, {7: person()}, store=store, threads={7: keyed(whole=False)})
    assert proc.returncode == gate.BLOCKED and store.puts == []  # an unread thread blocks too (spec 160)


def running() -> dict[str, Any]:
    """person() with its check still running in gh pr view's read"""
    return {**person(), "statusCheckRollup": [{"name": "test", "status": "IN_PROGRESS", "conclusion": None}]}


def test_s159_1_no_key_part_is_read_later_than_the_input_it_stands_for(tmp_path: Path) -> None:
    """#3009 review F-1, F-2: a check that finishes, or an edit that lands, between the judgment's
    reads and the thread's read leaves the judgment without a key: its verdict is not kept under
    parts it never read"""
    # F-1: gh pr view saw the check running, the later thread read saw it green
    store = Kept()
    proc = run(tmp_path / "head", None, {7: running()}, store=store)
    assert proc.returncode == gate.PENDING and store.puts == []
    # F-1: the body or a comment moved between gh pr view and the thread read
    store = Kept()
    edited = keyed(updated="2026-12-15T09:05:00Z")
    proc = run(tmp_path / "edited", None, {7: person()}, store=store, threads={7: edited})
    assert proc.returncode == gate.READY and store.puts == []
    # F-2: the base check failed in the base checks' read, the later thread read saw the base green
    store = Kept()
    proc = run(tmp_path / "base", None, {7: person()}, store=store, base_runs=[pg.base_run("failure")])
    assert proc.returncode != gate.READY and store.puts == []
    # the same reads agreeing keep the verdict, under the rollups they read
    store = Kept()
    red = {7: keyed(base_rollup="FAILURE")}
    proc = run(tmp_path / "agree", None, {7: person()}, store=store, threads=red, base_runs=[pg.base_run("failure")])
    assert [(k.checks, k.base.rollup if k.base else None) for _, k, _ in store.puts] == [
        (Rollup.SUCCESS, Rollup.FAILURE)
    ]
    assert store.puts[0][2].word == VERDICT_NAMES[proc.returncode]


@pytest.mark.parametrize(
    ("version", "direct", "source"),
    [
        ("0.336.0", '{"url": "file:///src/shipmill", "dir_info": {"editable": true}}', True),
        ("0.337.0.dev3", None, True),
        ("0.336.0+g1234abc", None, True),
        ("0.336.0", '{"url": "https://files.pythonhosted.org/x.whl", "archive_info": {}}', False),
        ("0.336.0", None, False),
    ],
)
def test_s159_3_a_source_checkout_is_an_editable_install_or_a_dev_or_local_version(
    version: str, direct: str | None, source: bool
) -> None:
    assert source_checkout(version, direct) is source


def test_s159_3_a_run_from_a_source_checkout_records_nothing(tmp_path: Path) -> None:
    assert source_checkout()  # the tests run from the editable install
    clone = pg.checkout(tmp_path, {})
    stored(str(clone), [(key(), verdict())])
    folder = state_folder(clone)
    assert folder is not None
    assert not folder.exists() or not list(folder.glob("items-v*.db"))


# -- the writers -----------------------------------------------------------------------------------


@pytest.mark.parametrize("flags", [(), ("--json",)])
def test_s159_4_a_run_records_each_prs_verdict_and_prints_as_with_no_store(tmp_path: Path, flags: tuple[str]) -> None:
    prs = {7: person(), 8: conflicting()}
    plain = run(tmp_path / "plain", None, prs, *flags, store=None)
    store = Kept()
    kept = run(tmp_path / "kept", None, prs, *flags, store=store)
    assert (kept.returncode, kept.stdout, kept.stderr) == (plain.returncode, plain.stdout, plain.stderr)
    assert kept.returncode == gate.BLOCKED
    assert [p for p, _, _ in store.puts] == [ItemRef(REPO, 7), ItemRef(REPO, 8)]
    found = {p.number: (k, v) for p, k, v in store.puts}
    assert found[7][1].word == "READY" and found[8][1].word == "BLOCKED"
    key7 = found[7][0]
    assert (key7.head, key7.checks, key7.base, key7.policy) == (
        pg.HEAD_SHA,
        Rollup.SUCCESS,
        BaseHead("main", BASE40, Rollup.SUCCESS),
        None,  # outside a checkout no policy is read
    )
    assert key7.rules[0].startswith("shipmill ") and key7.args == ()
    if flags:
        entries = {e["number"]: e for e in json.loads(kept.stdout)["prs"]}
        for n in (7, 8):
            assert list(found[n][1].lines) == entries[n]["lines"]
            assert [verdict_row.refusal_record(r) for r in found[n][1].refusals] == entries[n]["refusals"]
    else:
        assert "\n".join(line for n in (7, 8) for line in found[n][1].lines) + "\n" == kept.stdout


def test_s159_4_one_verdicts_row_per_pull_request_in_the_cache(tmp_path: Path) -> None:
    store = Cache(tmp_path / "shipmill", NoReads(), Clock(NOW), listed_mounts=LOCAL)
    try:
        run(tmp_path / "run", None, {7: person(), 8: conflicting()}, store=store)
        db = sqlite3.connect(tmp_path / "shipmill" / NAME)
        rows = db.execute("SELECT pull, word FROM verdicts ORDER BY pull").fetchall()
        items = db.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        db.close()
    finally:
        store.close()
    assert rows == [(f"{REPO}#7", "READY"), (f"{REPO}#8", "BLOCKED")] and items == 0


def test_s159_5_the_listings_run_records_every_verdict_and_writes_no_items_row(tmp_path: Path) -> None:
    """S-173-20: with the listing's own arguments, in this process, and no command but gh and uvx"""
    store = Cache(tmp_path / "shipmill", NoReads(), Clock(NOW), listed_mounts=LOCAL)
    ran: list[str] = []
    found: list[Verdicts] = []

    def listing(execute: Execute, env: dict[str, str], cwd: Path) -> None:
        def told(cmd: list[str], given: dict[str, str] | None) -> subprocess.CompletedProcess[str]:
            ran.append(Path(cmd[0]).name)
            return execute(cmd, given)

        def judge(asked: Asked, place: Place) -> PrGate:
            assert not asked.park and not asked.wait
            outside = replace(asked, checkout=None)  # the fake base has no checkout, as in every run here
            return pr_gate_read(outside, replace(place, execute=told, cwd=str(cwd), store=store))

        found.append(listing_verdicts(REPO, lambda: env, judge)([7, 8], cwd, pg.BOT))

    try:
        run(tmp_path / "run", None, {7: person(), 8: conflicting()}, store=None, read=listing)
        db = sqlite3.connect(tmp_path / "shipmill" / NAME)
        verdicts = db.execute("SELECT COUNT(*) FROM verdicts").fetchone()[0]
        items = db.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        db.close()
    finally:
        store.close()
    assert (verdicts, items) == (2, 0)
    assert {n: v.word for n, v in found[0].read.items()} == {7: "READY", 8: "BLOCKED"} and found[0].error is None
    assert "gh" in ran and set(ran) <= {"gh", "uvx"}


def test_s159_5_a_run_with_park_records_nothing(tmp_path: Path) -> None:
    store = Kept()
    proc = run(tmp_path, None, {7: person()}, "--park", store=store)
    assert proc.returncode == gate.READY and store.puts == []


def test_s159_5_a_store_that_cant_be_written_prints_and_exits_as_before(tmp_path: Path) -> None:
    prs = {7: person(), 8: conflicting()}
    plain = run(tmp_path / "plain", None, prs, store=None)
    broken = run(tmp_path / "broken", None, prs, store=Kept(broken=True))
    assert (broken.returncode, broken.stdout, broken.stderr) == (plain.returncode, plain.stdout, plain.stderr)
    folder = tmp_path / "ro" / "shipmill"
    folder.mkdir(parents=True)
    folder.chmod(0o500)
    try:
        with verdict_store(folder, LOCAL) as opened:
            assert opened is None
    finally:
        folder.chmod(0o700)


def test_s159_6_an_older_judgment_is_refused_and_leaves_the_stored_row(cache: Cache) -> None:
    pull_ref = ItemRef(REPO, 7)
    newer = verdict("BLOCKED", judged_at=T0 + dt.timedelta(minutes=5))
    assert cache.put(pull_ref, key(), newer)
    assert not cache.put(pull_ref, key(), verdict("READY", judged_at=T0))
    assert cache.get(pull_ref, key()) == newer


def test_s159_6_wait_records_its_last_judgment_only(tmp_path: Path) -> None:
    store = Kept()
    data = {**person(), "statusCheckRollup": [{"name": "test", "status": "IN_PROGRESS", "conclusion": None}]}
    flags = ("--wait", "--interval", "1", "--timeout", "1")
    proc = run(tmp_path, None, {7: data}, *flags, store=store, threads={7: keyed(rollup="PENDING")})
    assert proc.returncode == gate.PENDING
    assert len(store.puts) == 1 and store.puts[0][2].word == "PENDING"


def test_s159_7_no_items_row_holds_a_verdict_and_the_schema_was_raised(cache: Cache, tmp_path: Path) -> None:
    # 22 before the verdicts table
    assert SCHEMA >= 23
    assert f"items-v{SCHEMA}.db" == NAME
    forge = Forge()
    forge.put(pull(9))
    reading = Cache(tmp_path / "other", forge, Clock(NOW), listed_mounts=LOCAL)
    try:
        reading.read([ItemRef("acme/widget", 9)], max_age=dt.timedelta(days=1))
        reading.put(ItemRef("acme/widget", 9), key(pull=ItemRef("acme/widget", 9)), verdict())
        db = sqlite3.connect(tmp_path / "other" / NAME)
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT * FROM items").fetchone()
        db.close()
    finally:
        reading.close()
    held = set(row.keys()) | set(json.loads(row["facts"]))
    assert not held & {"verdict", "word", "lines", "refusals", "judged_at", "held", "last_held_merge", "policy"}
    assert not any("#9 READY" in str(value) or '"schema":1' in str(value) for value in tuple(row))
    assert verdict_row.TABLE in TABLES


# -- the clock --------------------------------------------------------------------------------------

SPACED_WINDOW = """\
[land.window]
timezone = "Asia/Nicosia"
open = ["Mon-Fri 10:00-18:00"]
labels = ["rollout:normal", "rollout:high"]
spacing_minutes = 30
"""
MONDAY = dt.datetime(2026, 11, 16, 9, 0, tzinfo=dt.UTC)  # 11:00 in Nicosia: open
SUNDAY = dt.datetime(2026, 11, 15, 9, 0, tzinfo=dt.UTC)  # closed until Monday 10:00


def test_s159_8_a_held_pr_is_stored_ready_and_pr_gate_still_prints_queued(tmp_path: Path) -> None:
    work = pg.checkout(tmp_path, {".github/shipmill.toml": pg.WINDOW_CONFIG})
    pg.window_as(tmp_path, {**pg.CLOSED, "last_held_merge": "2026-11-13T17:40:00+02:00"})
    store = Kept()
    proc = run(tmp_path, work, {7: pg.held()}, store=store, issues={7: issue()})
    assert proc.returncode == gate.QUEUED == 10, proc.stdout + proc.stderr
    assert "  queued: held by the land window (rollout:high)" in proc.stdout
    [(_, found, stored)] = store.puts
    assert stored.word == "READY" and stored.held == ("rollout:high",)
    assert stored.last_held_merge == dt.datetime(2026, 11, 13, 15, 40, tzinfo=dt.UTC)
    assert not any("queued:" in line for line in stored.lines) and stored.lines[0].startswith("#7 READY ")
    assert found.policy is not None and [r.number for r, _ in found.threads] == [7]


@pytest.mark.parametrize(
    ("now", "word"),
    [
        (SUNDAY, items_verdict.QUEUED),  # the window is closed
        (MONDAY.replace(hour=8, minute=50), "READY"),  # open, the spacing passed
        (MONDAY, items_verdict.QUEUED),  # open, the spacing runs
    ],
)
def test_s159_8_a_reader_applies_the_window_with_its_own_clock(now: dt.datetime, word: str) -> None:
    window = read_window(Table(loads(SPACED_WINDOW, "cfg"), "cfg"))
    assert window is not None
    last = MONDAY.replace(minute=0) - dt.timedelta(minutes=10) if now == MONDAY else SUNDAY - dt.timedelta(days=3)
    stored = verdict(held=("rollout:high",), last_held_merge=last)
    shown = item_answer.applied(stored, window, now)
    assert shown.word == word
    # what pr_gate.py prints at now, from `shipmill window --json` at now
    settings: Any = SimpleNamespace(land_window=window, refused=())
    merges = FakeGraphql({"rollout:high": [merged_pull(last.isoformat())]})
    printed = parse_window(json.dumps(json_of(window_command.read(settings, merges, now))), "origin/main")
    assert printed is not None
    expected = [f"  queued: {line.text}" for line in queued(printed.now, stored.held, now)]
    assert list(shown.lines[1:]) == expected
    assert shown.lines[0].startswith(f"#7 {word} ")
    codes = [HOLD_CODES[line.hold] for line in queued(printed.now, stored.held, now)]
    assert [r["code"] for r in shown.refusals] == codes


# -- the readers ------------------------------------------------------------------------------------

PULL_REF = ItemRef("acme/widget", 9)
PULL_BASE = BaseHead("main", BASE40, Rollup.SUCCESS)


class Bases:
    def __init__(self, head: BaseHead | None = PULL_BASE) -> None:
        self.head = head
        self.calls: list[tuple[ItemRef, str]] = []

    def __call__(self, ref: ItemRef, branch: str) -> BaseHead | None:
        self.calls.append((ref, branch))
        return self.head


def pull_key(**parts: Any) -> VerdictKey:
    facts = pull(9)
    assert facts.pull is not None and facts.updated_at is not None
    found: dict[str, Any] = {
        "pull": PULL_REF,
        "head": facts.pull.head,
        "checks": facts.pull.rollup,
        "updated": dt.datetime.fromisoformat(facts.updated_at),
        "threads": (),
        "base": PULL_BASE,
        "policy": POLICY40,
        "rules": RULES,
        "args": (),
    }
    return VerdictKey(**(found | parts))


def inputs(store: items_verdict.VerdictStore | None, bases: Bases | None = None) -> item_answer.VerdictInputs:
    return item_answer.VerdictInputs(store, bases or Bases(), lambda branch: POLICY40, RULES, (), lambda commit: None)


READY_LINES = (f"#9 READY state=OPEN mergeable=MERGEABLE base=main head={'a' * 40}", "  notify: x")


def stored_ready() -> StoredVerdict:
    return verdict(lines=READY_LINES, judged_at=NOW - dt.timedelta(minutes=4))


def looked_up(
    source: item_answer.ItemStore, verdicts: item_answer.VerdictInputs
) -> tuple[item_answer.ShownVerdict | None, str | None]:
    """The pull request's stored verdict as `items show`'s answer looks it up after its drill, and why
    there is none"""
    found = item_answer.drill(source, PULL_REF, dt.timedelta(days=1), bot_login=None)
    known = item_answer.with_parents(source, found.known, found.unread, dt.timedelta(days=1))[0]
    return item_answer.root_verdict(source, known[PULL_REF].facts, verdicts, dt.timedelta(days=1), known, NOW)


def test_s159_9_a_matching_stored_verdict_is_printed_with_its_age(tmp_path: Path) -> None:
    store = Kept()
    store.put(PULL_REF, pull_key(), stored_ready())
    facts = Store([pull(9)])
    bases = Bases()
    shown, _ = looked_up(facts, inputs(store, bases))
    # the text and --json are spec 161's answer's (test_s159_9_items_show_answer_carries_...)
    assert shown is not None and shown.word == "READY" and shown.lines == READY_LINES
    assert shown.judged_at == NOW - dt.timedelta(minutes=4)
    assert [r for r, _ in facts.reads] == [PULL_REF] and bases.calls == [(PULL_REF, "main")]


def test_s159_9_a_warm_cache_reads_nothing_beyond_the_list_read_and_the_base_head(tmp_path: Path) -> None:
    forge = Forge()
    forge.put(pull(9))
    clock = Clock(NOW)
    cache = Cache(tmp_path / "shipmill", forge, clock, listed_mounts=LOCAL)
    try:
        cache.put(PULL_REF, pull_key(), stored_ready())
        bases = Bases()
        looked_up(cache, inputs(cache, bases))
        lists, reads = list(forge.list_reads), list(forge.item_reads)
        shown, _ = looked_up(cache, inputs(cache, bases))
    finally:
        cache.close()
    assert shown is not None and shown.word == "READY"
    assert forge.list_reads == lists and forge.item_reads == reads and len(lists) <= 1
    assert len(bases.calls) == 2  # one base head read a run


S159_10_CHANGES: dict[str, dict[str, Any]] = {
    "head": {"head": "1" * 40},
    "checks": {"checks": Rollup.SUCCESS},
    "updated": {"updated": T0 + dt.timedelta(minutes=1)},
    "threads": {"threads": ((ItemRef("acme/widget", 4), T0),)},
    "base": {"base": BaseHead("main", "2" * 40, Rollup.SUCCESS)},
    "policy": {"policy": "3" * 40},
    "rules": {"rules": ("shipmill 0.1.0", RULES[1])},
    "args": {"args": ("--bot-login", "x[bot]")},
}


@pytest.mark.parametrize("part", list(S159_10_CHANGES))
def test_s159_10_a_key_differing_in_any_part_prints_not_judged(part: str) -> None:
    store = Kept()
    store.put(PULL_REF, pull_key(**S159_10_CHANGES[part]), stored_ready())
    facts = Store([pull(9), items_show_issue(4)])
    shown, error = looked_up(facts, inputs(store))
    assert shown is None
    assert error == f"not judged at {'a' * 7}: the gate hasn't judged it yet"  # #3076 F-6


def items_show_issue(number: int) -> item.ItemFacts:
    return item.ItemFacts(ItemRef("acme/widget", number), kind.Kind.ISSUE, updated_at="2026-12-15T09:30:00Z")


def test_s159_11_json_gives_the_verdict_or_null() -> None:
    store = Kept()
    store.put(PULL_REF, pull_key(), stored_ready())
    facts = Store([pull(9)])
    shown, _ = looked_up(facts, inputs(store))
    assert shown is not None
    assert shown.record() == {
        "word": "READY",
        "lines": list(READY_LINES),
        "refusals": [],
        "judged_at": (NOW - dt.timedelta(minutes=4)).isoformat(),
    }
    none, _ = looked_up(facts, inputs(Kept()))
    assert none is None


def test_s159_9_items_show_answer_carries_the_stored_verdict_whose_key_matches(tmp_path: Path) -> None:
    """S-159-9, S-159-10, S-161-5 amended by spec 162 (D-213): the graph `items show N` prints
    carries the matching stored verdict as its detail's `verdict`, and with none matching
    `verdict` null and `verdict_error` naming the head"""
    forge = Forge()
    forge.put(pull(9))
    cache = Cache(tmp_path / "shipmill", forge, Clock(NOW), listed_mounts=LOCAL)

    def answered(store: items_verdict.VerdictStore) -> graph.Detail:
        return item_answer.answer(
            cache,
            PULL_REF,
            GateRecord(),
            S149_3,
            NOW,
            dt.timedelta(days=1),
            start_of=lambda derivation: lambda facts: None,
            listed=cache.refresh,
            later=ANSWER_AGE,
            open_age=dt.timedelta(days=1),
            verdicts=inputs(store),
        ).detail

    try:
        cache.put(PULL_REF, pull_key(), stored_ready())
        found, none = answered(cache), answered(Kept())
    finally:
        cache.close()
    assert found.verdict == {
        "word": "READY",
        "lines": list(READY_LINES),
        "refusals": [],
        "judged_at": (NOW - dt.timedelta(minutes=4)).isoformat(),
    }
    assert found.verdict_error is None
    assert none.verdict is None and none.verdict_error == f"not judged at {'a' * 7}: the gate hasn't judged it yet"


@pytest.fixture
def clone(tmp_path: Path) -> Path:
    found = tmp_path / "clone"
    subprocess.run(["git", "init", "-q", str(found)], check=True)
    subprocess.run(["git", "-C", str(found), "commit", "-q", "--allow-empty", "-m", "x"], check=True, env=GIT_ENV)
    origin = "https://github.com/acme/widget.git"
    subprocess.run(["git", "-C", str(found), "remote", "add", "origin", origin], check=True)
    return at_origin_head(found)


@pytest.mark.parametrize("fresh", [False, True])
def test_s159_11_items_show_starts_no_pr_gate_and_writes_no_verdict(
    clone: Path, fresh: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = state_folder(clone)
    assert folder is not None
    cache = Cache(folder, NoReads(), Clock(NOW), listed_mounts=LOCAL)
    other = ItemRef("acme/widget", 8)
    cache.put(other, pull_key(pull=other), stored_ready())
    cache.close()
    forge = Forge()
    forge.put(pull(9))
    forge.put(pull(8))  # open: the list read keeps its verdict

    def no_graphql(top: Path) -> item_list.GraphQL:
        def asked(query: str, variables: Any) -> dict[str, Any]:
            raise AssertionError("a source checkout reads no base head: it reuses nothing")

        return asked

    words = ["items", "show", "9", "--json", "--repo", str(clone), *(["--fresh"] if fresh else [])]
    code = item_commands.main(
        words,
        item_reads=lambda top, login: forge,
        item_rules=lambda settings, top, repo, c, f: S149_3,
        now=NOW,
        item_graphql=no_graphql,
    )
    found = json.loads(capsys.readouterr().out)["detail"]  # spec 162: the root's detail
    assert code == 0 and found["verdict"] is None  # why none is in verdict_error
    assert found["verdict_error"].startswith("not judged at ")
    db = sqlite3.connect(folder / NAME)
    rows = db.execute("SELECT pull FROM verdicts").fetchall()
    db.close()
    assert rows == [("acme/widget#8",)]  # the one put above, no other written


def test_s159_11_the_cli_builds_its_key_as_pr_gate_does(clone: Path, tmp_path: Path) -> None:
    """Off a source checkout, the CLI's inputs find the stored verdict whose key matches: the cache
    as the store, the base head from one read, the policy commit at origin/<base>"""
    subprocess.run(["git", "-C", str(clone), "update-ref", "refs/remotes/origin/main", "HEAD"], check=True)
    policy = subprocess.run(["git", "-C", str(clone), "rev-parse", "HEAD"], capture_output=True, text=True).stdout
    forge = Forge()
    forge.put(pull(9))
    cache = Cache(tmp_path / "shipmill", forge, Clock(NOW), listed_mounts=LOCAL)
    asked: list[dict[str, Any]] = []

    def graphql(query: str, variables: Any) -> dict[str, Any]:
        asked.append(dict(variables))
        target = {"oid": BASE40, "statusCheckRollup": {"state": "SUCCESS"}}
        return {"data": {"repository": {"defaultBranchRef": {"name": "main", "target": target}}}}

    try:
        built = verdict_inputs(clone, cache, None, True, graphql, source=lambda: False)
        cache.put(PULL_REF, pull_key(policy=policy.strip(), rules=built.rules), stored_ready())
        shown, _ = looked_up(cache, built)
    finally:
        cache.close()
    assert shown is not None and shown.word == "READY"
    assert [a["ref"] for a in asked] == ["refs/heads/main"]
    assert built.rules[0].startswith("shipmill ") and built.args == ()


def test_s159_12_the_merge_runs_pr_gate_fresh_with_a_stored_ready_present(repo: Repo, tmp_path: Path) -> None:
    from .test_app_gh_merge import FakeGate
    from .test_app_gh_merge import verdict as gate_line
    from .test_merge_gate import run as merge

    folder = state_folder(repo.root)
    assert folder is not None
    cache = Cache(folder, NoReads(), Clock(NOW), listed_mounts=LOCAL)
    seven = ItemRef(APP_REPO, 7)
    cache.put(seven, key(pull=seven), verdict())
    cache.close()
    blocked = FakeGate(stdout=gate_line("BLOCKED") + "\n", returncode=4)
    _, refused = merge(repo, tmp_path, ["pr", "merge", "7", "--squash"], blocked)
    assert refused is not None and "BLOCKED" in refused and len(blocked.calls) == 1
    for name in ("ops/merge.py", "forge/gh_merge.py", "commands/gh.py"):
        imported = imports(SRC / name)
        assert not imported & {"shipmill.store.verdict_row", "verdict_row"}, name


def test_s159_12_pr_gate_reads_no_verdict_from_its_store(tmp_path: Path) -> None:
    store = Kept()
    store.put(ItemRef(REPO, 7), key(), verdict())
    run(tmp_path, None, {7: conflicting()}, store=store)
    assert store.gets == 0 and store.puts[-1][2].word == "BLOCKED"


def test_s159_13_the_list_read_reads_the_default_branch_head_in_its_own_query() -> None:
    asked: list[str] = []
    target = {"oid": BASE40, "statusCheckRollup": {"state": "FAILURE"}}

    def graphql(query: str, variables: Any) -> dict[str, Any]:
        asked.append(query)
        page = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}
        head = {"name": "main", "target": target}
        return {"data": {"repository": {"defaultBranchRef": head, "issues": page, "pulls": page}}}

    found = item_list.read("acme/widget", graphql)
    assert len(asked) == 1 and item_list.DEFAULT_HEAD in asked[0]
    assert found.default == BaseHead("main", BASE40, Rollup.FAILURE)


def test_s159_14_landing_reads_a_stored_verdict_through_items_show_json() -> None:
    text = (ROOT / "skills" / "github-pr-triage" / "references" / "landing.md").read_text(encoding="utf-8")
    assert "items show <n> --json" in text and "never with SQL" in text  # the cached read, D-217
    assert "The merge always judges fresh" in text


# -- the layers -------------------------------------------------------------------------------------


def imports(path: Path) -> set[str]:
    """The modules path imports"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and n.module is not None:
            found.add(n.module)
            found |= {f"{n.module}.{a.name}" for a in n.names}
        elif isinstance(n, ast.Import):
            found |= {a.name for a in n.names}
    return found


def test_s159_15_the_store_is_a_protocol_and_the_logic_imports_no_cache() -> None:
    assert getattr(items_verdict.VerdictStore, "_is_protocol", False)
    banned = {"sqlite3", "shipmill.store.cache"}
    for path in (
        SRC / "domain" / "items" / "verdict.py",
        SRC / "store" / "verdict_row.py",
        SRC / "ops" / "item_answer.py",
    ):
        assert not imports(path) & banned, path.name
    # the gate's judgment: everything but its adapter for the store, `stored`, and spec 158's writer
    pr_gate = SRC / "commands" / "script_pr__gate.py"
    writers = {"stored", "record_pull"}
    assert not imports(pr_gate) & {"sqlite3"}
    uses = {
        f.name
        for f in ast.walk(ast.parse(pr_gate.read_text(encoding="utf-8")))
        if isinstance(f, ast.FunctionDef)
        and any(isinstance(n, ast.Name) and n.id == "cache" for n in ast.walk(f))
        and "cache" not in {a.arg for a in f.args.args + f.args.kwonlyargs}
    }
    assert uses == writers
    fake: items_verdict.VerdictStore = Kept()  # the tests above run on this fake, a VerdictStore for mypy too
    assert fake.get(ItemRef(REPO, 7), key()) is None


def test_s159_16_every_column_is_verdict_rows_and_a_verdict_round_trips(cache: Cache, tmp_path: Path) -> None:
    refusal = StoredRefusal("BEHIND_BASE", "S-055-1", "the head lacks origin/main", "fix it", "you")
    found = verdict("READY", refusals=(refusal,), held=("rollout:high",), last_held_merge=T0 - dt.timedelta(hours=1))
    row = verdict_row.encode(ItemRef(REPO, 7), key(), found)
    assert verdict_row.decode(row) == (key(), found)
    cache.put(ItemRef(REPO, 7), key(), found)
    db = sqlite3.connect(tmp_path / "shipmill" / NAME)
    columns = tuple(r[1] for r in db.execute("PRAGMA table_info(verdicts)"))
    db.close()
    assert columns == tuple(row)
    with pytest.raises(ShipmillError):
        verdict_row.decode({**row, "word": "MAYBE"})
    with pytest.raises(ShipmillError):
        verdict_row.decode({**row, "judged_at": "yesterday"})
    for path in source_tree.files():
        if path.name == "verdict_row.py" or path == SRC / "store" / "cache.py":  # spec 166
            continue
        assert "INTO verdicts" not in source_tree.source(path), path.name


def test_s159_17_model_queued_is_the_one_window_rule() -> None:
    assert "shipmill.domain.items.window.queued" in imports(SRC / "commands" / "script_pr__gate.py")
    for path in source_tree.files():  # the queued: line is built in domain/items/window.py alone (spec 166)
        built = [
            n
            for n in source_tree.nodes(path)
            if isinstance(n, ast.JoinedStr) and "held by the land window (" in ast.unparse(n)
        ]
        assert bool(built) == (path == SRC / "domain" / "items" / "window.py"), path.name
