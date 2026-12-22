"""Spec 166 section 5, build 5 (#3271): `ops/` holds the base types every operation shares,
`Code` with `INTERNAL`, `Refusal`, `Refused`, `Done` and `Result`, and the verdict store's
reader of a stored refusal, lifted from `operations.py`, which imports each back"""

import dataclasses
import datetime as dt
import io
import json
from collections.abc import Sequence

import pytest

from shipmill import cli, commands, items_show, operations, ops
from shipmill.domain import ShipmillError
from shipmill.model import ItemRef, StoredRefusal, StoredVerdict
from shipmill.ops import stored

T0 = dt.datetime(2026, 12, 15, 9, 0, tzinfo=dt.UTC)

REPO = "demo/app"


def routed(
    command: commands.Command, argv: Sequence[str] = ("ship", "it", "--now")
) -> tuple[int, dict[str, object], str]:
    """Run command as the moved command `ship it` through `cli.route`: its exit code, the JSON it
    printed on stdout and what it printed on stderr; the old parser must not run"""
    out, err = io.StringIO(), io.StringIO()

    def old(given: list[str]) -> int:
        raise AssertionError(f"the old parser ran on {given}")

    code = cli.route(list(argv), {("ship", "it"): command}, old, out, err)
    return code, json.loads(out.getvalue()), err.getvalue()


def test_s166_12_code_has_internal_and_failed_and_the_old_names_are_ops_names() -> None:
    """S-166-12 (O-2): `ops.Code` holds `INTERNAL` beside `FAILED`, each code keeps its rule
    source, and `operations` imports every moved name back as the very object"""
    assert ops.Code.INTERNAL.value == "INTERNAL"
    assert ops.Code.FAILED.value == "FAILED"
    assert ops.RULES[ops.Code.FAILED] is None
    assert set(ops.RULES) == set(ops.Code)
    for name in ("Code", "RULES", "Next", "Refusal", "Refused", "refuse", "collect", "checked"):
        assert getattr(operations, name) is getattr(ops, name), name
    assert issubclass(operations.Done, ops.Done)


def test_s166_12_no_refused_carries_internal() -> None:
    """S-166-12: `INTERNAL` is an unexpected failure's code, never a refusal's, alone or among
    others, so a `Refused` always exits 2"""
    internal = ops.Refusal(ops.Code.INTERNAL, "boom")
    with pytest.raises(ShipmillError, match="INTERNAL"):
        ops.Refused([internal])
    with pytest.raises(ShipmillError, match="INTERNAL"):
        ops.Refused([ops.Refusal(ops.Code.MENTION, "a mention"), internal])
    with pytest.raises(ShipmillError, match="INTERNAL"):
        ops.collect(None, internal)


def test_s166_12_an_unexpected_exception_renders_internal_and_exits_1() -> None:
    """S-166-12: a moved command that raises anything but a `ShipmillError` prints the refusal
    object with the one refusal `INTERNAL`, its traceback on stderr, and exits 1"""

    def broken(rest: Sequence[str]) -> int:
        raise KeyError("missing")

    code, printed, err = routed(broken)
    assert code == 1
    assert printed == {
        "ok": False,
        "command": "ship it",
        "refusals": [{"code": "INTERNAL", "rule": "S-166-12", "message": "KeyError: 'missing'", "fix": None}],
    }
    assert "Traceback" in err and "KeyError" in err


@pytest.mark.parametrize(
    ("raised", "code", "rule", "message", "fix"),
    [
        (ops.refuse(ops.Code.FAILED, "GitHub answered 502"), "FAILED", None, "GitHub answered 502", None),
        (
            ShipmillError("the repo can't be read", "gh auth login"),
            "FAILED",
            None,
            "the repo can't be read",
            "gh auth login",
        ),
    ],
)
def test_s166_12_a_failed_read_is_a_refusal_and_exits_2(
    raised: ShipmillError, code: str, rule: str | None, message: str, fix: str | None
) -> None:
    """S-166-12: `FAILED`, raised as a `Refused` or read from a plain `ShipmillError` as
    `operations.failure` reads it, exits 2"""

    def failing(rest: Sequence[str]) -> int:
        raise raised

    found, printed, _ = routed(failing)
    assert found == 2
    assert printed["refusals"] == [{"code": code, "rule": rule, "message": message, "fix": fix}]


def test_s166_13_a_refusal_of_a_moved_command_renders_the_refusal_object_and_exits_2() -> None:
    """S-166-13 (O-1): a `Refused` a moved command raises prints
    `{"ok": false, "command": ..., "refusals": [{"code", "rule", "message", "fix"}]}` and exits
    2, every refusal in order with its rule source, a narrower one when it names one"""

    def refusing(rest: Sequence[str]) -> int:
        assert list(rest) == ["--now"]
        ops.collect(
            ops.Refusal(ops.Code.MENTION, "the text mentions `@amy`", "write it in a code span"),
            None,
            ops.Refusal(ops.Code.ZONE_ASK, "the zone asks", None, ops.Next.MAINTAINER, rule="S-048-2"),
        )
        return 0

    code, printed, _ = routed(refusing)
    assert code == 2
    assert printed == {
        "ok": False,
        "command": "ship it",
        "refusals": [
            {
                "code": "MENTION",
                "rule": "D-61",
                "message": "the text mentions `@amy`",
                "fix": "write it in a code span",
            },
            {"code": "ZONE_ASK", "rule": "S-048-2", "message": "the zone asks", "fix": None},
        ],
    }


