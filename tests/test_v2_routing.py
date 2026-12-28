"""Spec 166 section 2 (S-166-2) and spec 169 section 2 (S-169-1, S-169-2, S-169-7, D-224): the
entry point runs a moved command from `commands/` and hands any other to the old parser"""

import argparse
import importlib.metadata
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Sequence
from pathlib import Path

import pytest

from shipmill import cli, commands, ops, script_commands
from shipmill.commands import Words, entry

from .in_process import cli_run
from .moved_commands import Run, moved

ROOT = Path(__file__).resolve().parent.parent
FOLDER = ROOT / "src" / "shipmill" / "commands"

# the console script's own call, then the modules it loaded, on stderr's last line
CONSOLE = """
import sys
from shipmill.commands.entry import run
sys.argv = ["shipmill", *sys.argv[1:]]
try:
    run()
finally:
    print("\\nLOADED", *sorted(m for m in sys.modules if m.startswith("shipmill.")), file=sys.stderr)
"""


def console(*argv: str, home: Path, path: str = "/usr/bin:/bin") -> tuple[subprocess.CompletedProcess[str], set[str]]:
    """The console script's `run` on argv in a process of its own, and the shipmill modules it loaded;
    `path` is its PATH"""
    ran = subprocess.run(
        [sys.executable, "-c", CONSOLE, *argv],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env={"HOME": str(home), "PATH": path, "COLUMNS": "100"},
        check=False,
    )
    said, _, loaded = ran.stderr.rpartition("\nLOADED")
    return subprocess.CompletedProcess(ran.args, ran.returncode, ran.stdout, said), set(loaded.split())


def result_of(words: Words, seen: list[tuple[str, Sequence[str]]]) -> Run:
    def run(rest: Sequence[str]) -> ops.Result:
        seen.append((" ".join(words), list(rest)))
        return ops.Result(" ".join(words))

    return run


# -- S-169-1: a moved command never loads the old CLI; any other runs as before


def test_s169_1_the_console_script_is_the_entry() -> None:
    """S-169-1, D-224 (5): `pyproject.toml` names `shipmill.commands.entry:run`"""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["scripts"] == {"shipmill": "shipmill.commands.entry:run"}


@pytest.mark.parametrize("words", [words for words in commands.MOVED if words != ("gh",)], ids=" ".join)
def test_s169_1_a_moved_command_loads_no_cli(words: Words, tmp_path: Path) -> None:
    """S-169-1, S-169-3: each moved command, with its view, leaves `shipmill.cli` out of
    `sys.modules`"""
    name = commands.MOVED[words]
    ran, loaded = console(*words, "--help", home=tmp_path)
    assert ran.returncode == 0 and ran.stdout.startswith(f"usage: shipmill {' '.join(words)}"), ran.stderr
    assert f"shipmill.commands.{name}" in loaded
    assert "shipmill.cli" not in loaded


# proves: S-171-41
def test_s171_41_gh_loads_neither_cli_nor_gate_and_its_help_is_ghs(tmp_path: Path) -> None:
    """S-169-1: every word after `gh` is gh's, `--help` too, so without a gh on PATH it is refused as any other
    call is: on stderr, stdout being gh's own"""
    git = shutil.which("git")
    assert git is not None
    no_gh = tmp_path / "bin"  # git alone: /usr/bin may hold a gh, as a CI runner's does
    no_gh.mkdir()
    (no_gh / "git").symlink_to(git)
    ran, loaded = console("gh", "--help", home=tmp_path, path=str(no_gh))
    assert (ran.returncode, ran.stdout) == (2, "")
    assert ran.stderr.startswith("shipmill: gh not found on PATH")
    assert {"shipmill.commands.gh"} == loaded & {"shipmill.commands.gh", "shipmill.cli", "shipmill.commands.gate"}


def test_s169_1_s169_3_a_run_loads_its_own_view_alone(tmp_path: Path) -> None:
    """S-169-1, S-169-3: `budget spend` printed through the console script loads no `cli`, no
    `gate` and no other command's view"""
    for how in ("--json", "--text"):
        ran, loaded = console("budget", "spend", how, home=tmp_path)
        assert ran.returncode == 0, ran.stderr
        assert not loaded & {"shipmill.cli", "shipmill.commands.gate"}
        views = {name for name in loaded if name.startswith("shipmill.views.")}
        assert views == {"shipmill.views.base", "shipmill.views.budget_spend"}


