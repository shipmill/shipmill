"""Spec 158's writers: the triage read and pr_gate.py's read of a pull request write the facts of
what they read in full to the item cache (the facts extraction), and the gate's tick writes no row (S-158-8)"""

import datetime as dt
import io
import re
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands.gate import listing_verdicts
from shipmill.commands.script_pr__gate import (
    PULL_FACT_KEYS,
    Asked,
    Exit,
    Place,
    PrGate,
    record_pull,
)
from shipmill.domain import reference
from shipmill.domain.items import item, item_marks, kind, source
from shipmill.forge import item_facts
from shipmill.forge.gate_threads import pull_field
from shipmill.host.origin_head import state_folder
from shipmill.store.cache import Cache, NoReads
from shipmill.store.codec import EXTRACTION
from shipmill.store.files import NAME

from . import gate_command, items, threads
from . import watch_out as watch
from .test_s166_store import LOCAL

READ_AT = dt.datetime(2026, 12, 15, 10, 0, tzinfo=dt.UTC)
HEAD = "a" * 40


def checkout(tmp_path: Path) -> Path:
    clone = tmp_path / "clone"
    subprocess.run(["git", "init", "-q", str(clone)], check=True)
    return clone


WAITS = threads.waits_on("acme/widget#5", "it lands first", repo="acme/widget")  # `shipmill wait`'s pair


def thread(**fields: Any) -> dict[str, Any]:
    """A pull request's thread as pr_gate.py's pull_field reads it, its facts included"""
    comments = [
        {
            "author": {"__typename": "User", "login": "roman"},
            "authorAssociation": "OWNER",
            "body": WAITS if i == 59 else f"note {i}",  # S-160-23: what it depends on, the newest
            "createdAt": f"2026-12-01T10:{i:02d}:00Z",
            "lastEditedAt": None,
            "url": f"https://github.com/acme/widget/pull/9#c{i}",
        }
        for i in range(60)
    ]
    return {
        "headRefName": "build/9",
        "author": {"__typename": "User", "login": "roman"},
        "authorAssociation": "OWNER",
        "createdAt": "2026-12-01T09:00:00Z",
        "comments": {"pageInfo": {"hasPreviousPage": False}, "nodes": comments},
        "timelineItems": {"pageInfo": {"hasPreviousPage": False}, "nodes": []},
        "number": 9,
        "title": "Plans page",
        "body": "Serves: G-2\n\nDepends on #5\n\nFixes #7",  # its Depends on line holds nothing (S-160-23)
        "state": "OPEN",
        "closedAt": None,
        "updatedAt": "2026-12-14T10:00:00Z",
        "labels": {"nodes": [{"name": "agent"}]},
        "headRefOid": HEAD,
        "baseRefName": "main",
        "isDraft": False,
        "mergeStateStatus": "CLEAN",
        "isCrossRepository": False,
        "assignees": {"nodes": []},
        "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "SUCCESS"}}}]},
        "repository": {"nameWithOwner": "acme/widget"},
        **fields,
    }


def row_of(folder: Path, ref: reference.ItemRef) -> source.Known | None:
    cache = Cache(folder, NoReads(), listed_mounts=LOCAL)
    try:
        return cache.known(ref)
    finally:
        cache.close()


def test_item_cache_pr_gates_read_of_a_pull_request_writes_its_facts_in_full(tmp_path: Path) -> None:
    clone = checkout(tmp_path)
    err = io.StringIO()
    record_pull(thread(), str(clone), READ_AT, err)
    folder = state_folder(clone)
    assert folder is not None
    known = row_of(folder, reference.ItemRef("acme/widget", 9))
    assert err.getvalue() == ""
    assert known is not None and known.read_at == READ_AT
    facts = known.facts
    assert facts.kind is kind.Kind.PULL and facts.title == "Plans page"
    # S-160-18: the facts hold no goal; a pull's `Serves:` line is read from its text (#2983)
    assert item_marks.goal_of(facts, None) is None
    assert facts.waits_on == (reference.ItemRef("acme/widget", 5),)
    assert facts.pull == item.PullFacts(HEAD, "main", False, item.MergeState("CLEAN"), item.Rollup.SUCCESS)
    # its whole thread (#2960)
    assert len(facts.comments) == 60
    assert facts.comments[0].at == dt.datetime(2026, 12, 1, 10, 0, tzinfo=dt.UTC)


