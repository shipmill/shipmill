"""Spec 161, as amended in #3116 (D-211): `items show` answers from the item cache as it is by
default, reading only what the cache doesn't have, and `--fresh` is the one way past it"""

import datetime as dt
import json
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import label
from shipmill.domain.items import listing as items_listing
from shipmill.domain.items.source import AS_IS
from shipmill.domain.items.walk import GateRecord
from shipmill.forge.app_api import UrllibApi
from shipmill.host.app_key import Openssl
from shipmill.ops import item_answer
from shipmill.store.answers import ANSWER_AGE, StoredReads
from shipmill.store.cache import Cache
from shipmill.store.codec import listing_of, listing_record

from . import item_commands
from .conftest import at_origin_head
from .test_s158_item_cache import LOCAL, REPO, Clock, Forge, issue, pull, ref
from .test_s158_items_show import BLOCKER, ISSUE, NOW, PULL, S149_3
from .test_s158_items_show import cache as cache  # noqa: F401  (a fixture)
from .test_s158_items_show import checkout as checkout  # noqa: F401  (a fixture)
from .test_s158_items_show import clock as clock  # noqa: F401  (a fixture)
from .test_s158_items_show import forge as forge  # noqa: F401  (a fixture)
from .test_s161_items_show import WIP, candidate, held, never, taken
from .test_s161_items_show import lone as lone  # noqa: F401  (a fixture)

MONTH = dt.timedelta(days=30)
HOLD = label.Labels.of(["shipmill-hold"])


def show(checkout: Path, forge: Forge, *words: str, now: dt.datetime = NOW) -> int:
    return item_commands.main(
        ["items", "show", *words, "--repo", str(checkout)],
        item_reads=lambda top, bot_login: forge,
        item_rules=lambda settings, top, repo, cache, fresh: S149_3,
        now=now,
    )


def as_is(cache: Cache, number: int, **fields: object) -> item_answer.Answered:
    """N's answer as the CLI asks for it by default: every bound `AS_IS`, the listing kept, and its
    take beside it (spec 162 section 9)"""
    return item_answer.answered(
        cache,
        ref(number),
        GateRecord(),
        fields.pop("rules", S149_3),  # type: ignore[arg-type]
        NOW,
        AS_IS,
        listed=lambda repo: cache.listing(repo, AS_IS),
        later=AS_IS,
        open_age=AS_IS,
        **({"start_of": never} | fields),  # type: ignore[arg-type]
    )


def fresh(cache: Cache, number: int, **fields: object) -> item_answer.Answered:
    """N's answer as the CLI asks for it under --fresh, its take beside it"""
    return item_answer.answered(
        cache,
        ref(number),
        GateRecord(),
        fields.pop("rules", S149_3),  # type: ignore[arg-type]
        NOW,
        dt.timedelta(0),
        listed=lambda repo: cache.listing(repo, dt.timedelta(0)),
        later=ANSWER_AGE,
        open_age=dt.timedelta(days=7),
        **({"start_of": never} | fields),  # type: ignore[arg-type]
    )


# -- S-161-32: a warm default call reads nothing


