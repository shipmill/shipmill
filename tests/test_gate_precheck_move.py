"""Spec 138, part 6 (#2635): a pre-check move runs the change check on the same tick, with no
--every window; a tick that didn't settle keeps the reads it started with; precheck.json keeps no
pending, tried or writer, and no tick makes D-146's attribution read; a LAUNCH tick's seen ready
time is its at; the docs say so"""

from pathlib import Path

import pytest

from shipmill.domain.gate.gate_records import PrecheckRun
from shipmill.store.gate_records import precheck_run_of

from .test_gate_walk import NOW

ROOT = Path(__file__).resolve().parents[1]


# -- S-138-14: no attribution read; precheck.json without pending, tried, writer; no due


def test_s138_14_a_tick_line_written_with_due_reads_as_before() -> None:
    old = {"moved": ["a"], "requests": 5, "not_modified": 4, "due": NOW.isoformat()}
    assert precheck_run_of(old) == PrecheckRun(("a",), 5, 4)
    assert precheck_run_of(old | {"due": None}) == PrecheckRun(("a",), 5, 4)
    with pytest.raises(ValueError, match="soon"):  # malformed as before
        precheck_run_of(old | {"due": "soon"})
    assert PrecheckRun(("a",), 5, 4, ("moved",)).record() == {
        "moved": ["a"],
        "requests": 5,
        "not_modified": 4,
        "why": ["moved"],
    }


# -- S-138-17: the docs


DOCS = (
    ("skills", "shipmill-setup", "SKILL.md"),
    ("skills", "github-ship-watch", "SKILL.md"),
    ("docs", "install.md"),
    ("docs", "gate-walk.md"),
)


@pytest.mark.parametrize("doc", DOCS, ids=["/".join(d) for d in DOCS])
def test_s138_17_the_docs_say_a_move_runs_the_change_check_on_the_same_tick(doc: tuple[str, ...]) -> None:
    text = " ".join(ROOT.joinpath(*doc).read_text(encoding="utf-8").split())
    assert "a pre-check move runs the change check on the same tick" in text
    for wait in (
        "at most once in any `--every` minutes",
        "at most once every `--every` minutes",
        "change seen at",
        "once `--every` is due",
        "a move is pending",
        "trusted person's comment while no session",
        "`--every` (5 to 1440, default 15)",
        "launchd <owner/repo> --every",
    ):
        assert wait not in text, wait
