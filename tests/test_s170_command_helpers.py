"""Spec 170 section 4 (S-170-7): the chart, the counts and the eval case left `domain` for their
commands' helper packages, and what only the text of `states` reads of the counts for its view"""

import ast
import datetime as dt
import importlib

import pytest

from shipmill.commands import states
from shipmill.commands._states import counts
from shipmill.domain.grammar import RepoName
from shipmill.views import states as states_view

from .test_v2_imports import SRC

MOVED = {
    "gate_chart": "commands/_history/chart.py",
    "state_counts": "commands/_states/counts.py",
    "eval_suite": "commands/_evals/suite.py",
    "eval_run": "commands/_evals/run.py",
}
TEXT_ONLY = ("summed", "label", "sampled", "rows", "utc", "names", "triage_rows", "earliest", "latest", "UNSTATED")
"""What only `views/states.py` reads of the counts: the five spec 170 section 4 names, and what they
alone call"""

END = dt.datetime(2026, 12, 12, 9, 15, tzinfo=dt.UTC)


def test_s170_7_the_four_modules_left_domain_for_their_helpers() -> None:
    """S-170-7: each module is gone from `domain`, with nothing left at its old path, and is in its
    command's helper package, whose `__init__.py` is a docstring alone"""
    for old, new in MOVED.items():
        assert not (SRC / "domain" / f"{old}.py").exists(), old
        assert (SRC / new).is_file(), new
        with pytest.raises(ModuleNotFoundError):
            importlib.import_module(f"shipmill.domain.{old}")
    for package in ("_history", "_states", "_evals"):
        body = ast.parse((SRC / "commands" / package / "__init__.py").read_text(encoding="utf-8")).body
        assert len(body) == 1 and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant), package


def test_s170_7_the_counts_keep_their_types_and_the_view_its_sums_and_labels() -> None:
    """S-170-7: the counts' types are in `commands/_states/counts.py`, re-exported by `states` for
    its view; the sums and labels only the text reads are in `views/states.py`"""
    for name in ("Host", "Window", "Tally", "RepoCount", "Source", "Summed"):
        assert isinstance(getattr(counts, name), type), name
    for name in TEXT_ONLY:
        assert hasattr(states_view, name) and not hasattr(counts, name), name
    assert (states.Source, states.Summed, states.Tally) == (counts.Source, counts.Summed, counts.Tally)


def test_s170_7_states_prints_what_it_printed() -> None:
    """S-170-7: two hosts' counts, one repo on both and its reads from a sample, print as before the
    move: the lines below are what `main` at 3787a8070 printed for the same answer"""
    window = counts.Window.parse("30d")
    demo, other = RepoName("romamo/demo"), RepoName("romamo/other")
    here = counts.Source(
        counts.Host("mac-a"),
        window,
        END - window.span,
        END,
        (
            counts.RepoCount(
                demo,
                END - dt.timedelta(days=3),
                END - dt.timedelta(hours=2),
                None,
                {"NEW": counts.Tally(2, 0, 3, 4, 5), "ODD_KIND": counts.Tally(1, 1, 0)},
            ),
            counts.RepoCount(other, END - dt.timedelta(days=1), END, None, {"TRIAGED": counts.Tally(1, 0, 1)}),
        ),
        (RepoName("romamo/gone"),),
    )
    there = counts.Source(
        counts.Host("mac-b"),
        window,
        END - window.span,
        END,
        (counts.RepoCount(demo, None, None, END - dt.timedelta(hours=1), {"NEW": counts.Tally(reads=1, peak=2)}),),
        (RepoName("romamo/far"),),
    )
    found = states_view.lines(states.States("states", (here, there)), ())
    assert found[:7] == [
        "states over 30d, 2026-11-12 09:15 UTC to 2026-12-12 09:15 UTC",
        "added from mac-b: states over 30d, 2026-11-12 09:15 UTC to 2026-12-12 09:15 UTC",
        "romamo/demo (on mac-a, mac-b): records 2026-12-09 09:15 UTC to 2026-12-12 07:15 UTC; reads from one sample"
        " on mac-b at 2026-12-12 08:15 UTC, as no tick line in the window kept states",
        "romamo/other (on mac-a): records 2026-12-11 09:15 UTC to 2026-12-12 09:15 UTC",
        "no records on this host: romamo/gone",
        "no records on mac-b: romamo/far",
        "",
    ]
    rows = {line.split()[0]: line for line in found[7:]}
    assert found[7] == "STATE               HANDS  NO SUBJECTS  SUBJECTS  READS  PEAK  REPOS"
    assert rows["NEW"] == (
        "NEW                     2            0         3      5     5  romamo/demo (on mac-a, mac-b)"
        " (one sample on mac-b at 2026-12-12 08:15 UTC)"
    )
    assert rows["TRIAGED"] == "TRIAGED                 1            0         1      0     0  romamo/other (on mac-a)"
    assert rows["SPEC_UNSPLIT"] == "SPEC_UNSPLIT            0            0         0      0     0  -"
    assert found[-1] == "ODD_KIND                1            1         0      0     0  romamo/demo (on mac-a, mac-b)"