def test_s161_32_a_warm_default_call_makes_no_read_of_github(
    checkout: Path, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    for n in range(100, 114):  # 14 open pull requests
        forge.put(pull(n))
    assert show(checkout, forge, str(ISSUE)) == 0
    lists, items = list(forge.list_reads), list(forge.item_reads)
    assert show(checkout, forge, str(ISSUE)) == 0
    assert show(checkout, forge, str(ISSUE), now=NOW + MONTH) == 0  # past cache_days: still as it is
    assert forge.list_reads == lists and forge.item_reads == items
    capsys.readouterr()


def test_s161_32_the_start_predicate_counts_the_kept_open_set_with_no_read(cache: Cache, lone: Forge) -> None:
    for n in (31, 32):
        lone.put(issue(n))
    limits = item_answer.Limits(wip=5, questions=5)
    as_is(cache, ISSUE, rules=WIP, start_of=candidate, limits=limits)
    lists, items = list(lone.list_reads), list(lone.item_reads)
    as_is(cache, ISSUE, rules=WIP, start_of=candidate, limits=limits)
    assert lone.list_reads == lists and lone.item_reads == items


def test_s161_32_the_rules_kept_answers_and_hold_are_served_as_they_are(checkout: Path, cache: Cache) -> None:
    """The rules' repo reads come from the cache's answers at any age, and the land level's hold
    from the kept listing: no `gh` runs"""
    (checkout / ".github").mkdir()
    (checkout / ".github" / "shipmill.toml").write_text(
        'name = "demo"\nmode = "off"\n\n[agents]\nprompt = "/t"\n\n[autonomy]\nland = "act"\n', encoding="utf-8"
    )
    at_origin_head(checkout)
    cache.listing(REPO, AS_IS)  # an empty open set, kept
    old = NOW - MONTH
    run = StoredReads(cache, AS_IS).through(lambda q, v: pytest.fail("no read"))
    cache.keep_answer(json.dumps({"graphql": "q", "variables": {}}, sort_keys=True), json.dumps({"data": 1}), old)
    assert run("q", {}) == {"data": 1}
    asked: list[list[str]] = []

    def execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        asked.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "[]", "")

    rules_of = item_commands.rules_on(lambda: "maint", "", Openssl(), UrllibApi(), checkout, execute=execute)
    assert rules_of(checkout, REPO, cache, False).land == "act"  # type: ignore[attr-defined]
    assert not [c for c in asked if c[:1] == ["gh"]]


def test_s161_34_the_rules_hold_and_the_answer_share_one_list_read(checkout: Path, cache: Cache, forge: Forge) -> None:
    (checkout / ".github").mkdir()
    (checkout / ".github" / "shipmill.toml").write_text(
        'name = "demo"\nmode = "off"\n\n[agents]\nprompt = "/t"\n\n[autonomy]\nland = "act"\n', encoding="utf-8"
    )
    at_origin_head(checkout)
    forge.put(issue(77, labels=HOLD))

    def execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        assert cmd[:1] != ["gh"], cmd
        return subprocess.CompletedProcess(cmd, 0, "[]", "")

    rules_of = item_commands.rules_on(lambda: "maint", "", Openssl(), UrllibApi(), checkout, execute=execute)
    assert rules_of(checkout, REPO, cache, False).land == "propose"  # type: ignore[attr-defined]
    as_is(cache, ISSUE)
    assert forge.list_reads == [REPO]


def test_s161_32_stored_reads_still_refuse_an_age_past_the_hour_other_than_as_is(cache: Cache) -> None:
    with pytest.raises(ValueError, match="at most"):
        StoredReads(cache, dt.timedelta(days=1))


# -- S-161-33: a row the cache doesn't have is read, alone


def test_s161_33_a_missing_row_reads_that_row_alone(cache: Cache, forge: Forge) -> None:
    as_is(cache, ISSUE)
    lists = list(forge.list_reads)
    del forge.item_reads[:]
    cache.forget([ref(BLOCKER)])
    as_is(cache, ISSUE)
    assert forge.item_reads == [ref(BLOCKER)] and forge.list_reads == lists


def test_s161_33_a_kept_row_is_served_however_stale(cache: Cache, forge: Forge) -> None:
    as_is(cache, ISSUE)
    forge.put(issue(ISSUE, labels=label.Labels.of(["moved"]), waits_on=(ref(BLOCKER),)))
    del forge.item_reads[:]
    found = as_is(cache, ISSUE)
    assert found.graph.nodes[ref(ISSUE)].labels == () and forge.item_reads == []
    assert fresh(cache, ISSUE).graph.nodes[ref(ISSUE)].labels == ("moved",)


# -- S-161-34: no kept listing is read once, never guessed


def test_s161_34_a_missing_listing_is_read_once(cache: Cache, forge: Forge) -> None:
    as_is(cache, ISSUE)
    assert forge.list_reads == [REPO]


