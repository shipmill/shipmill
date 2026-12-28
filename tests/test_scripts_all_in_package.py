"""Spec 148, S-148-9 for the whole tree: every file in
skills/*/scripts/ holds the guard and the shim alone, under 40 lines and Python 3.10 compatible; no
module under src/shipmill/ loads a skill script with spec_from_file_location; and fleet's, the merge
gate's and intake's child reads run the package's commands rather than a script's file"""

import ast
import importlib
import importlib.util
import inspect
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from shipmill.domain.grammar import RepoName
from shipmill.forge import fleet_reads
from shipmill.host.child import SCRIPT, STATE, child, child_failure
from shipmill.script_commands import COMMANDS, MOVED

from . import fleet_out, source_tree

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
SRC = ROOT / "src" / "shipmill"
SCRIPTS = sorted(SKILLS.glob("*/scripts/*.py"))
SCRIPT_NAMES = {path.name for path in SCRIPTS}
# the modules that still build a script's path as a read's command shape. Since spec 148's slice
# 8 (S-148-10) the gate's tiers and sweep read in process, on the words after the program of
# watch_words (reconcile/state_read.py), and the watch calls triage, chains, base_red, upstream and intake in
# process (#2879). Factory reads the host's sections in process since spec 169's slice 22; the item
# walk went with `status --item` (#3048), and status reads triage in process since slice 20
LEFT_FOR_S148_10 = {
    "commands/state_watch.py": {"chains.py", "trends.py", "upstream_state.py"},  # each named in a row's fix
}


def words(path: Path) -> tuple[str, str]:
    """The command a script's path stands for, from the command table"""
    relative = path.relative_to(SKILLS)
    return next((group, name) for group, named in COMMANDS.items() for name, p in named.items() if p == relative)


COMMANDED = {Path("github-ship-watch", "scripts", f"{name}.py") for name in ("fleet", "metrics", "trends", "retro")}
COMMANDED |= {Path("product-intake", "scripts", "plans.py"), Path("github-pr-triage", "scripts", "shipped.py")}
COMMANDED |= {Path("github-issue-triage", "scripts", f"{name}_state.py") for name in ("triage", "upstream")}
COMMANDED |= {Path("product-intake", "scripts", "intake_state.py")}
COMMANDED |= {Path("shipmill-setup", "scripts", "setup_state.py")}
COMMANDED |= {Path("github-pr-triage", "scripts", f"{name}.py") for name in ("landed", "base_red", "pr_gate")}
COMMANDED |= {Path("github-pr-triage", "scripts", f"{name}.py") for name in ("changelog_guard", "release_ready")}
COMMANDED |= {Path("github-ship-watch", "scripts", f"{name}.py") for name in ("watch_state", "precheck")}
COMMANDED |= {Path("github-issue-triage", "scripts", "chains.py")}
COMMANDED |= {Path("github-issue-triage", "scripts", f"{name}.py") for name in ("specs", "decisions", "suite_lock")}
COMMANDED |= {Path("github-pr-triage", "scripts", f"{name}.py") for name in ("test_proof", "failed_tests")}
"""The scripts of commands that moved to shipmill.commands (specs 169, 171, 173, 174 and 175), which run the command"""


@pytest.mark.parametrize(
    "path", [path for path in SCRIPTS if path.relative_to(SKILLS) not in COMMANDED], ids=lambda p: p.name
)
def test_s148_9_every_script_is_the_guard_and_the_shim(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert len(text.splitlines()) < 40
    tree = ast.parse(text, feature_version=(3, 10))  # Python 3.10's grammar
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef | ast.ClassDef | ast.Assign | ast.Lambda)]
    group, name = words(path)
    *_, check, shim = tree.body
    assert ast.unparse(check) == f"_shipmill_guard.check(__file__, {(group, name)!r}, __name__ == '__main__')"
    assert ast.unparse(shim) == f"_shipmill_guard.shim(globals(), {MOVED[group][name]!r})"
    assert Path(inspect.getfile(importlib.import_module(MOVED[group][name]))).is_relative_to(SRC)


def test_s148_9_no_package_module_loads_a_skill_script_from_its_file() -> None:
    """host/verify.py's loader is the one left: it loads the delivery hook, which is no skill script"""
    loading = sorted(
        path.relative_to(SRC).as_posix()
        for path in source_tree.files()
        if "spec_from_file_location" in source_tree.source(path)
    )
    assert loading == ["host/verify.py"]


