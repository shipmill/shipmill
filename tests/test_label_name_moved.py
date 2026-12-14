"""Spec 151's last slice: the S-151-9 scan over the modules spec 148 moved into the package, and
the skill scripts, which hold no rule of their own (D-185)"""

import ast
from pathlib import Path

from .test_label_name import ROOT, SRC, lowered_labels

MOVED = ("state", "scripts")
# The runs-on reads moved from setup_state.py: a runner's labels, no item's (spec 151, Out of scope)
RUNNER_READS = {("state/setup.py", "shipmill_runners")}
# The scripts spec 151 names as comparing a label's name before spec 148 moved their logic out
NAMED_SCRIPTS = (
    "github-issue-triage/scripts/triage_state.py",
    "github-issue-triage/scripts/chains.py",
    "github-issue-triage/scripts/upstream_state.py",
    "github-pr-triage/scripts/pr_gate.py",
    "github-ship-watch/scripts/watch_state.py",
    "github-ship-watch/scripts/fleet.py",
    "github-ship-watch/scripts/metrics.py",
    "github-ship-watch/scripts/retro.py",
    "product-intake/scripts/intake_state.py",
    "shipmill-setup/scripts/setup_state.py",
)


def exempt_lines(path: Path, source: str) -> set[int]:
    """The lines of the runs-on reads in the module at path: each exempt function, by name"""
    where = path.relative_to(SRC).as_posix()
    return {
        line
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.FunctionDef) and (where, node.name) in RUNNER_READS
        for line in range(node.lineno, (node.end_lineno or node.lineno) + 1)
    }


def moved_lowered() -> dict[str, list[int]]:
    found: dict[str, list[int]] = {}
    for sub in MOVED:
        for path in sorted((SRC / sub).glob("*.py")):
            source = path.read_text(encoding="utf-8")
            exempt = exempt_lines(path, source)
            if lines := [n for n in lowered_labels(source) if n not in exempt]:
                found[path.relative_to(SRC).as_posix()] = lines
    return found


def test_s151_10_no_moved_state_or_script_module_lowers_a_label_s_name() -> None:
    assert moved_lowered() == {}


def test_s151_10_the_only_exemption_is_the_runs_on_read_and_the_scan_reads_it() -> None:
    for where, function in RUNNER_READS:
        path = SRC / where
        source = path.read_text(encoding="utf-8")
        exempt = exempt_lines(path, source)
        assert exempt, f"{where} has no {function}: drop the exemption"
        lowered = lowered_labels(source)
        assert any(n in exempt for n in lowered)  # the scan finds the runner's labels lowered there


def test_s151_10_no_skill_script_compares_a_label_s_name() -> None:
    scripts = sorted((ROOT / "skills").glob("*/scripts/*.py"))
    assert {p.relative_to(ROOT / "skills").as_posix() for p in scripts} >= set(NAMED_SCRIPTS)
    # A shim names no label at all, so it compares none, in any case
    assert [
        p.relative_to(ROOT).as_posix() for p in scripts if "label" in p.read_text(encoding="utf-8").casefold()
    ] == []
    assert [p.relative_to(ROOT).as_posix() for p in scripts if lowered_labels(p.read_text(encoding="utf-8"))] == []
