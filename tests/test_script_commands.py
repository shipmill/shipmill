"""Spec 148, slice 1: each skill script as a CLI command (S-148-1), the guard that runs a script
with the package beside it or hands it to the pinned release (S-148-2), and the skills, the gate's
prompt lines, and the docs naming the commands (S-148-3)"""

import ast
import importlib
import inspect
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from shipmill import cli as shipmill_cli
from shipmill import script_commands
from shipmill.domain.gate.prompt import StateScripts
from shipmill.errors import ReleaseError
from shipmill.script_commands import COMMANDS, SCRIPT, STATE, exit_code

from .in_process import main_in_process
from .prompt_text import bot_line, details_line, role_line

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
GUARD = SKILLS / "_shipmill_guard.py"
VERSION = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
TRIAGE_SCRIPT = Path("github-issue-triage", "scripts", "triage_state.py")  # runs the moved command (spec 169)
UPSTREAM_SCRIPT = TRIAGE_SCRIPT.with_name("upstream_state.py")
INTAKE_SCRIPT = Path("product-intake", "scripts", "intake_state.py")  # as does this one
EVERY = [(group, name, path) for group, named in COMMANDS.items() for name, path in named.items()]
IDS = [f"{group} {name}" for group, name, _ in EVERY]


def cli(*args: str, cwd: Path = ROOT) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-m", "shipmill", *args], cwd=cwd, capture_output=True, text=True)


def direct(script: Path, *args: str, cwd: Path = ROOT) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(script), *args], cwd=cwd, capture_output=True, text=True)


def command(*args: str) -> subprocess.CompletedProcess[str]:
    """#3136: what `python -m shipmill <args>` returned, from cli.main run in this process
    (main_in_process); for words that read no file from the working directory"""
    return main_in_process("shipmill", shipmill_cli.main, list(args))


def script_help(script: Path) -> subprocess.CompletedProcess[str]:
    """The script's --help as a process (its shim and guard), wrapped at the width argparse finds
    in this process, where command() formats its help"""
    env = {**os.environ, "COLUMNS": str(shutil.get_terminal_size().columns)}
    return subprocess.run([sys.executable, str(script), "--help"], cwd=ROOT, env=env, capture_output=True, text=True)


# -- S-148-1: each script a command ---------------------------------------------------------------


def test_s148_1_the_table_names_every_script_and_only_scripts_that_exist() -> None:
    on_disk = {p.relative_to(SKILLS) for p in SKILLS.glob("*/scripts/*.py")}
    named = [path for _, _, path in EVERY]
    assert len(named) == len(set(named)) == 7
    moved = {Path("github-ship-watch", "scripts", f"{name}.py") for name in ("metrics", "trends")}  # spec 169, slice 12
    moved |= {Path("github-ship-watch", "scripts", "retro.py")}  # slices 13 and 14
    moved |= {Path("product-intake", "scripts", "plans.py")}  # slice 16
    moved |= {TRIAGE_SCRIPT, INTAKE_SCRIPT}  # slices 8 and 15
    moved |= {UPSTREAM_SCRIPT, Path("github-pr-triage", "scripts", "shipped.py")}  # slice 9
    moved |= {Path("github-ship-watch", "scripts", "watch_state.py")}  # slice 19
    moved |= {Path("github-ship-watch", "scripts", "fleet.py")}  # slice 21
    moved |= {
        Path("github-pr-triage", "scripts", f"{name}.py") for name in ("landed", "base_red", "pr_gate")
    }  # spec 171
    moved |= {Path("github-issue-triage", "scripts", "chains.py")}  # spec 171, slice 15
    moved |= {Path("github-ship-watch", "scripts", "precheck.py")}  # spec 173, slice 12
    moved |= {Path("github-pr-triage", "scripts", f"{name}.py") for name in ("changelog_guard", "release_ready")}  # 174
    assert set(named) | moved == on_disk
    assert set(COMMANDS[STATE]) == {"setup"}
    for name, path in COMMANDS[STATE].items():
        assert path.name == f"{name}_state.py"
    for name, path in COMMANDS[SCRIPT].items():
        assert name == path.stem.replace("_", "-")


@pytest.mark.parametrize(("group", "name", "path"), EVERY, ids=[f"{group} {name}" for group, name, _ in EVERY])
def test_s148_1_a_commands_help_is_its_scripts(group: str, name: str, path: Path) -> None:
    # #3136: the command in this process; the script stays a process, one case per script
    ran, want = command(group, name, "--help"), script_help(SKILLS / path)
    assert (ran.returncode, ran.stdout) == (want.returncode, want.stdout), ran.stderr