def test_s161_34_a_kept_listing_reads_back_as_it_was_listed(tmp_path: Path, clock: Clock) -> None:
    forge = Forge()
    blocker = items_listing.Blocker(REPO, 3, True, NOW, items_listing.Source.LINE)
    forge.put(issue(ISSUE, labels=HOLD), blockers=(blocker,))
    forge.put(pull(PULL))
    first = Cache(tmp_path / "s", forge, clock, listed_mounts=LOCAL)
    listed = first.listing(REPO, AS_IS)
    first.close()
    again = Cache(tmp_path / "s", forge, clock, listed_mounts=LOCAL)
    assert again.listing(REPO, AS_IS) == listed and forge.list_reads == [REPO]
    assert again.listed_head(REPO) == listed.default
    again.close()


@pytest.mark.parametrize(
    "change",
    [
        lambda r: r["items"][0].__setitem__("number", True),
        lambda r: r["items"][0].__setitem__("title", 5),
        lambda r: r["items"][0].__setitem__("extra", 1),
        lambda r: r.__setitem__("default", {"branch": None, "commit": "a" * 40, "rollup": None}),
    ],
)
def test_s161_34_a_kept_listing_that_doesnt_parse_is_refused(change: object) -> None:
    forge = Forge()
    forge.put(issue(ISSUE))
    record = json.loads(listing_record(forge.listing(REPO)))
    change(record)  # type: ignore[operator]
    with pytest.raises(ShipmillError, match="kept listing doesn't parse"):
        listing_of(json.dumps(record))


def test_s161_34_a_listing_older_than_its_bound_is_read_again(cache: Cache, forge: Forge, clock: Clock) -> None:
    cache.listing(REPO, AS_IS)
    clock.at += dt.timedelta(hours=2)
    cache.listing(REPO, ANSWER_AGE)
    cache.listing(REPO, dt.timedelta(0))
    assert forge.list_reads == [REPO, REPO, REPO]


def test_s161_34_with_no_kept_listing_a_failed_list_read_fails_closed(tmp_path: Path, clock: Clock) -> None:
    """The start predicate never reads 'no holds' from a listing it doesn't have"""
    from .test_s158_items_show import Unlisted

    gone = Unlisted(REPO.casefold())
    gone.put(issue(ISSUE))
    broken = Cache(tmp_path / "s", gone, clock, listed_mounts=LOCAL)
    broken.read([ref(ISSUE)], max_age=AS_IS)  # N's row kept, its repo never listed
    try:
        with pytest.raises(ShipmillError, match="the list read of acme/widget failed"):
            as_is(broken, ISSUE, start_of=candidate)
    finally:
        broken.close()


def test_s161_34_a_hold_in_the_kept_listing_holds_the_candidate(cache: Cache, lone: Forge) -> None:
    lone.put(issue(77, labels=HOLD))
    assert set(held(as_is(cache, ISSUE, rules=WIP, start_of=candidate))) == {"hold"}


# -- S-161-35: --fresh reads live