@pytest.mark.parametrize(
    "argv",
    [
        ("deprecations", "--no-such"),
        ("--repo", ".", "deprecations", "--no-such"),
        ("script", "gh-call", "--help"),
        ("deprecations", "--help"),
        ("--repo", ".", "script", "gh-call"),
        ("--repo", "no-such-folder", "deprecations", "--no-such"),
    ],
    ids=" ".join,
)
def test_s169_1_a_command_not_moved_prints_and_exits_as_the_old_cli(argv: tuple[str, ...], tmp_path: Path) -> None:
    """S-169-1: a command that hasn't moved gives the output and the exit code `cli.main` gives alone,
    `cli.run`'s error line included"""
    ran, loaded = console(*argv, home=tmp_path)
    want = subprocess.run(
        [sys.executable, "-c", OLD, *argv],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin", "COLUMNS": "100"},
        check=False,
    )
    assert (ran.returncode, ran.stdout, ran.stderr) == (want.returncode, want.stdout, want.stderr)
    assert "shipmill.cli" in loaded


# `cli.main` alone, its ReleaseError read as `cli.run` read it before the entry point changed
OLD = """
import sys
from shipmill import cli
from shipmill.errors import ReleaseError
sys.argv = ["shipmill", *sys.argv[1:]]
try:
    code = cli.main(sys.argv[1:])
except ReleaseError as exc:
    print(f"shipmill: {exc}", file=sys.stderr)
    code = 2
sys.exit(code)
"""


