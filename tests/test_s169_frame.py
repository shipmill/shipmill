"""Spec 169 section 2, the frame (S-169-3 to S-169-6, D-224): a view's exits, bare value, stream and
rows, `ok` on every result, the refusal's own type, and the guard's `command`"""

import dataclasses
import json
import subprocess
import sys
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Literal, get_type_hints

import pytest

from shipmill import commands, ops, present
from shipmill.commands import Words, entry
from shipmill.ops import Failure, Result
from shipmill.ops.line_edit import LineAdded, LineEdited
from shipmill.views import Exits, Rows, View

from .moved_commands import Run, moved

ROOT = Path(__file__).resolve().parent.parent
VIEWS = ROOT / "src" / "shipmill" / "views"


class Verdict(Enum):
    READY = "ready"
    HELD = "held"
    BLOCKED = "blocked"


@dataclass(frozen=True, slots=True)
class Row:
    item: str
    state: str
    note: str | None = None


@dataclass(frozen=True, slots=True)
class Check(Result):
    verdict: Verdict = Verdict.READY
    clean: bool = True
    word: Literal["yes", "no"] = "yes"
    count: int = 0
    text: str = ""
    rows: tuple[Row, ...] = ()
    names: tuple[str, ...] = ()


ALL = {Verdict.READY: 0, Verdict.HELD: 1, Verdict.BLOCKED: 3}


def check(**fields: Any) -> Run:
    return lambda rest: Check("check", **fields)


# -- S-169-3: one view module per command


def returned(name: str) -> object:
    """The result type a command's `run` declares"""
    return get_type_hints(entry.load_module(name).run).get("return")


def test_s169_3_views_holds_one_module_per_moved_command() -> None:
    """S-169-3: `views/`'s modules are the moved commands', beside `base.py` and the graph's, which
    `items show` takes when it moves (slice 6). A command that records one comment has none: `base.py`
    holds the view they share (spec 171 section 2). `unlink` and the `script chains` forms print `link`'s
    result, so its view (S-171-27). `text_write`'s view is that of `gh`, which moves in spec 171's slice 25.
    The three `script changelog-guard` forms print one operation's result, so `changelog_guard`'s view (S-174-2).
    The edits of docs/product.md and REVIEW.md share the view of `line_edit`, the operation whose result each
    returns (spec 175's slice 1)"""
    shared = {name for name in commands.MOVED.values() if hasattr(entry.load_module(name), "relay_arguments")}
    shared |= {"unlink", "script_chains_link", "script_chains_unlink"}
    shared |= {f"script_changelog__guard_{form}" for form in ("check", "move", "union")}
    edits = {name for name in commands.MOVED.values() if returned(name) in (LineEdited, LineAdded)}
    assert len(edits) == 13
    shared |= edits
    held = {path.stem for path in VIEWS.glob("*.py")} - {"__init__", "base"}
    named = {"items_show", "text_write", "changelog_guard", "line_edit"}
    assert held - named == set(commands.MOVED.values()) - {"items_show"} - shared


# -- S-169-4: exits


@pytest.mark.parametrize(
    ("exits", "reason"),
    [
        (Exits("verdict", {Verdict.READY: 0, Verdict.HELD: 1}), "left out .*BLOCKED"),
        (Exits("verdict", {**ALL, "ready": 0}), "unknown .*ready"),
        (Exits("clean", {True: 0}), r"left out \[False\]"),
        (Exits("word", {"yes": 0}), r"left out \['no'\]"),
        (Exits("count", {0: 0}), "no enum, bool or Literal"),
        (Exits("lost", {}), "none of its fields"),
        (Exits("clean", {True: 0, False: 256}), "from 0 to 255"),
        (Exits("clean", {True: False, False: True}), "whole numbers"),
    ],
)
def test_s169_4_exits_that_leave_out_an_outcome_raise_at_import(exits: Exits, reason: str) -> None:
    """S-169-4: a view is declared when its module is imported, and one whose `exits` leaves a value
    of its outcome field without a code is a TypeError there"""
    with pytest.raises(TypeError, match=reason):
        View(Check, text=("verdict",), exits=exits)


