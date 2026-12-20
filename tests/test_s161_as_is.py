"""Spec 161, as amended in #3116 (D-211): `items show` answers from the item cache as it is by
default, reading only what the cache doesn't have, and `--fresh` is the one way past it"""

import datetime as dt
import json
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from shipmill import cli, item_cache, item_list, items_show, model
from shipmill.app import Openssl, UrllibApi
from shipmill.errors import ReleaseError
from shipmill.item_cache import Cache
from shipmill.model import AS_IS, GateRecord

from .test_s158_item_cache import REPO, Clock, Forge, issue, pull, ref
from .test_s158_items_show import BLOCKER, ISSUE, NOW, PULL, S149_3
from .test_s158_items_show import cache as cache  # noqa: F401  (a fixture)
from .test_s158_items_show import checkout as checkout  # noqa: F401  (a fixture)
from .test_s158_items_show import clock as clock  # noqa: F401  (a fixture)
from .test_s158_items_show import forge as forge  # noqa: F401  (a fixture)
from .test_s161_items_show import WIP, candidate, held, never, taken
from .test_s161_items_show import lone as lone  # noqa: F401  (a fixture)

MONTH = dt.timedelta(days=30)
HOLD = model.Labels.of(["shipmill-hold"])


def show(checkout: Path, forge: Forge, *words: str, now: dt.datetime = NOW) -> int:
    return cli.main(
        ["items", "show", *words, "--repo", str(checkout)],
        item_reads=lambda top, bot_login: forge,
        item_rules=lambda top, repo, cache, fresh: S149_3,
        now=now,
    )


