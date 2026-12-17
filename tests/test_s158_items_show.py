"""Spec 158, sections 5 and 6: `shipmill items show N`, from the item cache's facts through the read
path, derived with `model.derive` and placed with `model.chain`; `--fresh` and `--compare`"""

import ast
import dataclasses
import datetime as dt
import json
import subprocess
from collections.abc import Iterable, Iterator, Mapping, Sequence
from pathlib import Path

import pytest

from shipmill import cli, item_cache, item_list, items_show, model
from shipmill.app import Openssl, UrllibApi
from shipmill.errors import ReleaseError
from shipmill.item_cache import Cache
from shipmill.model import GateRecord, Holder, ItemFacts, ItemRef, Kind, Known, PullRow, Triaged, Unread, Walk

from .test_s158_item_cache import GIT_ENV, LOCAL, REPO, T0, Clock, Forge, iso, pull, ref

SRC = Path(items_show.__file__).parent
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

    def issue(self, facts: ItemFacts, known: Mapping[ItemRef, ItemFacts], now: dt.datetime) -> Triaged:
        return self.issues.get(facts.number, Triaged("TRIAGED", None, Holder.AGENT))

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
            level = [r for f in level if f in self.facts for r in items_show.reached(self.facts[f])]
            found += level
        waiting = [r for r, f in self.facts.items() if root in f.waits_on]
        return tuple(dict.fromkeys(r for r in (*found, *waiting) if r != root))


# -- S-158-14


def test_s158_14_items_show_drills_reads_derives_and_places_s149_3(cache: Cache, forge: Forge) -> None:
    shown = items_show.show(cache, ref(ISSUE), GateRecord(), S149_3, NOW, DAY)
    assert forge.item_reads == [ref(ISSUE), ref(BLOCKER), ref(PULL)]  # every missing row on its path, once each
    assert shown.reading is not None and shown.placement is not None
    assert shown.placement.holder is Holder.MAINTAINER
    assert shown.reading.own is Holder.POSTPONED
    assert shown.placement.chain == (BLOCKER, PULL)
    assert shown.placement.root == PULL
    record = shown.record()["item"]
    assert isinstance(record, dict)
    assert (record["holder"], record["own"], record["chain"], record["root"]) == (
        "maintainer",
        "postponed",
        [BLOCKER, PULL],
        f"#{PULL}",
    )


def test_s158_14_the_drill_is_one_recursive_query_over_links_to_depth_20(cache: Cache, forge: Forge) -> None:
    for n in range(100, 130):  # a wait chain 30 deep: #100 waits on #101 ... on #129
        forge.put(issue(n, waits_on=() if n == 129 else (ref(n + 1),)))
    forge.put(issue(99, waits_on=(ref(100),)))  # what waits on #100, one level up
    cache.read([ref(n) for n in range(99, 130)], max_age=DAY)
    assert "WITH RECURSIVE" in item_cache.DRILL
    found = cache.drill(ref(100), items_show.DEPTH)
    assert set(found) == {ref(n) for n in range(101, 121)} | {ref(99)}  # 20 levels down, and one up
    assert found[0] == ref(101) and found[-1] == ref(120)  # nearest first
    assert cache.drill(ref(ISSUE), items_show.DEPTH) == ()  # nothing stored for #4 yet


def test_s158_14_the_drill_reads_what_a_newly_read_row_links_to() -> None:
    store = Store([issue(1, waits_on=(ref(2),)), issue(2, children=(ref(3),)), issue(3), issue(5, waits_on=(ref(1),))])
    shown = items_show.show(store, ref(1), GateRecord(), Rules({}), NOW, DAY)
    asked = [r for r, _ in store.reads]
    assert asked[0] == ref(1) and sorted(asked) == [ref(1), ref(2), ref(3), ref(5)]  # each once
    assert shown.waiters == (ref(5),)


# -- S-158-11


def test_s158_11_a_warm_cache_lists_at_most_once_and_reads_no_pull_request(
    cache: Cache, forge: Forge, clock: Clock
) -> None:
    for n in range(20, 34):  # 14 open pull requests besides the fixture's
        forge.put(pull(n))
    items_show.show(cache, ref(ISSUE), GateRecord(), S149_3, NOW, DAY)
    lists, reads = list(forge.list_reads), list(forge.item_reads)
    clock.at = T0 + dt.timedelta(hours=2)
    items_show.show(cache, ref(ISSUE), GateRecord(), S149_3, clock.at, DAY)
    assert forge.list_reads == lists and len(lists) <= 1  # warm: no list query, and at most one in all
    assert forge.item_reads == reads  # no read per pull request, nor of the drill