@pytest.mark.parametrize(
    ("exits", "fields", "code"),
    [
        (Exits("verdict", ALL), {"verdict": Verdict.READY}, 0),
        (Exits("verdict", ALL), {"verdict": Verdict.BLOCKED}, 3),
        (Exits("clean", {True: 0, False: 1}), {"clean": False}, 1),
        (Exits("word", {"yes": 0, "no": 2}), {"word": "no"}, 2),
        (None, {"clean": False}, 0),
    ],
)
def test_s169_4_the_declared_outcome_sets_the_exit_code(
    exits: Exits | None, fields: Mapping[str, Any], code: int
) -> None:
    """S-169-4: the result is printed as a result, `ok` true, whatever code its outcome declares"""
    ran = moved({("check",): check(**fields)}, ["check"], View(Check, text=("verdict",), exits=exits))
    assert ran.code == code and json.loads(ran.out)["ok"] is True


# -- S-169-5: bare, stream, rows


@pytest.mark.parametrize("tty", [True, False])
def test_s169_5_bare_prints_the_value_alone_unless_json_is_given(tty: bool) -> None:
    """S-169-5: a shell value ends in one line end and a document is printed as it is, on a terminal
    and off one; `--json` gives the result"""
    view = View(Check, bare="text")
    for text, printed in (("12", "12\n"), ("# A\n\n\x1b| b\n", "# A\n\n\x1b| b\n"), ("", "\n")):
        run: Mapping[Words, Run] = {("check",): check(text=text)}
        assert moved(run, ["check"], view, tty=tty).out == printed
        assert moved(run, ["check", "--text"], view, tty=tty).out == printed
        assert json.loads(moved(run, ["check", "--json"], view, tty=tty).out)["text"] == text
    assert moved({("check",): check(count=3)}, ["check"], View(Check, bare="count")).out == "3\n"


def test_s169_5_a_bare_value_that_is_no_value_fails() -> None:
    ran = moved({("check",): check()}, ["check"], View(Check, bare="rows"))
    assert ran.code == 1 and json.loads(ran.out)["refusals"][0]["code"] == "INTERNAL"


def stream(rest: Sequence[str]) -> Iterator[Result]:
    yield Check("check", count=1)
    yield Check("check", count=2, verdict=Verdict.HELD)
    yield Check("check", count=3)


def test_s169_5_stream_prints_one_json_line_per_result_off_a_terminal() -> None:
    """S-169-5: each result whole on its line; on a terminal one text line each; the exit code is
    the highest any result declares"""
    view = View(Check, text=("count", "verdict"), stream=True, exits=Exits("verdict", ALL))
    ran = moved({("check",): stream}, ["check"], view)
    lines = [json.loads(line) for line in ran.out.splitlines()]
    assert ran.code == 1
    assert [(line["ok"], line["command"], line["count"]) for line in lines] == [(True, "check", n) for n in (1, 2, 3)]
    shown = moved({("check",): stream}, ["check"], view, tty=True)
    assert shown.out == "count: 1  verdict: ready\ncount: 2  verdict: held\ncount: 3  verdict: ready\n"


def test_s169_5_a_stream_that_breaks_ends_in_its_failure() -> None:
    """S-169-5, S-169-6: what came before is printed, then the refusal object on its own line"""

    def breaks(rest: Sequence[str]) -> Iterator[Result]:
        yield Check("check", count=1)
        raise ops.refuse(ops.Code.FAILED, "GitHub answered 502")

    ran = moved({("check",): breaks}, ["check"], View(Check, text=("count",), stream=True))
    first, last = map(json.loads, ran.out.splitlines())
    assert (ran.code, first["ok"], last["ok"]) == (2, True, False)
    undeclared = moved({("check",): stream}, ["check"], View(Check, text=("count",)))
    assert undeclared.code == 1 and "declares no stream" in undeclared.out


