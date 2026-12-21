"""Spec 166 section 2 (S-166-2): `cli.run` routes a command `commands.MOVED` names to
`commands/` and any other to the old parser"""

from collections.abc import Sequence

import pytest

from shipmill import cli, commands


def test_s166_2_moved_is_empty() -> None:
    """S-166-2: no command has moved through 4.0, and `MOVED` can't be changed in place"""
    assert dict(commands.MOVED) == {}
    with pytest.raises(TypeError):
        commands.MOVED[("status",)] = lambda rest: 0  # type: ignore[index]


@pytest.mark.parametrize("argv", [[], ["status"], ["items", "show", "12", "--json"], ["--version"]])
def test_s166_2_any_command_not_moved_runs_the_old_parser(argv: list[str]) -> None:
    """S-166-2: with `MOVED` empty, the old parser gets the very arguments and its exit code is
    the code"""
    seen: list[list[str]] = []

    def old(given: list[str]) -> int:
        seen.append(given)
        return 7

    assert cli.route(argv, old=old) == 7
    assert seen == [argv]


def test_s166_2_a_moved_command_runs_from_commands_and_not_the_old_parser() -> None:
    """S-166-2: a command `MOVED` names runs with the arguments after its words, the longest
    words winning, and the old parser never runs; another command still reaches the old one"""
    ran: list[tuple[str, Sequence[str]]] = []

    def items(rest: Sequence[str]) -> int:
        ran.append(("items", rest))
        return 3

    def show(rest: Sequence[str]) -> int:
        ran.append(("items show", rest))
        return 4

    def old(given: list[str]) -> int:
        ran.append(("old", given))
        return 0

    moved: dict[tuple[str, ...], commands.Command] = {("items",): items, ("items", "show"): show}
    assert cli.route(["items", "show", "12", "--json"], moved, old) == 4
    assert cli.route(["items", "list"], moved, old) == 3
    assert cli.route(["itemsx"], moved, old) == 0
    assert cli.route(["status", "items"], moved, old) == 0
    assert ran == [
        ("items show", ["12", "--json"]),
        ("items", ["list"]),
        ("old", ["itemsx"]),
        ("old", ["status", "items"]),
    ]


def test_s166_2_route_runs_the_real_old_parser_unchanged(capsys: pytest.CaptureFixture[str]) -> None:
    """S-166-2: through `route`, the old parser prints what it printed and exits as it exited"""
    with pytest.raises(SystemExit) as via_route:
        cli.route(["--help"])
    routed = capsys.readouterr()
    with pytest.raises(SystemExit) as via_main:
        cli.main(["--help"])
    direct = capsys.readouterr()
    assert (via_route.value.code, routed) == (via_main.value.code, direct)