<<<<<<< HEAD
@pytest.mark.parametrize("argv", [[], ["deprecations"], ["deprecations", "--json"], ["--repo", "x", "deprecations"]])
=======
@pytest.mark.parametrize("argv", [["milestones"], ["launchd", "--json"], ["--repo", "x", "milestones"]])
>>>>>>> f626699e9 (Answer the CLI without a command in the entry (S-175-29, #3712))
def test_s166_2_any_command_not_moved_runs_the_old_parser(argv: list[str]) -> None:
    """S-166-2: the old parser gets the very arguments, and its exit code is the code"""
    seen: list[list[str]] = []

    def old(given: list[str]) -> int:
        seen.append(given)
        return 7

    assert entry.answered(argv, old, {("milestones",): "", ("launchd",): ""}) == 7
    assert seen == [argv]


def test_s166_2_a_moved_command_runs_from_commands_and_not_the_old_parser() -> None:
    """S-166-2: a moved command runs with the arguments after its words, the longest words
    winning, and the old parser never runs; a command left to it still reaches it"""
    ran: list[tuple[str, Sequence[str]]] = []

    def old(given: list[str]) -> int:
        ran.append(("old", given))
        return 5

    here: dict[Words, Run] = {words: result_of(words, ran) for words in (("items",), ("items", "show"))}
    assert moved(here, ["items", "show", "12", "--json"]).code == 0
    assert moved(here, ["items", "list"]).code == 0
    assert moved(here, ["itemsx"], old=old, left={("itemsx",): ""}).code == 5
    assert moved(here, ["status", "items"], old=old, left={("status",): ""}).code == 5
    assert ran == [
        ("items show", ["12", "--json"]),
        ("items", ["list"]),
        ("old", ["itemsx"]),
        ("old", ["status", "items"]),
    ]


def test_s169_1_python_m_shipmill_runs_a_moved_command_too(tmp_path: Path) -> None:
    """S-169-1: `python -m shipmill`, as the gate's helper scripts run it, reaches a moved command
    through the console script's own run"""
    ran = subprocess.run(
        [sys.executable, "-m", "shipmill", "budget", "spend", "--since", "nope"],
        capture_output=True,
        text=True,
        env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"},
        check=False,
    )
    assert ran.returncode == 2 and '"command": "budget spend"' in ran.stdout, ran.stderr


# -- S-169-2: MOVED is the files, and no word of it is left in the old CLI


def test_s169_2_moved_names_exactly_the_command_modules() -> None:
    """S-169-2: `MOVED` is `commands/`'s files by their names' words, the entry point,
    the write frame and the item read commands share left out, and can't be changed in place"""
    files = {path.stem for path in FOLDER.glob("*.py")} - {"__init__", "entry", "frame", "item_read"}
    assert set(commands.MOVED.values()) == files
    assert all("_".join(words).replace("-", "__") == name for words, name in commands.MOVED.items())
    assert ("budget", "spend") in commands.MOVED
    with pytest.raises(TypeError):
        commands.MOVED[("status",)] = "status"  # type: ignore[index]
    for name in files:
        module = entry.load_module(name)
        assert module.HELP and callable(module.run), name


# proves: S-171-7
def test_s171_7_two_underscores_in_a_files_name_are_a_hyphen(tmp_path: Path) -> None:
    for name in ("script_pr__gate", "script_pr"):
        (tmp_path / f"{name}.py").touch()
    names = commands.modules(tmp_path)
    assert dict(names) == {("script", "pr"): "script_pr", ("script", "pr-gate"): "script_pr__gate"}
    found = commands.find(["--repo", "x", "script", "pr-gate", "12"], names)
    assert found is not None
    assert (found.module, found.rest) == ("script_pr__gate", ("--repo", "x", "12"))
    assert commands.find(["script", "pr__gate"], names) is None

    here = {words: lambda rest: ops.Result("script pr-gate") for words in names}
    ran = moved(here, ["script", "--help"])
    assert "  script pr-gate  help of script pr-gate\n" in ran.out


def test_s169_2_a_new_file_is_a_moved_command(tmp_path: Path) -> None:
    """S-169-2: a command is found by its file, so adding one edits no table"""
    for name in ("__init__", "entry", "state_triage", "status"):
        (tmp_path / f"{name}.py").touch()
    assert dict(commands.modules(tmp_path)) == {("state", "triage"): "state_triage", ("status",): "status"}


@pytest.mark.parametrize("words", commands.MOVED, ids=" ".join)
def test_s169_2_the_old_cli_accepts_no_moved_words(words: Words) -> None:
    """S-169-2: neither the old parser nor `script_commands` has a moved command's words"""
    assert not cli.knows(words)
    assert " ".join(words[1:]) not in script_commands.COMMANDS.get(words[0], {})
    assert cli_run(*words).returncode == 2


def test_s169_2_knows_reads_the_old_parser() -> None:
    for words in ((), ("deprecations",), ("script",), ("script", "gh-call")):
        assert cli.knows(words), words
    for words in (("nope",), ("product", "nope"), ("status", "nope")):
        assert not cli.knows(words), words


# -- S-169-7: `--repo` before a moved command, and help


@pytest.mark.parametrize(
    ("argv", "rest"),
    [
        (["--repo", "a", "items", "show", "1"], ["--repo", "a", "1"]),
        (["--repo=a", "items", "show"], ["--repo", "a"]),
        (["--rep", "a", "--repo", "b", "items", "show", "--repo", "c"], ["--repo", "b", "--repo", "c"]),
    ],
)
def test_s169_7_repo_before_a_moved_command_reaches_it(argv: list[str], rest: list[str]) -> None:
    """S-169-7: a `--repo PATH` before a moved command is its own, one after its words winning, in
    each spelling the old parser reads"""
    seen: list[tuple[str, Sequence[str]]] = []
    assert moved({("items", "show"): result_of(("items", "show"), seen)}, argv).code == 0
    assert seen == [("items show", rest)]
    parsed = commands.arguments("items show", "x").parse_args([word for word in rest if word != "1"])
    assert str(parsed.repo) == rest[-1 if rest[-1] != "1" else 1]


def test_s169_7_help_lists_moved_and_unmoved_commands(tmp_path: Path) -> None:
    """S-169-7, S-175-29: `shipmill --help` lists every command, moved or not, in one list"""
    for flags in (["--help"], ["--repo", ".", "-h"]):
<<<<<<< HEAD
        ran, _ = console(*flags, home=tmp_path)
        assert ran.returncode == 0
        old, _, more = ran.stdout.partition("\nmore commands, each with its own --help:\n")
        assert "\n    deprecations " in old and "\n    doctor " not in old
        assert [line.split("  ")[1] for line in more.splitlines()] == [" ".join(words) for words in commands.MOVED]
=======
        ran, loaded = console(*flags, home=tmp_path)
        assert (ran.returncode, ran.stderr.strip()) == (0, "")
        assert ran.stdout.startswith("usage: shipmill [--repo PATH] <command> [options]\n")
        listed = ran.stdout.partition("\ncommands, each with its own --help:\n")[2].partition("\n\n")[0]
        every = sorted({*commands.MOVED, *entry.LEFT})
        assert [line.split("  ")[1] for line in listed.splitlines()] == [" ".join(words) for words in every]
        assert "shipmill.cli" not in loaded
>>>>>>> f626699e9 (Answer the CLI without a command in the entry (S-175-29, #3712))


def test_s169_7_a_half_moved_groups_help_lists_both() -> None:
    """S-169-7: a group with commands on both sides lists its own alone, and runs nothing for it; a command
    on both sides shows its module's help"""
    here: dict[Words, Run] = {words: result_of(words, []) for words in (("state", "triage"), ("status",))}
    left = {("state", "setup"): "old setup", ("state", "triage"): "old triage", ("init",): "old init"}
    ran = moved(here, ["state", "--help"], left=left)
    assert (ran.code, ran.out) == (
        0,
        "usage: shipmill state <command> [options]\n\n"
        "  state setup   old setup\n  state triage  help of state triage\n",
    )


def test_s169_7_a_wholly_moved_group_is_answered_without_the_old_parser(tmp_path: Path) -> None:
    """S-169-7: a group the old parser doesn't know lists its commands under `--help`, and is a
    refusal naming them with no command or an unknown one"""
    ran, _ = console("budget", "--help", home=tmp_path)
    assert ran.returncode == 0 and ran.stdout.startswith("usage: shipmill budget <command>")
    assert "\n  budget spend  " in ran.stdout
    for argv in (["budget"], ["budget", "spent"]):
        ran, _ = console(*argv, home=tmp_path)
        assert ran.returncode == 2 and "shipmill budget takes a command: budget spend" in ran.stdout, ran.stderr


# -- S-175-29: what names no command is answered by the entry, without the old CLI


def modules_run(*argv: str, home: Path) -> tuple[subprocess.CompletedProcess[str], bool]:
    """`python -m shipmill` on argv in a process of its own, and whether it loaded `shipmill.cli`"""
    ran = subprocess.run(
        [sys.executable, "-X", "importtime", "-m", "shipmill", *argv],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env={"HOME": str(home), "PATH": "/usr/bin:/bin", "COLUMNS": "100"},
        check=False,
    )
    loaded = {line.rpartition("|")[2].strip() for line in ran.stderr.splitlines() if line.startswith("import time:")}
    assert "shipmill.commands.entry" in loaded
    return ran, "shipmill.cli" in loaded


@pytest.mark.parametrize(
    ("argv", "code", "said"),
    [
        (("--help",), 0, "usage: shipmill [--repo PATH] <command> [options]"),
        (("--version",), 0, f"shipmill {importlib.metadata.version('shipmill')}\n"),
        (("--repo", ".", "--version"), 0, f"shipmill {importlib.metadata.version('shipmill')}\n"),
        ((), 2, '"message": "shipmill takes a command"'),
        (("--repo", "."), 2, '"message": "shipmill takes a command"'),
        (("--repo",), 2, '"message": "--repo takes a path, and a command follows it"'),
        (("no-such-command", "--help"), 2, '"message": "shipmill has no command \'no-such-command\'"'),
        (("--repo", ".", "no-such-command"), 2, '"message": "shipmill has no command \'no-such-command\'"'),
        (("--no-such-flag",), 2, '"message": "shipmill has no option \'--no-such-flag\' before a command"'),
        (("script", "no-such"), 2, '"message": "shipmill script takes a command: '),
        (("queue", "acme/app"), 2, '"message": "queue is dropped (spec 161): run `'),
    ],
    ids=lambda value: " ".join(value) or "nothing" if isinstance(value, tuple) else "",
)
def test_s175_29_the_entry_answers_what_names_no_command(
    argv: tuple[str, ...], code: int, said: str, tmp_path: Path
) -> None:
    """S-175-29: by the console script and by `python -m shipmill` alike, `shipmill.cli` never loaded"""
    ran, loaded = console(*argv, home=tmp_path)
    assert ran.returncode == code and said in ran.stdout, ran.stderr
    assert ran.stderr.strip() == ""
    assert "shipmill.cli" not in loaded
    as_module, loads_cli = modules_run(*argv, home=tmp_path)
    assert (as_module.returncode, as_module.stdout) == (ran.returncode, ran.stdout)
    assert not loads_cli


def test_s175_29_left_is_what_the_old_cli_runs() -> None:
    """S-175-29: every command of the old parser is one of `LEFT`, so none reads as unknown, and none of
    `LEFT` has moved"""
    (parsers,) = [a for a in cli._parser()._actions if isinstance(a, argparse._SubParsersAction)]
    scripts = {(group, name) for group, names in script_commands.COMMANDS.items() for name in names}
    alone = {(name,) for name in parsers.choices if name not in script_commands.COMMANDS}
    assert set(entry.LEFT) == alone | scripts
    assert not set(entry.LEFT) & set(commands.MOVED)
