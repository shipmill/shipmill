"""Spec 173, slice 16: every old whole-tick case that starts no session is held by a lasting test or has an owner who
writes it, so slice 22 can delete the old ones knowing what stands in for each"""

from collections.abc import Iterator
from importlib import import_module
from itertools import combinations
from pathlib import Path

import pytest

from .old_cases import ELSEWHERE, elsewhere, unheld

TESTS = Path(__file__).parent


@pytest.fixture(scope="module", autouse=True)
def named() -> Iterator[None]:
    """`holds` counts a test once its module is imported, whatever part of the suite this run collects"""
    for part in ("tick_*", "run_*", "gate_*", "host_pauses"):
        for path in TESTS.glob(f"test_s173_{part}.py"):
            import_module(f"{__package__}.{path.stem}")
    yield


def test_each_old_case_is_held_here_or_has_its_owner() -> None:
    owned = frozenset[str]().union(*map(elsewhere, ELSEWHERE))
    assert unheld() - owned == frozenset(), "no lasting test names it and nobody has it"


def test_no_two_owners_share_a_case_and_no_name_is_left_over() -> None:
    for one, other in combinations(ELSEWHERE, 2):
        assert elsewhere(one) & elsewhere(other) == frozenset(), (one, other)
    for owner, prefixes in ELSEWHERE.items():
        for prefix in prefixes:
            assert any(case.startswith(prefix) for case in elsewhere(owner)), prefix


def test_an_owner_is_a_test_file_or_a_slice() -> None:
    for owner in ELSEWHERE:
        assert owner.startswith("slice ") or (TESTS.parent / owner).is_file(), owner