def path_parts(tree: ast.Module) -> set[str]:
    """The file names a module builds a path from: an operand of `/`, an argument of joinpath, or
    the last part of a tuple naming a skill's scripts folder"""
    found: list[ast.expr] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            found += [node.left, node.right]
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "joinpath":
            found += node.args
        elif isinstance(node, ast.Tuple) and any(
            isinstance(e, ast.Constant) and e.value == "scripts" for e in node.elts
        ):
            found += node.elts[-1:]
    return {n.value for n in found if isinstance(n, ast.Constant) and n.value in SCRIPT_NAMES}


def test_s148_9_no_package_module_builds_a_scripts_path_but_the_reads_s148_10_moves() -> None:
    naming = {
        path.relative_to(SRC).as_posix(): named
        for path in source_tree.files()
        if path.name != "script_commands.py" and (named := path_parts(source_tree.tree(path)))
    }
    assert naming == LEFT_FOR_S148_10
    assert path_parts(ast.parse('x = skills_dir() / "github-pr-triage" / "scripts" / "shipped.py"')) == {"shipped.py"}


def test_s148_9_fleet_runs_each_child_as_its_package_command() -> None:
    entry, repo = fleet_out.Entry("o/r", "sev"), RepoName("o/r")
    given = {
        child(STATE, "watch"): fleet_reads.watch_command(entry, Path("/c")),
        child(SCRIPT, "metrics"): fleet_reads.metrics_command(repo, "2026-01-01", "sev"),
        child(STATE, "triage"): fleet_reads.triage_command(repo, None, [], None, None),
        child(STATE, "intake"): fleet_reads.intake_command(repo, None, plans=False, roles=[]),
        (*child(SCRIPT, "chains"), "impact"): fleet_reads.impact_command([repo], None),
    }
    assert all(tuple(cmd[: len(prefix)]) == prefix for prefix, cmd in given.items())


def test_s148_9_a_child_command_prints_and_exits_as_the_cli_in_any_folder(tmp_path: Path) -> None:
    """The child imports the package it was built from, not a folder named shipmill where it runs"""
    (tmp_path / "shipmill").mkdir()
    (tmp_path / "shipmill" / "__init__.py").write_text("raise SystemExit('shadowed')\n", encoding="utf-8")
    ran = subprocess.run([*child(STATE, "triage"), "--states"], capture_output=True, text=True, cwd=tmp_path)
    cli = subprocess.run(
        [sys.executable, "-m", "shipmill", "state", "triage", "--states"], capture_output=True, text=True
    )
    assert (ran.returncode, ran.stdout, ran.stderr) == (cli.returncode, cli.stdout, cli.stderr)
    assert ran.returncode == 0 and ran.stdout
    refused = subprocess.run([*child(SCRIPT, "specs"), "no-such-command"], capture_output=True, text=True)
    assert refused.returncode == 2 and "shipmill script specs takes a command: " in refused.stdout


def by_path(name: str, script: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, script)
    assert spec is not None and spec.loader is not None
    loaded = importlib.util.module_from_spec(spec)
    sys.modules[name] = loaded
    try:
        spec.loader.exec_module(loaded)
    finally:
        sys.modules.pop(name, None)
    return loaded


def test_s169_23_a_child_of_a_moved_command_runs_it_and_its_failure_is_read_from_its_json(tmp_path: Path) -> None:
    """`child` starts a command that moved to shipmill.commands as it does any other, in any folder,
    and `child_failure` gives the refusal such a command prints on stdout"""
    shown = subprocess.run([*child(SCRIPT, "metrics"), "--help"], capture_output=True, text=True, cwd=tmp_path)
    assert shown.returncode == 0, shown.stderr
    assert shown.stdout.startswith("usage: shipmill script metrics ")
    refused = subprocess.run([*child(SCRIPT, "trends"), "o/r"], capture_output=True, text=True, cwd=tmp_path)
    assert (refused.returncode, refused.stderr) == (2, "")
    why = child_failure(refused)
    assert why.startswith("no .github/shipmill.toml at origin/HEAD in ") and "; add a [trends] section" in why


@pytest.mark.parametrize(
    ("stdout", "stderr", "said"),
    [
        ("", "error: gh: 502\n", "error: gh: 502"),  # a command not moved yet
        ('{"rows": []}', "error: later\n", "error: later"),  # JSON that is no refusal
        ('{"refusals": [{"message": "a", "fix": null}, {"message": "b", "fix": "c"}]}', "", "a; b; c"),
    ],
)
def test_s169_23_a_childs_failure_is_its_refusals_or_its_stderr(stdout: str, stderr: str, said: str) -> None:
    assert child_failure(subprocess.CompletedProcess([], 2, stdout, stderr)) == said