def test_s158_31_pr_gates_read_records_the_login_it_extracted_with(tmp_path: Path) -> None:
    """#3098: pr_gate.py's row records the --bot-login its facts were extracted with, folded"""
    clone = checkout(tmp_path)
    record_pull(thread(), str(clone), READ_AT, io.StringIO(), "Shipmill-Acme[bot]")
    folder = state_folder(clone)
    assert folder is not None
    with closing(sqlite3.connect(folder / NAME)) as db:
        rows = db.execute("SELECT key, login, extraction FROM items").fetchall()
    assert rows == [("acme/widget#9", "shipmill-acme[bot]", EXTRACTION)]


def test_2960_a_thread_read_holding_only_its_newest_comments_writes_nothing(tmp_path: Path) -> None:
    clone = checkout(tmp_path)
    err = io.StringIO()
    capped = thread()
    capped["comments"]["pageInfo"]["hasPreviousPage"] = True
    record_pull(capped, str(clone), READ_AT, err)
    folder = state_folder(clone)
    assert folder is not None and row_of(folder, reference.ItemRef("acme/widget", 9)) is None
    assert err.getvalue() == "item cache: not written: #9's read holds only its newest comments\n"


def test_item_cache_a_thread_read_without_the_facts_writes_nothing(tmp_path: Path) -> None:
    clone = checkout(tmp_path)
    older = {k: v for k, v in thread().items() if k != "mergeStateStatus"}
    record_pull(older, str(clone), READ_AT, io.StringIO())
    folder = state_folder(clone)
    assert folder is not None and not folder.exists()


def test_item_cache_the_thread_read_asks_for_the_facts() -> None:
    field = pull_field(9)
    for key in PULL_FACT_KEYS:
        assert key in field


def test_item_cache_the_triage_read_extracts_an_issues_facts(tmp_path: Path) -> None:

    node = {
        "number": 7,
        "title": "Plans page",
        "body": items.body(serves=("G-2",)),  # shipmill's own body, its pair (spec 160)
        "createdAt": "2026-12-01T09:00:00Z",
        "updatedAt": "2026-12-01T10:00:00Z",
        "author": {"__typename": "User", "login": "roman"},
        "authorAssociation": "OWNER",
        "labels": {"nodes": []},
        "comments": {"nodes": []},
        "timelineItems": {"nodes": []},
        "blockedBy": {"nodes": []},
        "subIssues": {"nodes": []},
        "parent": None,
    }
    facts = item_facts.issue_facts(node, ("acme", "widget"))
    assert isinstance(facts, item.ItemFacts) and facts.kind is kind.Kind.ISSUE
    assert str(item_marks.goal_of(facts, None)) == "G-2"


def test_s158_8_the_tick_passes_no_cache_to_the_triage_read_and_pr_gate(tmp_path: Path) -> None:
    assert not watch.triage_asked(watch.watch(tmp_path)).keep_facts
    seen: list[Asked] = []

    def judge(asked: Asked, place: Place) -> PrGate:
        seen.append(asked)
        return PrGate("script pr-gate", Exit.READY, ())

    listing_verdicts("acme/widget", lambda: None, judge)([3, 4], tmp_path, None)
    assert [asked.cache for asked in seen] == [False]
    assert Asked(prs=(3,), repo="acme/widget", bot_login="shipmill-acme[bot]").cache  # as the merge asks it


def test_s158_8_pr_gate_takes_no_cache(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as left:
        gate_command.main(["--help"])
    assert left.value.code == 0
    assert "--no-cache" in capsys.readouterr().out


def top_fields(selection: str) -> set[str]:
    """The field names a GraphQL selection asks for at its own level, their arguments and
    sub-selections left out"""
    found: set[str] = set()
    depth = 0
    for token in re.findall(r"[{}()]|\w+", selection):
        if token in "{(":
            depth += 1
        elif token in "})":
            depth -= 1
        elif depth == 0:
            found.add(token)
    return found


def test_pr_gates_thread_read_asks_for_every_field_the_pull_facts_read() -> None:
    """#2939: pull_facts reads what PULL_FACTS asks for; pr_gate.py's thread read hands it its own
    answer, so it asks for each of those fields too"""
    whole = pull_field(9)
    inner = whole[whole.index("{") + 1 : whole.rindex("}")]
    missing = top_fields(item_facts.PULL_FACTS) - top_fields(inner)
    assert not missing, f"pr_gate.py's thread read lacks {sorted(missing)}"
