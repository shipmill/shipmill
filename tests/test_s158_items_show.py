"""Spec 158, sections 5 and 6: `shipmill items show N`, from the item cache's facts through the read
path, derived with `model.derive` and placed with `model.chain`, and `--fresh`; `--compare` and
the schema 1 text and record went with `status --item` (#3048, D-205)"""

import ast
import datetime as dt
import json
import sqlite3
import subprocess
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import closing
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import item_rules
from shipmill.domain.items import listing as items_listing
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.source import Known, Unread
from shipmill.domain.items.state import PullRow, Triaged
from shipmill.domain.items.walk import GateRecord, Walk
from shipmill.domain.reference import ItemRef
from shipmill.forge.app_api import UrllibApi
from shipmill.host.app_key import Openssl
from shipmill.host.origin_head import state_folder
from shipmill.ops import item_answer
from shipmill.store.cache import Cache
from shipmill.store.codec import DRILL, EXTRACTION
from shipmill.store.files import NAME
from shipmill.store.gate_records import gate_record, walk_reading

from . import answer_shown, item_commands, triage_rules
from .conftest import at_origin_head
from .test_s158_item_cache import GIT_ENV, LOCAL, REPO, T0, Clock, Forge, iso, pull, ref

SRC = Path(item_answer.__file__).parents[1]
SPEC = SRC.parent.parent / "docs" / "specs" / "158-item-cache.md"
NOW = T0 + dt.timedelta(minutes=4)
DAY = dt.timedelta(days=1)
ISSUE, BLOCKER, PULL = 4, 11, 9  # S-149-3's fixture: #4 blocked by #11, whose pull request #9 waits on the maintainer


class Rules:
    """A fixture rule set: each issue's reading and each pull request's row by number, as the
    triage rule over facts (shipmill/shipmill#2915) would give them"""

    def __init__(self, issues: Mapping[int, Triaged], pulls: Mapping[int, PullRow] | None = None) -> None:
        self.issues = issues
        self.pulls = pulls or {}

    @property
    def retry(self) -> dt.timedelta:
        return dt.timedelta(hours=24)

    def triaged(self, known: Mapping[ItemRef, ItemFacts], now: dt.datetime) -> Mapping[ItemRef, Triaged]:
        return {
            r: self.issues.get(f.number, Triaged("TRIAGED", None, Holder.AGENT))
            for r, f in known.items()
            if f.kind is Kind.ISSUE and f.open
        }

    def pull(self, facts: ItemFacts, known: Mapping[ItemRef, ItemFacts], now: dt.datetime) -> PullRow:
        return self.pulls.get(facts.number, PullRow(None))


S149_3 = Rules(
    {
        ISSUE: Triaged("BLOCKED", f"waits on {REPO}#{BLOCKER}:open", Holder.POSTPONED),
        BLOCKER: Triaged("IN_PROGRESS", f"#{PULL}:open", Holder.NOBODY),
    },
    {PULL: PullRow("NEEDS_DECISION")},
)


def issue(number: int, **fields: object) -> ItemFacts:
    return ItemFacts(ref(number), Kind.ISSUE, title=f"issue {number}", updated_at=iso(T0), **fields)  # type: ignore[arg-type]


def s149_3(forge: Forge) -> None:
    forge.put(issue(ISSUE, waits_on=(ref(BLOCKER),)))
    forge.put(issue(BLOCKER, closes=(ref(PULL),)))
    forge.put(pull(PULL))


@pytest.fixture
def forge() -> Forge:
    found = Forge()
    s149_3(found)
    return found


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def cache(tmp_path: Path, forge: Forge, clock: Clock) -> Iterator[Cache]:
    found = Cache(tmp_path / "shipmill", forge, clock, listed_mounts=LOCAL)
    yield found
    found.close()