def test_s166_13_a_moved_command_that_returns_prints_nothing_of_its_own_here() -> None:
    """S-166-13: a moved command that returns keeps its exit code; the route adds no output"""
    out, err = io.StringIO(), io.StringIO()
    assert cli.route(["ship", "it"], {("ship", "it"): lambda rest: 0}, lambda given: 9, out, err) == 0
    assert (out.getvalue(), err.getvalue()) == ("", "")


def test_s166_13_result_names_its_command_and_its_exit() -> None:
    """S-166-13: `ops.Result` is ok with no refusals and exits 0, refused exits 2, an unexpected
    failure is its one refusal and exits 1; a result that is ok has no refusal object"""
    done = ops.Result("items show")
    assert (done.ok, done.exit_code) == (True, 0)
    with pytest.raises(ShipmillError):
        done.refusal()
    refusal = ops.Refusal(ops.Code.MENTION, "m")
    assert ops.Result("items show", refusals=(refusal,)).exit_code == 2
    internal = ops.Refusal(ops.Code.INTERNAL, "boom")
    assert ops.Result("items show", refusals=(internal,)).exit_code == 1
    with pytest.raises(ShipmillError):
        ops.Result("items show", refusals=(internal, refusal))
    with pytest.raises(ShipmillError):
        ops.Result("", refusals=(refusal,))


def test_s166_14_done_holds_touched_and_wrote_alone() -> None:
    """S-166-14 (O-3): `ops.Done` holds `touched` and `wrote` and no untyped field list; the old
    tree's `operations.Done` keeps `lines` and `extra` over it until 4.2"""
    assert [f.name for f in dataclasses.fields(ops.Done)] == ["touched", "wrote"]
    ref = ItemRef(REPO, 7)
    assert ops.Done(touched=(ref,)) == ops.Done(touched=(ref,), wrote=())
    with pytest.raises(ShipmillError):
        ops.Done(touched=(7,))  # type: ignore[arg-type]
    with pytest.raises(ShipmillError):
        ops.Done(touched=(), wrote=("a comment",))  # type: ignore[arg-type]
    old = operations.Done("https://x/1", False, False, extra=(("created", True),), touched=(ref,))
    assert old.as_dict() == {"comment": "https://x/1", "dry_run": False, "label_removed": False, "created": True}
    with pytest.raises(ShipmillError):
        operations.Done(None, True, False, touched=(ref,))
    with pytest.raises(ShipmillError):
        operations.Done(None, False, False, touched=(7,))  # type: ignore[arg-type]


def verdict(*refusals: StoredRefusal) -> StoredVerdict:
    return StoredVerdict("BLOCKED", ("#7 BLOCKED state=OPEN",), refusals, (), None, T0)


def test_s166_15_the_reader_turns_a_stored_code_into_a_code() -> None:
    """S-166-15 (M-5): the verdict store's reader in `ops` turns each stored refusal's code and
    next step into a `Code` and a `Next`, its rule source as stored"""
    found = stored.refusals(
        verdict(
            StoredRefusal("BEHIND_BASE", "D-119", "the head lacks origin/main", "rebase it", "you"),
            StoredRefusal("ZONE_ASK", "S-048-2", "the zone asks", None, "maintainer"),
            StoredRefusal("FAILED", None, "GitHub answered 502", None, "gate"),
        )
    )
    assert [(r.code, r.source, r.next) for r in found] == [
        (ops.Code.BEHIND_BASE, "D-119", ops.Next.YOU),
        (ops.Code.ZONE_ASK, "S-048-2", ops.Next.MAINTAINER),
        (ops.Code.FAILED, None, ops.Next.GATE),
    ]
    assert found[0].rule is None  # the code's own source, not a narrower one


@pytest.mark.parametrize(
    "refusal",
    [
        StoredRefusal("NO_SUCH_CODE", "S-999-1", "a newer shipmill wrote it", None, "you"),
        StoredRefusal("INTERNAL", "S-166-12", "no verdict holds it", None, "you"),
        StoredRefusal("MENTION", "D-61", "an unknown next step", None, "someone"),
        StoredRefusal("FAILED", "S-143-5", "a FAILED refusal names no rule", None, "you"),
    ],
)
def test_s166_15_the_reader_refuses_a_stored_code_code_doesnt_hold(refusal: StoredRefusal) -> None:
    """S-166-15: a stored code `Code` doesn't hold, `INTERNAL`, or a next step `Next` doesn't
    hold is refused, so `domain` needs no second enum"""
    with pytest.raises(ShipmillError):
        stored.refusals(verdict(refusal))


def test_s166_15_items_show_reads_stored_refusals_through_the_reader() -> None:
    """S-166-15: `items show` shows a stored verdict's refusals as the reader reads them, as
    `pr_gate.py --json` printed them, and refuses one with a code it doesn't know"""
    shown = items_show.applied(
        verdict(StoredRefusal("BEHIND_BASE", "D-119", "the head lacks origin/main", "rebase it", "you")), None, T0
    )
    assert shown.refusals == (
        {
            "code": "BEHIND_BASE",
            "rule": "D-119",
            "message": "the head lacks origin/main",
            "fix": "rebase it",
            "next": "you",
        },
    )
    with pytest.raises(ShipmillError, match="NO_SUCH_CODE"):
        items_show.applied(verdict(StoredRefusal("NO_SUCH_CODE", None, "m", None, "you")), None, T0)
