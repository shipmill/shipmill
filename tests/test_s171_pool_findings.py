"""Spec 171, slice 21 (S-171-36): what a pool review finds is the domain's, read from the pool alone.

`tests/fixtures/pool/2026-12-13-found.json` holds what 0.409.0 found on the pool of
`2026-12-13.json`: as it stood, against a direction, and with the pool `moved` makes, where a focus
proposal is due"""

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import pool_findings, pool_record, pool_text
from shipmill.domain.items.label import Labels
from shipmill.domain.items.pool_findings import CITED, PoolDirection
from shipmill.domain.items.pool_item import Pool, PoolItem
from shipmill.domain.items.pool_proposal import is_proposal_id, ref_of
from shipmill.domain.items.pull_plan import plan_serves

from .test_pool import FIXTURE, fixture_pool, pull

KEPT: dict[str, Any] = json.loads(FIXTURE.with_name("2026-12-13-found.json").read_text(encoding="utf-8"))
DIRECTION = PoolDirection(frozenset({"G-1", "G-15", "G-22", "G-99"}), frozenset({"G-7"}), "0f3a9c2e")
SRC = Path(__file__).resolve().parent.parent / "src" / "shipmill"


def moved(pool: Pool) -> Pool:
    """The pool with no head in focus and its most-waited-on issue put under head #2646"""
    waits = [b for i in pool.items.values() for b in i.blockers]
    most, head = max(sorted(set(waits)), key=waits.count), ref_of(pool.home, 2646)

    def move(item: PoolItem) -> PoolItem:
        names = set(item.labels.names) - {"focus"}
        if item.ref == head:
            return dataclasses.replace(item, labels=Labels.of(names | {"project"}))
        parent = head if item.ref == most else item.parent
        return dataclasses.replace(item, labels=Labels.of(names), parent=parent)

    return Pool(pool.home, {ref: move(item) for ref, item in pool.items.items()})


def found(pool: Pool, viewer: str, direction: PoolDirection | None, slots: int | None) -> pool_findings.Findings:
    return pool_findings.find(pool, viewer, direction, slots, plan_serves)


def as_kept(value: object) -> Any:
    return json.loads(json.dumps(value))


def kept(name: str) -> list[dict[str, Any]]:
    """The release's proposals, each cited line cut at `CITED` characters, the one change since (#2776)"""

    def cut(line: str) -> str:
        return line if len(line) <= CITED else f"{line[: CITED - 3]}..."

    return [{**p, "evidence": {k: cut(v) if k == "cites" else v for k, v in p["evidence"].items()}} for p in KEPT[name]]


def test_s171_36_the_seeds_and_the_digest_are_the_last_releases() -> None:
    pool, viewer = fixture_pool()
    now = found(pool, viewer, None, None)
    assert as_kept([pool_record.serialized(p) for p in now.proposals]) == kept("plain")
    assert as_kept(now.references) == KEPT["references"]
    assert as_kept(now.near) == KEPT["near"]
    assert as_kept(now.items) == KEPT["items"]


def test_s171_36_the_proposals_are_the_last_releases_for_the_same_pool() -> None:
    pool, viewer = fixture_pool()
    for name, read, slots in (("direction", pool, None), ("moved", moved(pool), 1)):
        now = [pool_record.serialized(p) for p in found(read, viewer, DIRECTION, slots).proposals]
        assert as_kept(now) == kept(name), name
    assert {p["kind"] for p in KEPT["moved"]} == {"duplicate", "focus", "no-goal", "idle-goal"}


def test_s171_36_the_findings_read_nothing_but_what_they_are_given() -> None:
    """The findings stand in `domain`, which tests/test_v2_imports.py keeps from GitHub, a process, the
    clock and the environment, and the module that held the pool's marks is gone"""
    for name in ("findings", "held", "item", "proposal", "record", "settle", "text"):
        assert (SRC / "domain" / "items" / f"pool_{name}.py").is_file()
    assert not (SRC / "pool_marks.py").exists()


@pytest.mark.parametrize("text", ["P-0123abc", "P-0123ABCD", "0123abcd", "P-0123abcd ", "P-0123abcg", "P-٠١٢٣٤٥٦٧"])
def test_a_proposal_id_is_p_and_eight_lowercase_hex_digits(text: str) -> None:
    assert is_proposal_id("P-0123abcd") and not is_proposal_id(text)


@pytest.mark.parametrize("times", ['["2026-12-01", "2026-12-01T00:00:00Z"]', '["x", "y"]', "[1, 2]"])
def test_a_held_line_with_a_malformed_time_is_refused(times: str) -> None:
    line = f'Held: 1 self-found issues. <!-- pool:{{"held":{{"7":{times}}}}} -->'
    with pytest.raises(ShipmillError, match="each with its zone"):
        pool_record.held_of(line)


def test_s171_36_changed_a_number_past_eighteen_digits_names_no_item_and_no_goal() -> None:
    """`domain.grammar`'s NUMBER, as every other reader of a reference and a goal id"""
    longest, longer = "9" * 18, "9" * 19
    assert pool_record.parse_ref(f"Acme/App#{longest}") == ref_of("acme/app", int(longest))
    with pytest.raises(ShipmillError, match="no owner/name#N"):
        pool_record.parse_ref(f"Acme/App#{longer}")
    body = f"## Plan\n\n- Serves: G-{longer}, G-{longest}, G-12\n"
    assert pool_findings.plan_serves(pull(9, body), plan_serves) == pool_findings.Serves((f"G-{longest}", "G-12"))


def test_s171_36_changed_a_fence_is_the_grammars() -> None:
    assert pool_text.prose("a\n   ```py\nb\n   ```\nc\n~~~\nd\n~~~\ne") == ["a", "c", "e"]
    assert pool_text.prose("a\n    ```\nb") == ["a", "    ```", "b"]