def test_s161_35_fresh_lists_and_reads_n_and_its_drill_again(
    checkout: Path, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    assert show(checkout, forge, str(ISSUE)) == 0
    lists = list(forge.list_reads)
    del forge.item_reads[:]
    assert show(checkout, forge, str(ISSUE), "--fresh") == 0
    assert forge.list_reads == [*lists, REPO] and forge.item_reads == [ref(ISSUE), ref(BLOCKER), ref(PULL)]


def test_s161_35_a_hold_opened_since_holds_under_fresh_alone(cache: Cache, lone: Forge) -> None:
    assert taken(as_is(cache, ISSUE, rules=WIP, start_of=candidate)) == ("yes", "build")
    lone.put(issue(77, labels=HOLD))
    assert taken(as_is(cache, ISSUE, rules=WIP, start_of=candidate)) == ("yes", "build")
    assert set(held(fresh(cache, ISSUE, rules=WIP, start_of=candidate))) == {"hold"}


# -- S-161-36, amended in #3177 (D-216): the answer names no cache age


# proves: S-161-36 (amended in #3177), S-162-16, S-162-18
def test_s161_36_json_and_text_name_no_cache_age(
    checkout: Path, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    """#3177: the answer has no `cache`, in JSON or text, as it is or under --fresh"""
    for words in ((), ("--fresh",)):
        assert show(checkout, forge, str(ISSUE), *words, "--json") == 0
        printed = json.loads(capsys.readouterr().out)
        assert list(printed) == ["ok", "command", "root", "as_of", "nodes", "edges", "detail"], words
        assert show(checkout, forge, str(ISSUE), *words, "--text") == 0
        text = capsys.readouterr().out
        assert text.startswith(f"{REPO}#{ISSUE} ") and "cache" not in text, words


def test_3172_an_empty_cache_with_agents_set_answers_n(
    checkout: Path, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    """#3172: on an empty item cache, the rules' hold read lists the repo before the rules are
    set, and that list read extracts with the bot login: it reads the login the rules resolve,
    never the rules themselves, so `items show N` answers instead of exiting 2"""
    (checkout / ".github").mkdir()
    (checkout / ".github" / "shipmill.toml").write_text(
        'name = "demo"\nmode = "off"\n\n[agents]\nprompt = "/t"\n\n[autonomy]\nland = "act"\n', encoding="utf-8"
    )
    at_origin_head(checkout)
    forge.put(issue(ISSUE))
    logins: list[str | None] = []

    class Logged(Forge):
        """The forge's reads, its list read asking the bot login first, as GitHubReads' does"""

        def __init__(self, bot_login: Callable[[], str | None]) -> None:
            self._bot_login = bot_login

        def __getattr__(self, name: str) -> object:
            return getattr(forge, name)

        def listing(self, repo: str, recorded: object = None) -> items_listing.Listing:
            logins.append(self._bot_login())
            return forge.listing(repo)

    code = item_commands.main(
        ["items", "show", str(ISSUE), "--repo", str(checkout)],
        item_reads=lambda top, bot_login: Logged(bot_login),
        item_rules=item_commands.on_this_host(lambda: "maint"),
        login_of=item_commands.login_on_this_host(),
        now=NOW,
    )
    err = capsys.readouterr().err
    assert code == 0, err
    assert forge.list_reads == [REPO] and logins == [None]  # no App key on this host: no bot login


def test_3195_a_fresh_list_read_before_the_rules_asks_the_app_login_of_no_one_else(
    checkout: Path, tmp_path: Path
) -> None:
    """#3195: the list read keeps what it shows with no login asked of the cache, so under
    --fresh, while the rules are being set, the App's login (GET /app) is read by the list read
    alone, and never inside keep's transaction, where keeping its answer opened a second one"""
    from shipmill.domain.gate.app_identity import default_key

    from .test_app import APP_ID, FakeApi, FakeSigner

    (checkout / ".github").mkdir()
    (checkout / ".github" / "shipmill.toml").write_text(
        f'name = "demo"\nmode = "off"\n\n[agents]\nprompt = "/t"\napp_id = {APP_ID}\n', encoding="utf-8"
    )
    home = tmp_path / "home"
    key = default_key(APP_ID, home)
    key.parent.mkdir(parents=True)
    key.write_text("not a real key\n", encoding="utf-8")
    key.chmod(0o600)
    api = FakeApi()
    login_of = item_commands.login_on(FakeSigner(), api, home)
    ticks = iter(NOW + dt.timedelta(milliseconds=n) for n in range(1000))  # a clock that moves, as a real one does
    forge = Forge()
    forge.put(issue(ISSUE))
    opened: list[Cache] = []
    cache = Cache(
        tmp_path / "shipmill",
        forge,
        lambda: next(ticks),
        listed_mounts=LOCAL,
        login=lambda: login_of(checkout, REPO, opened[0], True),
    )
    opened.append(cache)
    try:
        cache.refresh(REPO)
    finally:
        cache.close()
    assert api.calls == []  # the forge's list read asks no login; refresh asks none of its own
