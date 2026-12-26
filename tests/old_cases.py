"""Which old whole-tick cases v2's lasting tests hold (spec 173, S-173-21). `holds` names them on the test that does,
each as `<file>::<the start of its name>`, so a name no old test has fails the import. Slice 22 writes the table of
`docs/v2-cases/gate.md` from it and deletes it with the golden files"""

import functools
from collections.abc import Callable

from . import tick_reads
from .tick_cases import LEFT, again_by_v2

HELD_BY: dict[str, list[str]] = {}
"""The lasting tests by the prefix each gave"""


@functools.cache
def cases() -> frozenset[str]:
    """Every old test with a whole tick that starts no session, without its parameters"""
    return frozenset(test.partition("[")[0] for test in tick_reads.load() if test in LEFT or again_by_v2(as_node(test)))


def as_node(test: str) -> str:
    """The test as pytest names it, from its name in the golden files"""
    file, _, name = test.partition("::")
    return f"tests/{file}.py::{name}"


def holds[**P](*prefixes: str) -> Callable[[Callable[P, None]], Callable[P, None]]:
    """The old cases whose names start so are held by the test below"""
    for prefix in prefixes:
        if not any(case.startswith(prefix) for case in cases()):
            raise ValueError(f"no old case starts with {prefix}")

    def held(test: Callable[P, None]) -> Callable[P, None]:
        for prefix in prefixes:
            HELD_BY.setdefault(prefix, []).append(f"{test.__module__.rpartition('.')[2]}::{test.__name__}")
        return test

    return held


def unheld() -> frozenset[str]:
    """The old cases no lasting test names"""
    return frozenset(c for c in cases() if not any(c.startswith(prefix) for prefix in HELD_BY))
