"""Spec 161 section 10 (D-217): `items show --fresh` is a debugging read that reads everything its
answer uses live, kept answers and the open set the start predicate counts included"""

import datetime as dt
from pathlib import Path

import pytest

from shipmill.commands import items_show
from shipmill.domain.items import source
from shipmill.store.answers import ANSWER_AGE, StoredReads
from shipmill.store.cache import Cache

from . import item_commands
from .test_s158_item_cache import LOCAL, OTHER, REPO, Clock, Forge, issue, ref
from .test_s158_items_show import ISSUE, NOW, S149_3
from .test_s158_items_show import checkout as checkout  # noqa: F401  (a fixture)
from .test_s158_items_show import forge as forge  # noqa: F401  (a fixture)

LONE = 30  # an open issue of N's repo that no link of N reaches: the open set alone counts it
ACROSS = 5  # an issue of another repo N's drill reaches


def show(checkout: Path, forge: Forge, *words: str) -> int:
    return item_commands.main(
        ["items", "show", *words, "--repo", str(checkout)],
        item_reads=lambda top, bot_login: forge,
        item_rules=lambda settings, top, repo, cache, fresh: S149_3,
        now=NOW,
    )


# proves: S-161-40
def test_s161_40_fresh_reads_the_open_set_and_every_repo_the_drill_reaches_live(
    checkout: Path, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    """A warm cache: --fresh still reads N's repo's list, N, its drill and the open set's rows
    with max_age 0 (a row read a moment ago is read again), and list-reads the other repo the
    drill reaches, once"""
    forge.put(issue(ISSUE, waits_on=(ref(11), ref(ACROSS, OTHER))))
    forge.put(issue(ACROSS, repo=OTHER))
    forge.put(issue(LONE))
    assert show(checkout, forge, str(ISSUE)) == 0, capsys.readouterr().err
    del forge.list_reads[:]
    del forge.item_reads[:]
    assert show(checkout, forge, str(ISSUE), "--fresh") == 0, capsys.readouterr().err
    assert sorted(forge.list_reads) == sorted([REPO, OTHER])
    assert {ref(ISSUE), ref(11), ref(9), ref(LONE), ref(ACROSS, OTHER)} <= set(forge.item_reads)


# proves: S-161-40
def test_s161_40_fresh_serves_no_kept_answer_of_the_rules_repo_reads(tmp_path: Path, forge: Forge) -> None:
    """The triage rules' repo reads go through StoredReads at max_age 0 under --fresh: an answer
    kept a minute ago is read again, where by default (D-211) it answers as it is"""
    clock = Clock()
    cache = Cache(tmp_path / "shipmill", forge, clock, listed_mounts=LOCAL)
    asked: list[str] = []

    def run(query: str, variables: dict[str, str | int]) -> dict[str, object]:
        asked.append(query)
        return {"data": {"n": len(asked)}}

    try:
        StoredReads(cache, ANSWER_AGE).through(run)("{ tags }", {})
        clock.at += dt.timedelta(minutes=1)
        assert StoredReads(cache, source.AS_IS).through(run)("{ tags }", {}) == {"data": {"n": 1}}
        assert StoredReads(cache, dt.timedelta(0)).through(run)("{ tags }", {}) == {"data": {"n": 2}}
    finally:
        cache.close()


# proves: S-161-40
def test_s161_40_help_calls_fresh_a_debugging_read(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        items_show.run(["--help"])
    said = " ".join(capsys.readouterr().out.split())
    assert "debugging read that reads everything live" in said
    assert "the read a workflow uses" in said