@pytest.mark.parametrize(
    "words",
    [
        ("script", "specs", "check"),
        ("script", "decisions", "check"),
        ("script", "specs", "coverage", "--spec", "148"),
        ("script", "specs", "no-such-command"),  # an exit 2 from the script's own argparse
    ],
    ids=" ".join,
)
def test_s148_1_a_command_prints_and_exits_as_its_script_on_the_repos_files(words: tuple[str, ...]) -> None:
    group, name, *args = words
    ran, want = cli(group, name, *args), direct(SKILLS / COMMANDS[group][name], *args)
    assert (ran.returncode, ran.stdout, ran.stderr) == (want.returncode, want.stdout, want.stderr)


def test_s148_9_every_command_calls_its_package_module() -> None:
    """Every script moved (S-148-9): each command names a package module whose main lives under
    src/shipmill, so no command loads or runs a file"""
    for group, named in COMMANDS.items():
        assert set(script_commands.MOVED[group]) == set(named), group
        for module in script_commands.MOVED[group].values():
            main = importlib.import_module(module).main
            assert Path(inspect.getfile(main)).is_relative_to(ROOT / "src" / "shipmill"), module


@pytest.mark.parametrize(
    ("code", "want", "said"),
    [(None, 0, ""), (3, 3, ""), (True, True, ""), ("gone wrong", 1, "gone wrong\n"), (["a"], 1, "['a']\n")],
)
def test_s148_1_the_exit_code_is_the_interpreters(
    capsys: pytest.CaptureFixture[str], code: object, want: int, said: str
) -> None:
    assert exit_code(code) == want
    assert capsys.readouterr().err == said


def test_s148_1_a_group_without_a_known_name_lists_its_commands() -> None:
    for group in COMMANDS:
        listed = command(group, "--help")
        assert listed.returncode == 0 and ",".join(COMMANDS[group]) in listed.stdout
        bare = command(group)
        assert bare.returncode == 2 and ",".join(COMMANDS[group]) in bare.stderr
        unknown = command(group, "nope")
        assert unknown.returncode == 2 and "no command 'nope'" in unknown.stderr
    # cli.run() prints a ReleaseError as `shipmill: <message>` and exits 2 (test_downstream_policy's
    # process case covers that wrapper); in process the refusal is the error main raises
    with pytest.raises(ReleaseError, match="state comes first"):
        shipmill_cli.main(["--repo", ".", "state", "setup"])


def test_s148_1_shipmill_help_shows_both_groups() -> None:
    shown = command("--help").stdout
    assert re.search(r"^  state  ", shown, re.MULTILINE) and re.search(r"^  script  ", shown, re.MULTILINE)
    assert re.search(r"^    state  +run a skill's state reader", shown, re.MULTILINE)
    assert re.search(r"^    script  +run another skill script", shown, re.MULTILINE)


# -- S-148-2: every script runs with the package -------------------------------------------------


def guard_call(script: Path) -> tuple[str, ...]:
    """The command words the script hands its guard, from `_shipmill_guard.check(__file__, (...), ...)`"""
    tree = ast.parse(script.read_text(encoding="utf-8"))
    calls = [
        node.value
        for node in tree.body
        if isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Call)
        and ast.unparse(node.value.func) == "_shipmill_guard.check"
    ]
    assert len(calls) == 1, script
    file, words, main = calls[0].args
    assert ast.unparse(file) == "__file__" and ast.unparse(main) == "__name__ == '__main__'", script
    return tuple(ast.literal_eval(words))


@pytest.mark.parametrize(("group", "name", "path"), EVERY, ids=IDS)
def test_s148_2_each_script_calls_the_guard_with_its_command_first(group: str, name: str, path: Path) -> None:
    script = SKILLS / path
    assert guard_call(script) == (group, name)
    tree = ast.parse(script.read_text(encoding="utf-8"))
    first = [n for n in tree.body if not isinstance(n, ast.Expr) or not isinstance(n.value, ast.Constant)]
    future, *guard = first[:6]
    assert isinstance(future, ast.ImportFrom) and future.module == "__future__"
    assert "_shipmill_guard" in ast.unparse(guard[-2]) and "check" in ast.unparse(guard[-1])
    ast.parse(script.read_text(encoding="utf-8"), feature_version=(3, 10))