def test_s169_5_rows_prints_one_line_per_row_with_its_columns() -> None:
    """S-169-5: the view's own fields first, then a line per row with the declared columns alone,
    each value escaped; a list with no row says none"""
    view = View(Check, text=("count",), rows=Rows("rows", ("item", "note")))
    rows = (Row("#1", "open", "a\nb"), Row("#2", "closed"))
    ran = moved({("check",): check(rows=rows, count=2)}, ["check"], view, tty=True)
    assert ran.out == "count: 2\nitem: #1  note: a\\nb\nitem: #2  note: none\n"
    assert moved({("check",): check()}, ["check"], view, tty=True).out == "count: 0\nrows: none\n"
    whole = json.loads(moved({("check",): check(rows=rows)}, ["check"], view).out)
    assert whole["rows"][1] == {"item": "#2", "state": "closed", "note": None}


@pytest.mark.parametrize(
    ("declared", "reason"),
    [
        ({"rows": Rows("rows", ("item", "lost"))}, "names \\['lost'\\]"),
        ({"rows": Rows("rows", ())}, "each column once"),
        ({"rows": Rows("names", ("item",))}, "not a list of one dataclass's rows"),
        ({"rows": Rows("rows", ("item",)), "text": ("rows",)}, "its text doesn't name it too"),
        ({"bare": "lost"}, "none of its fields"),
        ({"bare": "text", "text": ("count",)}, "names no text beside it"),
        ({"bare": "text", "stream": True}, "one text form"),
        ({"bare": "text", "rows": Rows("rows", ("item",))}, "one text form"),
        ({"stream": True}, "each field its text shows once"),
    ],
)
def test_s169_5_a_text_form_that_names_no_field_or_two_forms_raises(declared: Any, reason: str) -> None:
    with pytest.raises(TypeError, match=reason):
        View(Check, **declared)


# -- S-169-6: ok on a result, and the refusal's own type


def test_s169_6_a_results_json_has_ok_and_command_first() -> None:
    """S-169-6: `ok`, true, and `command` are fields of every result, its own after them"""
    ran = moved({("check",): check()}, ["check"], View(Check, text=("count",)))
    record = json.loads(ran.out)
    assert list(record)[:3] == ["ok", "command", "verdict"]
    assert (record["ok"], record["command"], ran.code) == (True, "check", 0)
    assert [f.name for f in dataclasses.fields(Result)] == ["ok", "command"]
    with pytest.raises(TypeError):
        Result("check", ok=False)  # type: ignore[call-arg]


