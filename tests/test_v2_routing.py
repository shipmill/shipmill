"""Spec 166 section 2 (S-166-2) and spec 169 section 2 (S-169-1, S-169-2, S-169-7, D-224): the
entry point runs a command from `commands/` and refuses any other (S-176-5)"""

import importlib.metadata
import json
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Sequence
from pathlib import Path

import pytest

from shipmill import commands, ops
from shipmill.commands import Words, entry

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


# -- S-169-1: a command loads its own module alone


def test_s169_1_the_console_script_is_the_entry() -> None:
    """S-169-1, D-224 (5): `pyproject.toml` names `shipmill.commands.entry:run`"""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["scripts"] == {"shipmill": "shipmill.commands.entry:run"}


@pytest.mark.parametrize("words", [words for words in commands.MOVED if words != ("gh",)], ids=" ".join)
def test_s169_1_a_command_loads_its_module(words: Words, tmp_path: Path) -> None:
    """S-169-1, S-169-3: each command loads its own module, with its view"""
    name = commands.MOVED[words]
    ran, loaded = console(*words, "--help", home=tmp_path)
    assert ran.returncode == 0 and ran.stdout.startswith(f"usage: shipmill {' '.join(words)}"), ran.stderr
    assert f"shipmill.commands.{name}" in loaded


# proves: S-171-41
def test_s171_41_gh_loads_no_gate_and_its_help_is_ghs(tmp_path: Path) -> None:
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
    assert {"shipmill.commands.gh"} == loaded & {"shipmill.commands.gh", "shipmill.commands.gate"}


def test_s169_1_s169_3_a_run_loads_its_own_view_alone(tmp_path: Path) -> None:
    """S-169-1, S-169-3: `budget spend` printed through the console script loads no
    `gate` and no other command's view"""
    for how in ("--json", "--text"):
        ran, loaded = console("budget", "spend", how, home=tmp_path)
        assert ran.returncode == 0, ran.stderr
        assert not loaded & {"shipmill.commands.gate"}
        views = {name for name in loaded if name.startswith("shipmill.views.")}
        assert views == {"shipmill.views.base", "shipmill.views.budget_spend"}


@pytest.mark.parametrize(
    "argv", [("deprecations",), ("script", "gh-call"), ("script", "gh-call", "--help")], ids=" ".join
)
def test_s176_5_the_two_commands_of_the_old_cli_are_unknown_and_write_nothing(
    argv: tuple[str, ...], tmp_path: Path
) -> None:
    # proves: S-176-5
    ran, _ = console(*argv, home=tmp_path)
    assert (ran.returncode, ran.stderr.strip(), list(tmp_path.iterdir())) == (2, "", [])
    [refusal] = json.loads(ran.stdout)["refusals"]
    known = (
        "shipmill has no command 'deprecations'" if argv == ("deprecations",) else "shipmill script takes a command: "
    )
    assert refusal["code"] == "BAD_ARGUMENTS" and refusal["message"].startswith(known)
    assert "gh-call" not in refusal["message"]


def test_s166_2_the_longest_words_win_and_the_rest_are_the_commands() -> None:
    ran: list[tuple[str, Sequence[str]]] = []
    here: dict[Words, Run] = {words: result_of(words, ran) for words in (("items",), ("items", "show"))}
    assert moved(here, ["items", "show", "12", "--json"]).code == 0
    assert moved(here, ["items", "list"]).code == 0
    assert moved(here, ["itemsx"]).code == moved(here, ["status", "items"]).code == 2
    assert ran == [("items show", ["12", "--json"]), ("items", ["list"])]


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


# -- S-169-2: MOVED is the files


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
    each spelling argparse reads"""
    seen: list[tuple[str, Sequence[str]]] = []
    assert moved({("items", "show"): result_of(("items", "show"), seen)}, argv).code == 0
    assert seen == [("items show", rest)]
    parsed = commands.arguments("items show", "x").parse_args([word for word in rest if word != "1"])
    assert str(parsed.repo) == rest[-1 if rest[-1] != "1" else 1]


def test_s169_7_help_lists_every_command(tmp_path: Path) -> None:
    """S-169-7, S-175-29: `shipmill --help` lists every command in one list"""
    for flags in (["--help"], ["--repo", ".", "-h"]):
        ran, loaded = console(*flags, home=tmp_path)
        assert (ran.returncode, ran.stderr.strip()) == (0, "")
        assert ran.stdout.startswith("usage: shipmill [--repo PATH] <command> [options]\n")
        listed = ran.stdout.partition("\ncommands, each with its own --help:\n")[2].partition("\n\n")[0]
        every = sorted(commands.MOVED)
        assert [line.split("  ")[1] for line in listed.splitlines()] == [" ".join(words) for words in every]


def test_s169_7_a_group_lists_its_commands_or_is_refused(tmp_path: Path) -> None:
    """S-169-7: a group lists its commands under `--help`, and is a
    refusal naming them with no command or an unknown one"""
    ran, _ = console("budget", "--help", home=tmp_path)
    assert ran.returncode == 0 and ran.stdout.startswith("usage: shipmill budget <command>")
    assert "\n  budget spend  " in ran.stdout
    for argv in (["budget"], ["budget", "spent"]):
        ran, _ = console(*argv, home=tmp_path)
        assert ran.returncode == 2 and "shipmill budget takes a command: budget spend" in ran.stdout, ran.stderr


# -- S-175-29: what names no command is answered by the entry


def modules_run(*argv: str, home: Path) -> subprocess.CompletedProcess[str]:
    """`python -m shipmill` on argv in a process of its own"""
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
    return ran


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
    """S-175-29: by the console script and by `python -m shipmill` alike"""
    ran, loaded = console(*argv, home=tmp_path)
    assert ran.returncode == code and said in ran.stdout, ran.stderr
    assert ran.stderr.strip() == ""
    as_module = modules_run(*argv, home=tmp_path)
    assert (as_module.returncode, as_module.stdout) == (ran.returncode, ran.stdout)