def test_s158_11_the_logic_starts_no_process_and_no_merge_gate() -> None:
    tree = ast.parse((SRC / "items_show.py").read_text(encoding="utf-8"))
    imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    named = {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    assert not {"subprocess", "os"} & imported
    assert not {"pr_gate", "gh_call", "item_cache", "cli"} & named


# -- S-158-15


def test_s158_15_the_cache_line_and_json_name_the_read_and_walk_ages(cache: Cache) -> None:
    walked = model.WalkReading(Walk.WAITING, "no tier's row names it", Holder.POSTPONED)
    gate = GateRecord(T0 + dt.timedelta(minutes=1), {ref(ISSUE): walked})
    shown = items_show.show(cache, ref(ISSUE), gate, S149_3, NOW, DAY)
    assert shown.lines()[-1] == "  cache:   read 4 min ago; walked 3 min ago (tick 09:01 UTC)"
    assert "  walk:    waiting: no tier's row names it" in shown.lines()
    record = shown.record()
    assert record["schema"] == 1 and set(record) == {"schema", "item", "cache"}
    assert record["cache"] == {
        "read_at": T0.isoformat(),
        "walked_at": (T0 + dt.timedelta(minutes=1)).isoformat(),
        "listed_at": (T0 - item_cache.CURSOR_OVERLAP).isoformat(),
        "fresh": False,
        "read_only": None,
    }


def test_s158_15_an_item_the_tick_did_not_walk_reads_not_walked_and_no_verdict(cache: Cache) -> None:
    shown = items_show.show(cache, ref(PULL), GateRecord(T0), S149_3, NOW, DAY)
    assert "  walk:    not walked: no tick read it since 2026-12-15 09:00 UTC" in shown.lines()
    assert shown.lines()[-1] == "  cache:   read 4 min ago; not walked"
    assert shown.record()["cache"]["walked_at"] is None  # type: ignore[index]
    text = json.dumps(shown.record()) + "\n".join(shown.lines())
    assert "verdict" not in text and "pr_gate" not in text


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
    gate = items_show.gate_record(tmp_path, REPO, own_repo=True)
    assert gate.at == T0
    assert set(gate.walked) == {ref(ISSUE)} and gate.walked[ref(ISSUE)].walk is Walk.WAITING
    assert gate.handed == {ref(BLOCKER): T0}
    assert items_show.gate_record(tmp_path, "acme/other", own_repo=False) == GateRecord()


# -- S-158-16


def test_s158_16_fresh_reads_n_and_its_drill_again_and_nothing_else(cache: Cache, forge: Forge) -> None:
    items_show.show(cache, ref(ISSUE), GateRecord(), S149_3, NOW, DAY)
    lists = list(forge.list_reads)
    del forge.item_reads[:]
    shown = items_show.show(cache, ref(ISSUE), GateRecord(), S149_3, NOW, dt.timedelta(0))
    assert forge.item_reads == [ref(ISSUE), ref(BLOCKER), ref(PULL)]  # each once, from GitHub
    assert forge.list_reads == lists  # no list read
    assert shown.fresh and "read now (--fresh)" in shown.lines()[-1]
    assert {k for k in (cache.known(ref(n)) for n in (ISSUE, BLOCKER, PULL)) if k is not None} != set()
    assert all(cache.known(ref(n)) == Known(forge.facts[ref(n)], T0) for n in (ISSUE, BLOCKER, PULL))


# -- S-158-17


def test_s158_17_an_unread_link_is_named_and_an_unread_n_raises() -> None:
    store = Store([issue(1, waits_on=(ref(2),))], broken=[ref(2)])
    shown = items_show.show(store, ref(1), GateRecord(), Rules({}), NOW, DAY)
    assert "  link:    #2: unread: HTTP 502" in shown.lines()
    assert shown.record()["item"]["unread"] == [{"ref": f"{REPO}#2", "why": "HTTP 502"}]  # type: ignore[index]
    with pytest.raises(ReleaseError, match="acme/widget#2 can't be read: HTTP 502"):
        items_show.show(store, ref(2), GateRecord(), Rules({}), NOW, DAY)


# -- S-158-18


def test_s158_18_compare_prints_one_line_per_field_that_differs_or_same() -> None:
    mine = {"holder": "maintainer", "own": "postponed", "chain": [11, 9], "root": "#9", "clears": "x", "walk": None}
    assert items_show.compared(mine, dict(mine)) == ["compare: same"]
    theirs = dict(mine, holder="agent", chain=[11], walk="waiting")
    assert items_show.compared(mine, theirs) == [
        'compare: holder: items show "maintainer", status --item "agent"',
        "compare: chain: items show [11, 9], status --item [11]",
        'compare: walk: items show null, status --item "waiting"',
    ]


def test_s158_18_status_items_output_is_unchanged() -> None:
    assert cli.ITEM_SCHEMA == 2
    assert cli.WALK_KEYS == ("walk", "reason", "until", "session", "holder", "verdict", "verdict_error")
    assert cli.PLACING_KEYS == ("own", "chain", "root", "clears")


# -- the CLI: S-158-11, S-158-16 to S-158-18 end to end


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    clone = tmp_path / "clone"
    subprocess.run(["git", "init", "-q", str(clone)], check=True)
    subprocess.run(["git", "-C", str(clone), "commit", "-q", "--allow-empty", "-m", "x"], check=True, env=GIT_ENV)
    subprocess.run(["git", "-C", str(clone), "remote", "add", "origin", f"https://github.com/{REPO}.git"], check=True)
    return clone


def run(
    checkout: Path, forge: Forge, *words: str, status: Mapping[str, object] | None = None
) -> tuple[int, list[ItemRef]]:
    asked: list[ItemRef] = []

    def status_of(top: Path) -> items_show.StatusRun:
        def ran(found: ItemRef) -> Mapping[str, object]:
            asked.append(found)
            if status is None:
                raise AssertionError("status --item runs only with --compare")
            return status

        return ran

    code = cli.main(
        ["items", "show", *words, "--repo", str(checkout)],
        item_reads=lambda top, bot_login: forge,
        item_rules=lambda top, repo, cache, fresh: S149_3,
        status_runs=status_of,
        now=NOW,
    )
    return code, asked


def test_s158_17_the_cli_exits_0_with_a_link_unread_and_1_with_n_unread(
    checkout: Path, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.broken.add(ref(PULL))
    assert run(checkout, forge, str(ISSUE)) == (0, [])
    found = json.loads(capsys.readouterr().out)  # spec 161: the answer, JSON off a terminal
    assert found["ref"] == f"{REPO}#4" and found["open"] is True
    assert found["unread"] == [{"ref": f"{REPO}#9", "why": f"{REPO}#9 can't be read: HTTP 502"}]
    forge.broken.add(ref(ISSUE))
    code, _ = run(checkout, forge, str(ISSUE), "--fresh")
    assert code == 1 and "items show: acme/widget#4 can't be read" in capsys.readouterr().err


def test_s158_18_the_cli_compares_with_status_item_only_on_compare(
    checkout: Path, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    status = {"holder": "maintainer", "own": "postponed", "chain": [11, 9], "root": "#9", "walk": None}
    status["clears"] = "answer"
    code, asked = run(checkout, forge, str(ISSUE), "--compare", "--json", status=status)
    found = json.loads(capsys.readouterr().out)
    assert code == 0 and asked == [ref(ISSUE)]
    assert found["schema"] == 1 and found["item"]["holder"] == "maintainer"
    assert [line.split(":")[1].strip() for line in found["compare"]] == ["clears"]
    assert run(checkout, forge, str(ISSUE), "-R", REPO) == (0, [])  # no status --item without --compare


def test_s158_16_the_cli_fresh_reads_with_max_age_0(checkout: Path, forge: Forge) -> None:
    run(checkout, forge, str(ISSUE))
    del forge.item_reads[:]
    lists = list(forge.list_reads)
    run(checkout, forge, str(ISSUE), "--fresh")
    assert forge.item_reads == [ref(ISSUE), ref(BLOCKER), ref(PULL)] and forge.list_reads == lists


# -- S-158-24, S-158-26


def test_s158_24_items_show_imports_no_cache_and_runs_on_a_fake_source() -> None:
    tree = ast.parse((SRC / "items_show.py").read_text(encoding="utf-8"))
    imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    imported |= {f"shipmill.{a.name}" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    assert not {"sqlite3", "shipmill.item_cache"} & imported
    store = Store([issue(1)])
    assert items_show.show(store, ref(1), GateRecord(), Rules({}), NOW, DAY).placement is not None


def test_s158_26_the_counts_are_written_into_the_specs_verification() -> None:
    text = SPEC.read_text(encoding="utf-8")
    verification = text.split("## Verification", 1)[1]
    assert "S-158-26" in verification and "items show" in verification and "status --item" in verification


def test_s158_14_the_drill_reads_n_s_parent_and_waiters_one_level_and_no_further() -> None:
    parent = issue(1, children=(ref(2), ref(3)), waits_on=(ref(7),))
    store = Store([parent, issue(2, parent=ref(1)), issue(3), issue(6, waits_on=(ref(2),)), issue(7), issue(8)])
    store.facts[ref(6)] = issue(6, waits_on=(ref(2), ref(8)))
    items_show.show(store, ref(2), GateRecord(), Rules({}), NOW, DAY)
    assert sorted(r for r, _ in store.reads) == [ref(1), ref(2), ref(6)]  # not #3, #7 or #8


def test_s158_14_the_drill_names_a_closed_item_and_goes_no_further(cache: Cache, forge: Forge) -> None:
    forge.put(issue(40, waits_on=(ref(41),)))
    forge.put(ItemFacts(ref(41), Kind.ISSUE, open=False, closed_at=iso(T0), updated_at=iso(T0), waits_on=(ref(42),)))
    forge.put(issue(42))
    items_show.show(cache, ref(40), GateRecord(), Rules({}), NOW, DAY)
    assert ref(41) in forge.item_reads and ref(42) not in forge.item_reads
    assert cache.drill(ref(40), items_show.DEPTH) == (ref(41),)


class Unlisted(Forge):
    """A fake GitHub whose list read of one repo fails, as for a repo the token can't read"""

    def __init__(self, gone: str) -> None:
        super().__init__()
        self.gone = gone

    def listing(self, repo: str) -> item_list.Listing:
        if repo.casefold() == self.gone:
            self.list_reads.append(repo)
            raise ReleaseError("Could not resolve to a Repository with the name 'other/gone'.")
        return super().listing(repo)


def test_s158_17_a_failed_list_read_of_a_linked_repo_leaves_its_items_unread(tmp_path: Path, clock: Clock) -> None:
    forge = Unlisted("other/gone")
    forge.put(issue(ISSUE, waits_on=(ItemRef("other/gone", 1),)))
    cache = Cache(tmp_path / "shipmill", forge, clock, listed_mounts=LOCAL)
    shown = items_show.show(cache, ref(ISSUE), GateRecord(), S149_3, NOW, DAY)
    cache.close()
    assert forge.item_reads == [ref(ISSUE)]  # the unlisted repo's item is not read one by one
    why = "the list read of other/gone failed: Could not resolve to a Repository with the name 'other/gone'."
    assert shown.unread == (Unread(ItemRef("other/gone", 1), why),)
    assert f"  link:    other/gone#1: unread: {why}" in shown.lines()


def test_s158_17_the_cli_exits_0_when_a_linked_repos_list_read_fails(
    checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Unlisted("other/gone")
    forge.put(issue(ISSUE, waits_on=(ItemRef("other/gone", 1),)))
    assert run(checkout, forge, str(ISSUE)) == (0, [])
    (unread,) = json.loads(capsys.readouterr().out)["unread"]  # spec 161: the answer, JSON off a terminal
    assert unread["ref"] == "other/gone#1" and unread["why"].startswith("the list read of other/gone failed")


def test_s158_17_the_cli_exits_1_when_ns_own_repo_cant_be_listed(
    checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Unlisted(REPO.casefold())
    forge.put(issue(ISSUE))
    assert run(checkout, forge, str(ISSUE)) == (1, [])
    assert "items show: acme/widget#4 can't be read: the list read of acme/widget failed" in capsys.readouterr().err


def test_s158_15_a_read_only_cache_says_so_on_its_cache_line_and_in_json(cache: Cache) -> None:
    shown = dataclasses.replace(items_show.show(cache, ref(PULL), GateRecord(), S149_3, NOW, DAY), read_only="ro")
    assert shown.lines()[-1] == "  cache:   read 4 min ago; not walked; read-only: ro"
    assert shown.record()["cache"]["read_only"] == "ro"  # type: ignore[index]


def test_s158_15_a_malformed_until_in_tick_json_names_the_file() -> None:
    record = {"number": 1, "walk": "backoff", "reason": "r", "own": "agent", "until": "soon"}
    with pytest.raises(ReleaseError, match="tick.json: an item's until is an ISO time, got 'soon'"):
        items_show.walk_reading(record)


def test_s158_14_items_show_derives_with_this_versions_triage_rules(checkout: Path, cache: Cache) -> None:
    from shipmill.state import triage

    rules = cli._item_rules_of(lambda: "maint", "", Openssl(), UrllibApi(), checkout)(checkout, REPO, cache, False)
    assert isinstance(rules, triage.TriageRules) and rules.retry == dt.timedelta(hours=24) and rules.land is None


def test_s158_11_the_land_levels_hold_read_is_a_kept_answer(checkout: Path, cache: Cache) -> None:
    """With [agents], the rules read the effective land level: the config's, lowered under an open
    shipmill-hold, whose read is an answer the cache keeps an hour (D-196), so a warm run reads none"""
    (checkout / ".github").mkdir()
    (checkout / ".github" / "shipmill.toml").write_text(
        '[agents]\nprompt = "/t"\n\n[autonomy]\nland = "act"\n', encoding="utf-8"
    )
    cmd = ["gh", "issue", "list", "-R", REPO, "--label", "shipmill-hold", "--state", "open", "--json", "number"]
    rules_of = cli._item_rules_of(lambda: "maint", "", Openssl(), UrllibApi(), checkout)
    cache.keep(json.dumps({"command": cmd}), json.dumps({"stdout": "[]", "stderr": ""}), NOW)
    assert rules_of(checkout, REPO, cache, False).land == "act"  # type: ignore[attr-defined]
    cache.keep(json.dumps({"command": cmd}), json.dumps({"stdout": '[{"number": 3}]', "stderr": ""}), NOW)
    assert rules_of(checkout, REPO, cache, False).land == "propose"  # type: ignore[attr-defined]


def test_s158_11_the_host_and_app_logins_are_kept_answers(
    checkout: Path, cache: Cache, clock: Clock, tmp_path: Path
) -> None:
    """#2913: the rules' setup reads the host's login (`gh api user`, with no maintainer configured)
    and the App's bot login (GET /app, with its key on this host) once, then serves both from the
    cache's answers within D-196's hour, so a warm items show reads neither"""
    from shipmill.app import default_key

    from .test_app import APP_ID, BOT, FakeApi, FakeSigner

    (checkout / ".github").mkdir()
    (checkout / ".github" / "shipmill.toml").write_text(
        f'[agents]\nprompt = "/t"\napp_id = {APP_ID}\n', encoding="utf-8"
    )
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

    rules_of = cli._item_rules_of(login, "", FakeSigner(), api, home)
    hold = ["gh", "issue", "list", "-R", REPO, "--label", "shipmill-hold", "--state", "open", "--json", "number"]
    cache.keep(json.dumps({"command": hold}), json.dumps({"stdout": "[]", "stderr": ""}), NOW)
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
    assert [str(r) for r in cache.drill(ref(ISSUE), items_show.DEPTH)] == ["Acme/Widget#50", f"{REPO}#{BLOCKER}"]


def test_s158_14_items_show_derives_s149_3_with_the_real_triage_rules() -> None:
    """#2938's S-149-3 facts through this version's triage rules, not the fixture rules: the
    owner's postponed issue reads POSTPONED and its chain reaches its open blocker #5, which waits
    on the pull request with no clause (test_s158_pull_rows places the fixture through its closing
    pull request); a chain with nothing to clear ends on its root"""
    from shipmill.state import triage

    from .test_s158_triage_rules import s149_3

    rules = triage.TriageRules(triage.Setup(), triage.Releases(), dt.timedelta(hours=4))
    shown = items_show.show(Store(s149_3()), ref(ISSUE), GateRecord(), rules, NOW, DAY)
    assert shown.reading is not None and shown.reading.item.state == "POSTPONED"
    assert shown.placement is not None and (shown.placement.chain, shown.placement.root) == ((5,), 5)
    assert "  chain:   #5; root #5" in shown.lines()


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
    drilled = items_show.drill(store, ref(ISSUE), DAY)
    assert epic in drilled.known and ItemRef("other/repo", 2) not in drilled.known and grand not in drilled.known
