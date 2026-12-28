"""Spec 175, slice 4: `merge-checks` from `commands/`, and one reader of a branch's rules (S-175-13)"""

import importlib.util

from shipmill import commands, doctor
from shipmill.commands import decide_classify, merge__checks

from . import source_tree
from .test_v2_imports import SRC, imports, module_name

READER = "shipmill.forge.branch_rules"
READS = 'f"repos/{repo}/rules/branches/'


def test_s175_13_merge_checks_runs_from_commands_and_the_old_modules_are_gone() -> None:
    assert commands.MOVED[("merge-checks",)] == "merge__checks"
    for old in ("merge_checks", "landing", "deploy_runner", "upgrades"):
        assert importlib.util.find_spec(f"shipmill.{old}") is None


def test_s175_13_one_module_of_v2_reads_a_branchs_rules_for_all_three() -> None:
    reading = {module_name(SRC, p) for p in source_tree.files() if READS in source_tree.source(p)}
    assert reading == {READER}
    users = {module_name(SRC, p) for p in source_tree.files() for imp in imports(SRC, p) if imp.target == READER}
    # `doctor` is given the reader by the CLI that starts it
    assert users == {merge__checks.__name__, decide_classify.__name__, "shipmill.cli"}
    reports = {module.__name__ for module in (doctor, merge__checks, decide_classify)}
    assert reports == {
        module_name(SRC, p) for p in source_tree.files() if "workflow_files.package_scripts" in source_tree.source(p)
    }