class Store:
    """A fake `ItemStore` in memory, no SQLite: facts by ref, the drill over their relations"""

    def __init__(self, facts: Iterable[ItemFacts], broken: Iterable[ItemRef] = ()) -> None:
        self.facts = {f.ref: f for f in facts}
        self.broken = set(broken)
        self.reads: list[tuple[ItemRef, dt.timedelta]] = []

    def read(
        self, refs: Sequence[ItemRef], *, max_age: dt.timedelta, list_age: dt.timedelta | None = None
    ) -> Mapping[ItemRef, Known | Unread]:
        self.reads += [(r, max_age) for r in refs]
        return {r: Unread(r, "HTTP 502") if r in self.broken else Known(self.facts[r], T0) for r in refs}

    def listed_at(self, repo: str) -> dt.datetime | None:
        return T0

    def forget(self, refs: Iterable[ItemRef]) -> None:
        raise AssertionError("items show forgets nothing")

    def drill(self, root: ItemRef, depth: int) -> tuple[ItemRef, ...]:
        found: list[ItemRef] = []
        level = [root]
        for _ in range(depth):
            level = [r for f in level if f in self.facts for r in item_answer.reached(self.facts[f], None)]
            found += level
        waiting = [r for r, f in self.facts.items() if root in f.waits_on]
        return tuple(dict.fromkeys(r for r in (*found, *waiting) if r != root))


# -- S-158-14


def test_s158_14_items_show_drills_reads_derives_and_places_s149_3(cache: Cache, forge: Forge) -> None:
    shown = answer_shown.show(cache, ref(ISSUE), GateRecord(), S149_3, NOW, DAY)
    assert forge.item_reads == [ref(ISSUE), ref(BLOCKER), ref(PULL)]  # every missing row on its path, once each
    assert shown.reading is not None and shown.placement is not None
    assert shown.placement.holder is Holder.MAINTAINER
    assert shown.reading.own is Holder.POSTPONED
    assert shown.placement.chain == (BLOCKER, PULL)
    assert shown.placement.root == PULL


def test_s158_14_the_drill_is_one_recursive_query_over_links_to_depth_20(cache: Cache, forge: Forge) -> None:
    for n in range(100, 130):  # a wait chain 30 deep: #100 waits on #101 ... on #129
        forge.put(issue(n, waits_on=() if n == 129 else (ref(n + 1),)))
    forge.put(issue(99, waits_on=(ref(100),)))  # what waits on #100, one level up
    cache.read([ref(n) for n in range(99, 130)], max_age=DAY)
    assert "WITH RECURSIVE" in DRILL
    found = cache.drill(ref(100), item_answer.DEPTH)
    assert set(found) == {ref(n) for n in range(101, 121)} | {ref(99)}  # 20 levels down, and one up
    assert found[0] == ref(101) and found[-1] == ref(120)  # nearest first
    assert cache.drill(ref(ISSUE), item_answer.DEPTH) == ()  # nothing stored for #4 yet


def test_s158_14_the_drill_reads_what_a_newly_read_row_links_to() -> None:
    store = Store([issue(1, waits_on=(ref(2),)), issue(2, children=(ref(3),)), issue(3), issue(5, waits_on=(ref(1),))])
    answer_shown.show(store, ref(1), GateRecord(), Rules({}), NOW, DAY)
    asked = [r for r, _ in store.reads]
    assert asked[0] == ref(1) and sorted(asked) == [ref(1), ref(2), ref(3), ref(5)]  # each once
    # spec 162 (D-213): what waits on N is the graph's `waited by` walk, no field of `show`'s


# -- S-158-11


def test_s158_11_a_warm_cache_lists_at_most_once_and_reads_no_pull_request(
    cache: Cache, forge: Forge, clock: Clock
) -> None:
    for n in range(20, 34):  # 14 open pull requests besides the fixture's
        forge.put(pull(n))
    answer_shown.show(cache, ref(ISSUE), GateRecord(), S149_3, NOW, DAY)
    lists, reads = list(forge.list_reads), list(forge.item_reads)
    clock.at = T0 + dt.timedelta(hours=2)
    answer_shown.show(cache, ref(ISSUE), GateRecord(), S149_3, clock.at, DAY)
    assert forge.list_reads == lists and len(lists) <= 1  # warm: no list query, and at most one in all
    assert forge.item_reads == reads  # no read per pull request, nor of the drill