def test_s148_2_the_guard_is_python_310_and_standard_library_only() -> None:
    tree = ast.parse(GUARD.read_text(encoding="utf-8"), filename=str(GUARD), feature_version=(3, 10))
    imported = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import | ast.ImportFrom)
        for alias in (node.names if isinstance(node, ast.Import) else [ast.alias(node.module or "")])
    }
    assert imported - {"shipmill"} <= sys.stdlib_module_names
    assert "shipmill" in imported  # the package it checks, imported only on 3.14


@pytest.fixture
def plugin(tmp_path: Path) -> Path:
    """A plugin folder with its skills and plugin.json and no package beside them"""
    root = tmp_path / "plugin"
    shutil.copytree(SKILLS, root / "skills", ignore=shutil.ignore_patterns("__pycache__"))
    (root / ".claude-plugin").mkdir()
    shutil.copy(ROOT / ".claude-plugin" / "plugin.json", root / ".claude-plugin" / "plugin.json")
    return root


def fake_uvx(tmp_path: Path) -> Path:
    """A folder holding a uvx that prints each argument on its own line and exits 7"""
    folder = tmp_path / "bin"
    folder.mkdir()
    uvx = folder / "uvx"
    uvx.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\nexit 7\n', encoding="utf-8")
    uvx.chmod(0o755)
    return folder


def on_path(*folders: Path) -> dict[str, str]:
    return {**os.environ, "PATH": os.pathsep.join([*map(str, folders), "/usr/bin", "/bin"])}


@pytest.mark.parametrize(("group", "name", "path"), EVERY, ids=IDS)
def test_s148_2_with_no_package_beside_it_a_script_runs_the_pinned_command(
    plugin: Path, tmp_path: Path, group: str, name: str, path: Path
) -> None:
    passed = ["owner/repo", "--json", "a b", "--help"]
    ran = subprocess.run(
        [sys.executable, str(plugin / "skills" / path), *passed],
        env=on_path(fake_uvx(tmp_path)),
        capture_output=True,
        text=True,
    )
    assert ran.returncode == 7, ran.stderr  # the command's exit code
    assert ran.stdout.splitlines() == [f"shipmill=={VERSION}", group, name, *passed]


def test_s148_2_on_python_310_a_script_beside_the_package_runs_the_pinned_command(tmp_path: Path) -> None:
    uv = shutil.which("uv")
    assert uv is not None, "uv runs Python 3.10"
    script = SKILLS / TRIAGE_SCRIPT
    command = [uv, "run", "--no-project", "--python", "3.10", "python", str(script), "--states"]
    ran = subprocess.run(command, env=on_path(fake_uvx(tmp_path)), capture_output=True, text=True)
    assert ran.returncode == 7, ran.stderr
    assert ran.stdout.splitlines() == [f"shipmill=={VERSION}", "state", "triage", "--states"]