def as_is(cache: Cache, number: int, **fields: object) -> model.ItemGraph:
    """N's answer as the CLI asks for it by default: every bound `AS_IS`, the listing kept"""
    return items_show.answer(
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


def fresh(cache: Cache, number: int, **fields: object) -> model.ItemGraph:
    """N's answer as the CLI asks for it under --fresh"""
    return items_show.answer(
        cache,
        ref(number),
        GateRecord(),
        fields.pop("rules", S149_3),  # type: ignore[arg-type]
        NOW,
        dt.timedelta(0),
        listed=lambda repo: cache.listing(repo, dt.timedelta(0)),
        later=item_cache.ANSWER_AGE,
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
    limits = items_show.Limits(wip=5, questions=5)
    as_is(cache, ISSUE, rules=WIP, start_of=candidate, limits=limits)
    lists, items = list(lone.list_reads), list(lone.item_reads)
    as_is(cache, ISSUE, rules=WIP, start_of=candidate, limits=limits)
    assert lone.list_reads == lists and lone.item_reads == items


def test_s161_32_the_rules_kept_answers_and_hold_are_served_as_they_are(checkout: Path, cache: Cache) -> None:
    """The rules' repo reads come from the cache's answers at any age, and the land level's hold
    from the kept listing: no `gh` runs"""
    (checkout / ".github").mkdir()
    (checkout / ".github" / "shipmill.toml").write_text(
        '[agents]\nprompt = "/t"\n\n[autonomy]\nland = "act"\n', encoding="utf-8"
    )
    cache.listing(REPO, AS_IS)  # an empty open set, kept
    old = NOW - MONTH
    stored = item_cache.StoredReads(cache, AS_IS, run=lambda q, v: pytest.fail("no read"))
    cache.keep(json.dumps({"graphql": "q", "variables": {}}, sort_keys=True), json.dumps({"data": 1}), old)
    assert stored.run("q", {}) == {"data": 1}
    asked: list[list[str]] = []

    def execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        asked.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "[]", "")

    rules_of = cli._item_rules_of(lambda: "maint", "", Openssl(), UrllibApi(), checkout, execute=execute)
    assert rules_of(checkout, REPO, cache, False).land == "act"  # type: ignore[attr-defined]
    assert not [c for c in asked if c[:1] == ["gh"]]


def test_s161_34_the_rules_hold_and_the_answer_share_one_list_read(checkout: Path, cache: Cache, forge: Forge) -> None:
    (checkout / ".github").mkdir()
    (checkout / ".github" / "shipmill.toml").write_text(
        '[agents]\nprompt = "/t"\n\n[autonomy]\nland = "act"\n', encoding="utf-8"
    )
    forge.put(issue(77, labels=HOLD))

    def execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        assert cmd[:1] != ["gh"], cmd
        return subprocess.CompletedProcess(cmd, 0, "[]", "")

    rules_of = cli._item_rules_of(lambda: "maint", "", Openssl(), UrllibApi(), checkout, execute=execute)
    assert rules_of(checkout, REPO, cache, False).land == "propose"  # type: ignore[attr-defined]
    as_is(cache, ISSUE)
    assert forge.list_reads == [REPO]


def test_s161_32_stored_reads_still_refuse_an_age_past_the_hour_other_than_as_is(cache: Cache) -> None:
    with pytest.raises(ValueError, match="at most"):
        item_cache.StoredReads(cache, dt.timedelta(days=1))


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
    forge.put(issue(ISSUE, labels=model.Labels.of(["moved"]), waits_on=(ref(BLOCKER),)))
    del forge.item_reads[:]
    found = as_is(cache, ISSUE)
    assert found.nodes[ref(ISSUE)].labels == () and forge.item_reads == []
    assert fresh(cache, ISSUE).nodes[ref(ISSUE)].labels == ("moved",)


# -- S-161-34: no kept listing is read once, never guessed


def test_s161_34_a_missing_listing_is_read_once(cache: Cache, forge: Forge) -> None:
    as_is(cache, ISSUE)
    assert forge.list_reads == [REPO]


def test_s161_34_a_kept_listing_reads_back_as_it_was_listed(tmp_path: Path, clock: Clock) -> None:
    forge = Forge()
    blocker = item_list.Blocker(REPO, 3, True, NOW, item_list.Source.LINE)
    forge.put(issue(ISSUE, labels=HOLD), blockers=(blocker,))
    forge.put(pull(PULL))
    first = Cache(tmp_path / "s", forge, clock)
    listed = first.listing(REPO, AS_IS)
    first.close()
    again = Cache(tmp_path / "s", forge, clock)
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
    record = json.loads(item_cache.listing_record(forge.listing(REPO)))
    change(record)  # type: ignore[operator]
    with pytest.raises(ReleaseError, match="kept listing doesn't parse"):
        item_cache.listing_of(json.dumps(record))


def test_s161_34_a_listing_older_than_its_bound_is_read_again(cache: Cache, forge: Forge, clock: Clock) -> None:
    cache.listing(REPO, AS_IS)
    clock.at += dt.timedelta(hours=2)
    cache.listing(REPO, item_cache.ANSWER_AGE)
    cache.listing(REPO, dt.timedelta(0))
    assert forge.list_reads == [REPO, REPO, REPO]


def test_s161_34_with_no_kept_listing_a_failed_list_read_fails_closed(tmp_path: Path, clock: Clock) -> None:
    """The start predicate never reads 'no holds' from a listing it doesn't have"""
    from .test_s158_items_show import Unlisted

    gone = Unlisted(REPO.casefold())
    gone.put(issue(ISSUE))
    broken = Cache(tmp_path / "s", gone, clock)
    broken.read([ref(ISSUE)], max_age=AS_IS)  # N's row kept, its repo never listed
    try:
        with pytest.raises(ReleaseError, match="the list read of acme/widget failed"):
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
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["cache"]["fresh"] is True


def test_s161_35_a_hold_opened_since_holds_under_fresh_alone(cache: Cache, lone: Forge) -> None:
    assert taken(as_is(cache, ISSUE, rules=WIP, start_of=candidate)) == ("yes", "build")
    lone.put(issue(77, labels=HOLD))
    assert taken(as_is(cache, ISSUE, rules=WIP, start_of=candidate)) == ("yes", "build")
    assert set(held(fresh(cache, ISSUE, rules=WIP, start_of=candidate))) == {"hold"}


# -- S-161-36: the answer shows its age


def test_s161_36_the_answer_names_listed_at_and_each_rows_read_at(cache: Cache, forge: Forge, clock: Clock) -> None:
    t0 = clock.at
    as_is(cache, ISSUE)
    clock.at += dt.timedelta(hours=1)
    cache.forget([ref(PULL)])
    found = as_is(cache, ISSUE)
    # spec 162 section 2 reads the open set always, so its oldest row is counted with no limit set
    assert found.cache.listed_at == t0 - item_cache.CURSOR_OVERLAP and found.cache.counted_at == t0
    rows = {r.ref: r.read_at for r in found.cache.rows}
    assert rows == {ref(ISSUE): t0, ref(BLOCKER): t0, ref(PULL): clock.at}


def test_s161_36_the_answer_names_the_oldest_row_of_the_open_set_it_counted(
    cache: Cache, lone: Forge, clock: Clock
) -> None:
    t0 = clock.at
    lone.put(issue(31))
    as_is(cache, ISSUE, rules=WIP, start_of=candidate, limits=items_show.Limits(wip=5))
    clock.at += dt.timedelta(hours=1)
    cache.forget([ref(ISSUE)])
    found = as_is(cache, ISSUE, rules=WIP, start_of=candidate, limits=items_show.Limits(wip=5))
    assert found.cache.counted_at == t0 and {r.ref: r.read_at for r in found.cache.rows}[ref(ISSUE)] == clock.at


def test_s161_36_json_and_text_both_show_the_age(
    checkout: Path, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    assert show(checkout, forge, str(ISSUE), "--json") == 0
    age = json.loads(capsys.readouterr().out)["cache"]
    assert age["listed_at"] is not None and {r["ref"] for r in age["rows"]} >= {f"{REPO}#{ISSUE}"}
    assert all(r["read_at"] for r in age["rows"])
    assert show(checkout, forge, str(ISSUE), "--text") == 0
    (line,) = [x for x in capsys.readouterr().out.splitlines() if x.startswith("cache: ")]
    assert json.loads(line.removeprefix("cache: ")) == age


def test_3172_an_empty_cache_with_agents_set_answers_n(
    checkout: Path, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    """#3172: on an empty item cache, the rules' hold read lists the repo before the rules are
    set, and that list read extracts with the bot login: it reads the login the rules resolve,
    never the rules themselves, so `items show N` answers instead of exiting 2"""
    (checkout / ".github").mkdir()
    (checkout / ".github" / "shipmill.toml").write_text(
        '[agents]\nprompt = "/t"\n\n[autonomy]\nland = "act"\n', encoding="utf-8"
    )
    forge.put(issue(ISSUE))
    logins: list[str | None] = []

    class Logged(Forge):
        """The forge's reads, its list read asking the bot login first, as GitHubReads' does"""

        def __init__(self, bot_login: Callable[[], str | None]) -> None:
            self._bot_login = bot_login

        def __getattr__(self, name: str) -> object:
            return getattr(forge, name)

        def listing(self, repo: str) -> item_list.Listing:
            logins.append(self._bot_login())
            return forge.listing(repo)

    code = cli.main(
        ["items", "show", str(ISSUE), "--repo", str(checkout)],
        item_reads=lambda top, bot_login: Logged(bot_login),
        login=lambda: "maint",
        now=NOW,
    )
    err = capsys.readouterr().err
    assert code == 0, err
    assert forge.list_reads == [REPO] and logins == [None]  # no App key on this host: no bot login
