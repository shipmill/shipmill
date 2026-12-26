"""Spec 161 section 5 (D-205): `status --item`, `queue` and `status --summary` are dropped. Each
call exits 2 naming what to run instead, before any read; no command prints a hint naming a
dropped command; and `gate --dry-run --walk` is the gate's alone"""

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

from shipmill import cli, cli_command, commands
from shipmill.commands import entry

from . import source_tree

ROOT = Path(__file__).resolve().parents[1]
DROPPED = ("status --item", "status --summary", "shipmill queue", "`queue`", "queue owner/name")


@pytest.mark.parametrize(
    ("argv", "named"),
    [
        (["status", "--item", "12"], "items show 12`"),
        (["status", "acme/app", "--item", "12", "--json"], "items show 12 -R acme/app`"),
        (["status", "--item", "https://github.com/acme/app/issues/12"], "items show 12`"),
        (["status", "--item", "G-3"], "items show G-3`"),
        (["status", "--summary"], "status`, whose verdict"),
        (["status", "--summary", "--full", "--json"], "status`, whose verdict"),
        (["queue"], "gate owner/name --dry-run --walk`"),
        (["queue", "acme/app", "--json", "--view", "tier"], "gate acme/app --dry-run --walk`"),
    ],
)
def test_s161_17_a_dropped_command_exits_2_naming_what_to_run_instead(
    argv: list[str], named: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # tmp_path is no checkout: the refusal comes before any read, git's included
    words = ["--repo", str(tmp_path), *argv]
    found = commands.find(words)
    assert (entry.execute(found, sys.stdout, sys.stderr) if found is not None else cli.main(words)) == 2
    out, err = capsys.readouterr()
    # `status` moved (spec 169 slice 20): its refusal is the object on stdout; `queue`'s is the old CLI's line
    said = json.loads(out)["refusals"][0]["message"] if argv[0] == "status" else err
    assert (out == "") is (argv[0] != "status")
    assert f"is dropped (spec 161): run `{cli_command()} {named}" in said


@pytest.mark.parametrize("given", [["--repo", "{clone}"], ["--repo={clone}"]])
def test_3086_queue_names_the_checkouts_own_slug(
    given: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """#3086 N-2: with no slug after `queue`, the refusal names the --repo checkout's GitHub
    origin, not the placeholder"""
    clone = tmp_path / "clone"
    subprocess.run(["git", "init", "-q", str(clone)], check=True)
    subprocess.run(["git", "-C", str(clone), "remote", "add", "origin", "git@github.com:acme/app.git"], check=True)
    assert cli.main([*(word.format(clone=clone) for word in given), "queue"]) == 2
    assert f"run `{cli_command()} gate acme/app --dry-run --walk`" in capsys.readouterr().err


def test_s161_17_the_dropped_flags_are_in_no_help(capsys: pytest.CaptureFixture[str]) -> None:
    for argv in (["--help"], ["status", "--help"], ["items", "show", "--help"]):
        found = commands.find(argv)
        with pytest.raises(SystemExit):
            entry.execute(found, sys.stdout, sys.stderr) if found is not None else cli.main(argv)
        shown = capsys.readouterr().out
        assert not any(name in shown for name in ("--item", "--summary", "--compare", "queue "))


def strings(path: Path) -> list[tuple[int, str]]:
    """The string literals of a module that aren't docstrings: what it can print"""
    walked = source_tree.nodes(path)
    docs = {
        id(node.body[0].value)
        for node in walked
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    return [
        (node.lineno, node.value)
        for node in walked
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs
    ]


def test_s161_17_no_command_prints_a_hint_naming_a_dropped_command() -> None:
    refusals = {"status --item is dropped", "status --summary is dropped", "queue is dropped"}
    found = [
        f"{path.relative_to(ROOT)}:{line}: {text[:80]!r}"
        for folder in (ROOT / "src" / "shipmill", ROOT / "skills")
        for path in source_tree.python_files(folder)
        for line, text in strings(path)
        if any(name in text for name in DROPPED) and not any(said in text for said in refusals)
    ]
    assert found == []


def test_s161_26_no_command_but_gate_starts_the_dry_run_walk() -> None:
    """S-161-26: `queue` ran `gate --dry-run --walk`; now only the gate's own parser names --walk"""
    found = [
        str(path.relative_to(ROOT)) for path in source_tree.files() for _, text in strings(path) if text == "--walk"
    ]
    # the gate's flag in the parser, and the gate's own name for why it walked
    assert found == ["src/shipmill/cli.py", "src/shipmill/domain/gate/precheck.py"]
    parser = cli._parser()
    gate = parser.parse_args(["gate", "acme/app", "--dry-run", "--walk"])
    assert (gate.command, gate.dry_run, gate.walk) == ("gate", True, True)


def test_s161_18_the_count_and_time_are_written_into_the_specs_verification() -> None:
    text = (ROOT / "docs" / "specs" / "161-status-from-cache.md").read_text(encoding="utf-8")
    verification = text.split("## Verification", 1)[1]
    assert "S-161-18" in verification and "items show" in verification and "gh` runs in" in verification


def test_3086_an_origin_that_is_no_plain_slug_reads_as_the_placeholder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """#3093 review F-2: a control character in remote.origin.url reaches no refusal"""
    clone = tmp_path / "clone"
    subprocess.run(["git", "init", "-q", str(clone)], check=True)
    url = "https://github.com/acme/app\x1b[31m.git"
    subprocess.run(["git", "-C", str(clone), "remote", "add", "origin", url], check=True)
    assert cli.main(["--repo", str(clone), "queue"]) == 2
    err = capsys.readouterr().err
    assert f"run `{cli_command()} gate owner/name --dry-run --walk`" in err and "\x1b" not in err