@pytest.mark.parametrize("tty", [True, False])
def test_s169_6_a_refusals_json_has_exactly_three_keys(tty: bool) -> None:
    """S-169-6: exactly `ok` false, `command` and `refusals`, each refusal its five keys (S-171-2), exit 2;
    an unexpected failure is the same shape with `INTERNAL`, exit 1"""

    def refuses(rest: Sequence[str]) -> Result:
        raise ops.refuse(ops.Code.MENTION, "a mention", "a code span")

    def breaks(rest: Sequence[str]) -> Result:
        return Check("check", count=1 // len(rest))

    for run, code, name in ((refuses, 2, "MENTION"), (breaks, 1, "INTERNAL")):
        ran = moved({("check",): run}, ["check"], tty=tty)
        record = json.loads(ran.out)
        assert ran.code == code
        assert list(record) == ["ok", "command", "refusals"] == [f.name for f in dataclasses.fields(Failure)]
        assert (record["ok"], record["command"]) == (False, "check")
        (refusal,) = record["refusals"]
        assert list(refusal) == ["code", "rule", "message", "fix", "next"] and refusal["code"] == name
        assert ("Traceback" in ran.err) is (code == 1)


def test_s169_6_a_result_naming_another_command_or_no_result_fails() -> None:
    """The runner prints the command's own result alone"""
    runs: list[Any] = [lambda rest: Result("other"), lambda rest: [3]]
    for run in runs:
        ran = moved({("check",): run}, ["check"])
        assert ran.code == 1 and "returns its own ops.Result" in ran.out


def test_s169_6_a_bad_argument_is_a_refusal_with_its_usage() -> None:
    def parses(rest: Sequence[str]) -> Result:
        commands.arguments("check", "x").parse_args(rest)
        return Result("check")

    for argv in (["check", "--jso"], ["check", "--json", "--text"], ["check", "more"]):
        ran = moved({("check",): parses}, argv)
        (refusal,) = json.loads(ran.out)["refusals"]
        assert (
            ran.code == 2 and refusal["code"] == "BAD_ARGUMENTS" and refusal["fix"].startswith("usage: shipmill check")
        )


def test_s169_5_a_flag_after_a_double_dash_is_no_format() -> None:
    """What follows `--` is the command's, so the runner reads no format there"""
    view = View(Check, text=("count",))
    assert moved({("check",): check()}, ["check", "--", "--json"], view, tty=True).out == "count: 0\n"
    assert present.chosen(as_json=False, as_text=False, tty=False, bare=True) is present.Format.TEXT


# -- the guard's `command`: a skill script runs a moved command as the CLI does


SCRIPT = """import sys
from pathlib import Path

sys.path.insert(0, {skills!r})
import _shipmill_guard

_shipmill_guard.check({beside!r}, ("budget", "spend"), __name__ == "__main__")
_shipmill_guard.command(globals(), ("budget", "spend"))
"""


def test_s169_2_a_script_runs_a_moved_command_as_the_cli_does(tmp_path: Path) -> None:
    """Spec 169 section 2: the guard's `command` gives the CLI's output and exit code for the
    script's arguments, and refuses the script as a module, naming the command"""
    skills = ROOT / "skills"
    beside = str(skills / "github-ship-watch" / "scripts" / "spend.py")
    script = tmp_path / "spend.py"
    script.write_text(SCRIPT.format(skills=str(skills), beside=beside), encoding="utf-8")
    env = {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"}

    def ran(*argv: str) -> tuple[int, str]:
        done = subprocess.run([sys.executable, *argv], capture_output=True, text=True, env=env, check=False)
        return done.returncode, done.stdout or done.stderr

    for argv in (("--by", "nope"), ("--help",)):
        cli = ran("-c", "from shipmill.commands.entry import run; run()", "budget", "spend", *argv)
        assert ran(str(script), *argv) == cli and cli[0] == (2 if argv[0] == "--by" else 0)
    code, said = ran(str(script), "--text")
    assert code == 0 and said.endswith("buckets: none\nrows: none\n")
    code, said = ran("-c", f"import sys; sys.path.insert(0, {str(tmp_path)!r}); import spend")
    assert code == 1 and "only runs `shipmill budget spend`: it holds no names" in said


# -- slice 11: what `history` and `states` need of the frame


def test_s169_5_a_stream_may_print_its_exceptions_lines() -> None:
    """S-169-5: a result of a stream that declares `exception` prints those lines on a terminal,
    and one JSON line off one"""

    def two(rest: Sequence[str]) -> Iterator[Result]:
        yield Check("check", count=1)
        yield Check("check", count=2)

    view = View(Check, ("count",), lambda answer, asked: [f"n {answer.count}", "\x1b"], stream=True)
    assert moved({("check",): two}, ["check"], view, tty=True).out == "n 1\n\\u001b\nn 2\n\\u001b\n"
    out = moved({("check",): two}, ["check"], view).out
    assert [json.loads(line)["count"] for line in out.splitlines()] == [1, 2]


def test_s169_2_a_command_that_reads_no_checkout_takes_no_repo_path() -> None:
    """Its own `--repo` can then name a repo, as `states` does"""
    parser = commands.arguments("check", "Check.", checkout=False)
    parser.add_argument("--repo", action="append")
    assert parser.parse_args(["--repo", "a/b", "--repo", "c/d", "--json"]).repo == ["a/b", "c/d"]
    with pytest.raises(ops.Refused, match="unrecognized arguments: --repo"):
        commands.arguments("check", "Check.", checkout=False).parse_args(["--repo", "."])