def test_s148_2_without_uvx_a_script_exits_2_naming_the_command_and_uv(plugin: Path, tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    script = plugin / "skills" / "github-pr-triage/scripts/pr_gate.py"
    ran = subprocess.run(
        [sys.executable, str(script), "7", "--wait"],
        env={**os.environ, "PATH": str(empty)},
        capture_output=True,
        text=True,
    )
    assert (ran.returncode, ran.stdout) == (2, "")
    assert f"`uvx shipmill=={VERSION} script pr-gate 7 --wait`" in ran.stderr
    assert "uv installs from https://docs.astral.sh/uv/" in ran.stderr


def test_s148_2_loaded_as_a_module_with_no_package_it_raises_import_error(plugin: Path) -> None:
    script = plugin / "skills" / COMMANDS[STATE]["setup"]
    code = (
        "import importlib.util, sys\n"
        "spec = importlib.util.spec_from_file_location('setup_state', sys.argv[1])\n"
        "module = importlib.util.module_from_spec(spec)\n"
        "try:\n    spec.loader.exec_module(module)\nexcept ImportError as exc:\n    print(exc)\n"
    )
    ran = subprocess.run([sys.executable, "-c", code, str(script)], capture_output=True, text=True)
    assert ran.returncode == 0, ran.stderr
    assert f"run `uvx shipmill=={VERSION} state setup`" in ran.stdout


@pytest.mark.parametrize(
    ("text", "said"), [(None, "FileNotFoundError"), ("{", "JSONDecodeError"), ('{"version": "1.2"}', "version '1.2'")]
)
def test_s148_2_a_missing_or_broken_plugin_json_exits_2_naming_it(
    plugin: Path, tmp_path: Path, text: str | None, said: str
) -> None:
    path = plugin / ".claude-plugin" / "plugin.json"
    if text is None:
        path.unlink()
    else:
        path.write_text(text, encoding="utf-8")
    script = plugin / "skills" / TRIAGE_SCRIPT
    ran = subprocess.run([sys.executable, str(script)], env=on_path(fake_uvx(tmp_path)), capture_output=True, text=True)
    assert (ran.returncode, ran.stdout) == (2, "")  # uvx never ran
    assert f"{path.resolve()}: {said}" in ran.stderr and "Traceback" not in ran.stderr


def test_s148_2_the_package_is_found_after_the_standard_library_never_ahead_of_it() -> None:
    """With no shipmill installed, the guard adds the package's parent at the end of sys.path"""
    uv = shutil.which("uv")
    assert uv is not None
    source = ROOT / "src"
    code = (
        "import sys\nfrom pathlib import Path\n"
        "sys.path.insert(0, sys.argv[1])\nimport _shipmill_guard as guard\nbefore = list(sys.path)\n"
        "print(guard.imports(Path(sys.argv[2]) / 'shipmill'), sys.path == [*before, sys.argv[2]])\n"
    )
    bare = [uv, "run", "--no-project", "--isolated", "--python", ">=3.14", "python", "-c", code]
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    ran = subprocess.run([*bare, str(SKILLS), str(source)], env=env, capture_output=True, text=True, cwd="/")
    assert (ran.returncode, ran.stdout.strip()) == (0, "True True"), ran.stderr


def test_s148_2_beside_the_checkouts_package_a_script_runs_as_it_did(tmp_path: Path) -> None:
    """A script the gate and the tests run with sys.executable keeps running itself, with no uvx"""
    script = SKILLS / TRIAGE_SCRIPT
    ran = subprocess.run(
        [sys.executable, str(script), "--states", "--json"], env=on_path(fake_uvx(tmp_path)), capture_output=True
    )
    assert ran.returncode == 0 and b"shipmill==" not in ran.stdout and ran.stdout.startswith(b"{")


# -- S-148-3: the skills, the prompt lines, and the docs name the commands -----------------------

RUNS_A_SCRIPT = re.compile(r"(?:python3?|uv run(?: --no-project)? python)\s+\S*scripts/[\w<>]+\.py")


def named_docs() -> list[Path]:
    skills = [*SKILLS.glob("*/SKILL.md"), *(p for p in SKILLS.glob("*/references/**/*.md"))]
    return [*sorted(skills), ROOT / "docs" / "flow.md", ROOT / "docs" / "state-model.md"]


def test_s148_3_no_skill_or_doc_runs_a_script_with_python() -> None:
    found = {
        str(path.relative_to(ROOT)): hits
        for path in named_docs()
        if (hits := RUNS_A_SCRIPT.findall(path.read_text(encoding="utf-8")))
    }
    assert found == {}
    assert RUNS_A_SCRIPT.search("uv run --no-project python <skill>/scripts/triage_state.py <owner/repo>")
    assert RUNS_A_SCRIPT.search("python3 $S/github-pr-triage/scripts/shipped.py")
    assert RUNS_A_SCRIPT.search("Run them with `uv run python <skill>/scripts/<name>.py`")
    flow = (ROOT / "docs" / "flow.md").read_text(encoding="utf-8")
    assert "`uvx shipmill==<plugin version> state triage <owner/repo>`" in flow
    triage = (SKILLS / "github-issue-triage" / "SKILL.md").read_text(encoding="utf-8")
    assert "`uvx shipmill==<version> state triage`" in triage


def test_s148_3_the_gates_prompt_lines_name_the_pinned_commands() -> None:
    scripts = StateScripts("1.2.3")
    lines = [
        details_line("o/r", Path("/w/snapshot.json"), [], scripts),
        bot_line("app[bot]", scripts),
        role_line([], scripts),
    ]
    for line in lines:
        assert "python" not in line and "_state.py" not in line, line
    assert lines[0].startswith("Run uvx shipmill==1.2.3 state watch o/r --snapshot /w/snapshot.json for")
    assert "to uvx shipmill==1.2.3 state triage and uvx shipmill==1.2.3 state watch" in lines[1]


def test_s148_3_shipmills_own_checks_run_the_checkouts_specs_command() -> None:
    for path in (ROOT / "CLAUDE.md", ROOT / ".github" / "workflows" / "ci.yml"):
        text = path.read_text(encoding="utf-8")
        assert "uv run shipmill script specs check" in text and "uv run shipmill script specs coverage" in text, path
        assert "specs.py" not in text, path