def test_s158_11_the_logic_starts_no_process_and_no_merge_gate() -> None:
    tree = ast.parse((SRC / "ops" / "item_answer.py").read_text(encoding="utf-8"))
    imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    named = {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    assert not {"subprocess", "os"} & imported
    assert not {"pr_gate", "gh_call", "cache", "cli"} & named


# -- S-158-15


def test_s158_15_the_gate_record_comes_from_tick_json_and_handed_json(tmp_path: Path) -> None:
    tick = {
        "at": T0.isoformat(),
        "action": "QUIET",
        "reason": "nothing to do",
        "fix": None,
        "failing": None,
        "running": None,
        "in_flight": None,
        "items": [
            {"number": ISSUE, "walk": "waiting", "reason": "no row", "until": None, "own": "postponed"},
            {"number": PULL, "walk": None, "reason": "not reached", "own": "maintainer"},
        ],
    }
    (tmp_path / "tick.json").write_text(json.dumps(tick), encoding="utf-8")
    hand = {"session": "s-1", "at": T0.isoformat()}
    (tmp_path / "handed.json").write_text(json.dumps({f"ISSUES_NEW #{BLOCKER}": hand}), encoding="utf-8")
    gate = gate_record(tmp_path, REPO, own_repo=True)
    assert gate.at == T0
    assert set(gate.walked) == {ref(ISSUE)} and gate.walked[ref(ISSUE)].walk is Walk.WAITING
    assert gate.handed == {ref(BLOCKER): T0}
    assert gate_record(tmp_path, "acme/other", own_repo=False) == GateRecord()


# -- S-158-16


def test_s158_16_fresh_reads_n_and_its_drill_again_and_nothing_else(cache: Cache, forge: Forge) -> None:
    answer_shown.show(cache, ref(ISSUE), GateRecord(), S149_3, NOW, DAY)
    lists = list(forge.list_reads)
    del forge.item_reads[:]
    answer_shown.show(cache, ref(ISSUE), GateRecord(), S149_3, NOW, dt.timedelta(0))
    assert forge.item_reads == [ref(ISSUE), ref(BLOCKER), ref(PULL)]  # each once, from GitHub
    assert forge.list_reads == lists  # no list read
    assert {k for k in (cache.known(ref(n)) for n in (ISSUE, BLOCKER, PULL)) if k is not None} != set()
    assert all(cache.known(ref(n)) == Known(forge.facts[ref(n)], T0) for n in (ISSUE, BLOCKER, PULL))


# -- S-158-17


def test_s158_17_an_unread_link_is_named_and_an_unread_n_raises() -> None:
    store = Store([issue(1, waits_on=(ref(2),))], broken=[ref(2)])
    shown = answer_shown.show(store, ref(1), GateRecord(), Rules({}), NOW, DAY)
    assert shown.unread == (Unread(ref(2), "HTTP 502"),)
    with pytest.raises(ShipmillError, match="acme/widget#2 can't be read: HTTP 502"):
        answer_shown.show(store, ref(2), GateRecord(), Rules({}), NOW, DAY)


# -- the CLI: S-158-11, S-158-16 and S-158-17 end to end


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    clone = tmp_path / "clone"
    subprocess.run(["git", "init", "-q", str(clone)], check=True)
    subprocess.run(["git", "-C", str(clone), "commit", "-q", "--allow-empty", "-m", "x"], check=True, env=GIT_ENV)
    subprocess.run(["git", "-C", str(clone), "remote", "add", "origin", f"https://github.com/{REPO}.git"], check=True)
    return at_origin_head(clone)


def run(checkout: Path, forge: Forge, *words: str) -> int:
    return item_commands.main(
        ["items", "show", *words, "--repo", str(checkout)],
        item_reads=lambda top, bot_login: forge,
        item_rules=lambda settings, top, repo, cache, fresh: S149_3,
        now=NOW,
    )


def test_s158_17_the_cli_exits_0_with_a_link_unread_and_2_with_n_unread(
    checkout: Path, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.broken.add(ref(PULL))
    assert run(checkout, forge, str(ISSUE), "--view", "tree") == 0  # #4046: the whole graph, #9 a link's link
    found = json.loads(capsys.readouterr().out)  # spec 162: the graph, JSON off a terminal
    assert found["root"] == f"{REPO}#4" and found["nodes"][f"{REPO}#4"]["open"] is True
    assert found["nodes"][f"{REPO}#9"]["unread"] == f"{REPO}#9 can't be read: HTTP 502"
    forge.broken.add(ref(ISSUE))
    code = run(checkout, forge, str(ISSUE), "--fresh")
    refusal = json.loads(capsys.readouterr().out)["refusals"][0]
    assert code == 2 and "acme/widget#4 can't be read" in refusal["message"]


def test_s158_16_the_cli_fresh_reads_with_max_age_0(checkout: Path, forge: Forge) -> None:
    run(checkout, forge, str(ISSUE))
    del forge.item_reads[:]
    lists = list(forge.list_reads)
    run(checkout, forge, str(ISSUE), "--fresh")
    # spec 161 (S-161-1): N's repo is list-read on every call, --fresh too
    assert forge.item_reads == [ref(ISSUE), ref(BLOCKER), ref(PULL)] and forge.list_reads == [*lists, REPO]


def test_s158_31_items_show_records_the_login_its_rules_read_with(checkout: Path) -> None:
    """#3098: items show's rows record the --bot-login of the rules its reads extracted with
    (set only once its rules are), folded"""

    forge = Forge()
    forge.put(issue(ISSUE))
    rules = item_rules.TriageRules(item_rules.Setup(bot_login="Shipmill-Acme[bot]"), triage_rules.Answers(), DAY)
    code = item_commands.main(
        ["items", "show", str(ISSUE), "--repo", str(checkout)],
        item_reads=lambda top, bot_login: forge,
        item_rules=lambda settings, top, repo, cache, fresh: rules,
        now=NOW,
    )
    folder = state_folder(checkout)
    assert code == 0 and folder is not None
    with closing(sqlite3.connect(folder / NAME)) as db:
        rows = db.execute("SELECT key, login, extraction FROM items").fetchall()
    assert rows == [(f"{REPO.casefold()}#{ISSUE}", "shipmill-acme[bot]", EXTRACTION)]


# -- S-158-24, S-158-26


def test_s158_24_items_show_imports_no_cache_and_runs_on_a_fake_source() -> None:
    tree = ast.parse((SRC / "ops" / "item_answer.py").read_text(encoding="utf-8"))
    imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    imported |= {f"shipmill.{a.name}" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    assert not {"sqlite3", "shipmill.store.cache"} & imported
    store = Store([issue(1)])
    assert answer_shown.show(store, ref(1), GateRecord(), Rules({}), NOW, DAY).placement is not None


def test_s158_26_the_counts_are_written_into_the_specs_verification() -> None:
    text = SPEC.read_text(encoding="utf-8")
    verification = text.split("## Verification", 1)[1]
    assert "S-158-26" in verification and "items show" in verification and "status --item" in verification


def test_s158_14_the_drill_reads_n_s_parent_and_waiters_one_level_and_no_further() -> None:
    parent = issue(1, children=(ref(2), ref(3)), waits_on=(ref(7),))
    store = Store([parent, issue(2, parent=ref(1)), issue(3), issue(6, waits_on=(ref(2),)), issue(7), issue(8)])
    store.facts[ref(6)] = issue(6, waits_on=(ref(2), ref(8)))
    answer_shown.show(store, ref(2), GateRecord(), Rules({}), NOW, DAY)
    assert sorted(r for r, _ in store.reads) == [ref(1), ref(2), ref(6)]  # not #3, #7 or #8


def test_s158_14_the_drill_names_a_closed_item_and_goes_no_further(cache: Cache, forge: Forge) -> None:
    forge.put(issue(40, waits_on=(ref(41),)))
    forge.put(ItemFacts(ref(41), Kind.ISSUE, open=False, closed_at=iso(T0), updated_at=iso(T0), waits_on=(ref(42),)))
    forge.put(issue(42))
    answer_shown.show(cache, ref(40), GateRecord(), Rules({}), NOW, DAY)
    assert ref(41) in forge.item_reads and ref(42) not in forge.item_reads
    assert cache.drill(ref(40), item_answer.DEPTH) == (ref(41),)


class Unlisted(Forge):
    """A fake GitHub whose list read of one repo fails, as for a repo the token can't read"""

    def __init__(self, gone: str) -> None:
        super().__init__()
        self.gone = gone

    def listing(self, repo: str, recorded: object = None) -> items_listing.Listing:
        if repo.casefold() == self.gone:
            self.list_reads.append(repo)
            raise ShipmillError("Could not resolve to a Repository with the name 'other/gone'.")
        return super().listing(repo)


def test_s158_17_a_failed_list_read_of_a_linked_repo_leaves_its_items_unread(tmp_path: Path, clock: Clock) -> None:
    forge = Unlisted("other/gone")
    forge.put(issue(ISSUE, waits_on=(ItemRef("other/gone", 1),)))
    cache = Cache(tmp_path / "shipmill", forge, clock, listed_mounts=LOCAL)
    shown = answer_shown.show(cache, ref(ISSUE), GateRecord(), S149_3, NOW, DAY)
    cache.close()
    assert forge.item_reads == [ref(ISSUE)]  # the unlisted repo's item is not read one by one
    why = "the list read of other/gone failed: Could not resolve to a Repository with the name 'other/gone'."
    assert shown.unread == (Unread(ItemRef("other/gone", 1), why),)


def test_s158_17_the_cli_exits_0_when_a_linked_repos_item_cant_be_read(
    checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Amended in #3116 (D-211): no call lists a linked repo now (as it is lists none, --fresh
    reads every row again), so a linked item another repo can't give is unread by its own read"""
    forge = Unlisted("other/gone")
    forge.put(issue(ISSUE, waits_on=(ItemRef("other/gone", 1),)))
    forge.broken.add(ItemRef("other/gone", 1))
    assert run(checkout, forge, str(ISSUE)) == 0
    nodes = json.loads(capsys.readouterr().out)["nodes"]  # spec 162: the graph, JSON off a terminal
    assert nodes["other/gone#1"]["unread"] == "other/gone#1 can't be read: HTTP 502"
    assert "other/gone" not in forge.list_reads


def test_s158_17_the_cli_exits_2_when_ns_own_repo_cant_be_listed(
    checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Unlisted(REPO.casefold())
    forge.put(issue(ISSUE))
    assert run(checkout, forge, str(ISSUE)) == 2
    refusal = json.loads(capsys.readouterr().out)["refusals"][0]
    assert "acme/widget#4 can't be read: the list read of acme/widget failed" in refusal["message"]


def test_s158_15_a_malformed_until_in_tick_json_names_the_file() -> None:
    record = {"number": 1, "walk": "backoff", "reason": "r", "own": "agent", "until": "soon"}
    with pytest.raises(ShipmillError, match="tick.json: an item's until is an ISO time, got 'soon'"):
        walk_reading(record)


def test_s158_14_items_show_derives_with_this_versions_triage_rules(checkout: Path, cache: Cache) -> None:

    rules = item_commands.rules_on(lambda: "maint", "", Openssl(), UrllibApi(), checkout)(checkout, REPO, cache, False)
    assert isinstance(rules, item_rules.TriageRules) and rules.retry == dt.timedelta(hours=24) and rules.land is None


# S-158-11's kept hold read is live since spec 161 (section 3): test_s161_items_show.py


def no_hold(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    """The live hold read (spec 161 section 3): no shipmill-hold issue open"""
    return subprocess.CompletedProcess(cmd, 0, "[]", "")


def test_s158_11_the_host_and_app_logins_are_kept_answers(
    checkout: Path, cache: Cache, clock: Clock, tmp_path: Path
) -> None:
    """#2913: the rules' setup reads the host's login (`gh api user`, with no maintainer configured)
    and the App's bot login (GET /app, with its key on this host) once, then serves both from the
    cache's answers within D-196's hour, so a warm items show reads neither"""
    from shipmill.domain.gate.app_identity import default_key

    from .test_app import APP_ID, BOT, FakeApi, FakeSigner

    (checkout / ".github").mkdir()
    (checkout / ".github" / "shipmill.toml").write_text(
        f'name = "demo"\nmode = "off"\n\n[agents]\nprompt = "/t"\napp_id = {APP_ID}\n', encoding="utf-8"
    )
    at_origin_head(checkout)
    home = tmp_path / "home"
    key = default_key(APP_ID, home)
    key.parent.mkdir(parents=True)
    key.write_text("not a real key\n", encoding="utf-8")
    key.chmod(0o600)
    logins: list[str] = []
    api = FakeApi()

    def login() -> str:
        logins.append("maint")
        return "maint"

    rules_of = item_commands.rules_on(login, "", FakeSigner(), api, home, execute=no_hold)
    hold = ["gh", "issue", "list", "-R", REPO, "--label", "shipmill-hold", "--state", "open", "--json", "number"]
    cache.keep_answer(json.dumps({"command": hold}), json.dumps({"stdout": "[]", "stderr": ""}), NOW)
    first = rules_of(checkout, REPO, cache, False)
    second = rules_of(checkout, REPO, cache, False)
    assert logins == ["maint"] and [p for p, _ in api.calls] == ["/app"]
    assert first.setup.bot_login == second.setup.bot_login == BOT  # type: ignore[attr-defined]
    clock.at += dt.timedelta(seconds=1)
    rules_of(checkout, REPO, cache, True)  # --fresh reads both again
    assert logins == ["maint", "maint"] and [p for p, _ in api.calls] == ["/app", "/app"]


def test_s158_14_a_waiter_keeps_its_repos_spelling(cache: Cache, forge: Forge) -> None:
    forge.put(ItemFacts(ItemRef("Acme/Widget", 50), Kind.ISSUE, updated_at=iso(T0), waits_on=(ref(ISSUE),)))
    cache.read([ItemRef("Acme/Widget", 50), ref(ISSUE)], max_age=DAY)
    assert [str(r) for r in cache.drill(ref(ISSUE), item_answer.DEPTH)] == ["Acme/Widget#50", f"{REPO}#{BLOCKER}"]


def test_s158_14_items_show_derives_s149_3_with_the_real_triage_rules() -> None:
    """#2938's S-149-3 facts through this version's triage rules, not the fixture rules: the
    owner's postponed issue reads POSTPONED and its chain reaches its open blocker #5, which waits
    on the pull request with no clause (test_s158_pull_rows places the fixture through its closing
    pull request); a chain with nothing to clear ends on its root"""

    from .test_s158_triage_rules import s149_3

    rules = item_rules.TriageRules(item_rules.Setup(), triage_rules.Answers(), dt.timedelta(hours=4))
    shown = answer_shown.show(Store(s149_3()), ref(ISSUE), GateRecord(), rules, NOW, DAY)
    assert shown.reading is not None and shown.reading.item.state == "POSTPONED"
    assert shown.placement is not None and (shown.placement.chain, shown.placement.root) == ((5,), 5)


def test_s158_14_a_linked_issues_parent_is_read_for_the_rules() -> None:
    """The triage rule reads an issue's parent among the facts it is given, so each open item in
    the drill brings its parent, one level, not drilled through"""
    linked = ItemRef("other/repo", 61)
    epic = ItemRef("other/repo", 1)
    grand = ItemRef("other/repo", 100)
    facts = [
        ItemFacts(ref(ISSUE), Kind.ISSUE, updated_at=iso(T0), waits_on=(linked,)),
        ItemFacts(linked, Kind.ISSUE, updated_at=iso(T0), parent=epic),
        ItemFacts(
            epic, Kind.ISSUE, updated_at=iso(T0), children=(linked,), waits_on=(ItemRef("other/repo", 2),), parent=grand
        ),
        ItemFacts(grand, Kind.ISSUE, updated_at=iso(T0), parent=epic),  # a cycle of parents, never climbed
    ]
    store = Store(facts)
    drilled = item_answer.drill(store, ref(ISSUE), DAY, bot_login=None)
    assert epic in drilled.known and ItemRef("other/repo", 2) not in drilled.known and grand not in drilled.known
