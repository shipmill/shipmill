"""Spec 166 section 5, build 5 (#3271): `ops/` holds the base types every operation shares,
`Code` with `INTERNAL`, `Refusal`, `Refused`, `Done` and `Result`, and the verdict store's
reader of a stored refusal, lifted from `operations.py`, which imports each back"""

import dataclasses
import datetime as dt
import json
from collections.abc import Callable, Sequence

import pytest

from shipmill import operations, ops
from shipmill.domain import ShipmillError
from shipmill.domain.items.verdict import StoredRefusal, StoredVerdict
from shipmill.domain.reference import ItemRef
from shipmill.ops import item_answer, stored
from shipmill.ops.result import internal, refused

from .moved_commands import moved

T0 = dt.datetime(2026, 12, 15, 9, 0, tzinfo=dt.UTC)

REPO = "demo/app"


def routed(
    run: Callable[[Sequence[str]], ops.Result], argv: Sequence[str] = ("ship", "it", "--now")
) -> tuple[int, dict[str, object], str]:
    """run as the moved command `ship it` through `entry.route`: its exit code, the JSON it
    printed on stdout and what it printed on stderr; the old parser must not run"""
    ran = moved({("ship", "it"): run}, argv)
    return ran.code, json.loads(ran.out), ran.err


def test_s166_12_code_has_internal_and_failed_and_the_old_names_are_ops_names() -> None:
    """S-166-12 (O-2): `ops.Code` holds `INTERNAL` beside `FAILED`, each code keeps its rule
    source, and `operations` imports every moved name back as the very object"""
    assert ops.Code.INTERNAL.value == "INTERNAL"
    assert ops.Code.FAILED.value == "FAILED"
    assert [code for code in ops.Code if code.rule is None] == [ops.Code.FAILED]
    for name in ("Code", "Next", "Refusal", "Refused", "refuse", "collect", "checked"):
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

    def broken(rest: Sequence[str]) -> ops.Result:
        raise KeyError("missing")

    code, printed, err = routed(broken)
    assert code == 1
    assert printed == {
        "ok": False,
        "command": "ship it",
        "refusals": [
            {"code": "INTERNAL", "rule": "S-166-12", "message": "KeyError: 'missing'", "fix": None, "next": "you"}
        ],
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

    def failing(rest: Sequence[str]) -> ops.Result:
        raise raised

    found, printed, _ = routed(failing)
    assert found == 2
    assert printed["refusals"] == [{"code": code, "rule": rule, "message": message, "fix": fix, "next": "you"}]


def test_s166_13_a_refusal_of_a_moved_command_renders_the_refusal_object_and_exits_2() -> None:
    """S-166-13 (O-1): a `Refused` a moved command raises prints
    `{"ok": false, "command": ..., "refusals": [{"code", "rule", "message", "fix", "next"}]}`
    and exits 2, every refusal in order with its rule source, a narrower one when it names one"""

    def refusing(rest: Sequence[str]) -> ops.Result:
        assert list(rest) == ["--now"]
        ops.collect(
            ops.Refusal(ops.Code.MENTION, "the text mentions `@amy`", "write it in a code span"),
            None,
            ops.Refusal(ops.Code.ZONE_ASK, "the zone asks", None, ops.Next.MAINTAINER, rule="S-048-2"),
        )
        return ops.Result("ship it")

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
                "next": "you",
            },
            {"code": "ZONE_ASK", "rule": "S-048-2", "message": "the zone asks", "fix": None, "next": "maintainer"},
        ],
    }


# proves: S-169-6
def test_s166_13_a_result_and_a_failure_name_their_command_and_say_which_they_are() -> None:
    """S-166-13, reworded by D-224 (3): `ops.Result` is ok and names its command; a refusal or an
    unexpected failure is an `ops.Failure`, not ok, exiting 2 or 1, an unexpected one alone"""
    done = ops.Result("items show")
    assert (done.ok, done.command) == (True, "items show")
    refusal = ops.refuse(ops.Code.MENTION, "m")
    failed = refused("items show", refusal)
    assert (failed.ok, failed.command, failed.exit_code) == (False, "items show", 2)
    broken = internal("items show", KeyError("x"))
    assert (broken.ok, broken.exit_code) == (False, 1)
    with pytest.raises(ShipmillError):
        ops.Failure("items show", broken.refusals + failed.refusals)
    with pytest.raises(ShipmillError):
        ops.Failure("items show", ())
    with pytest.raises(ShipmillError):
        ops.Failure("items show", refusal.refusals)  # type: ignore[arg-type]
    for name in ("", " items show"):
        with pytest.raises(ShipmillError):
            ops.Result(name)
        with pytest.raises(ShipmillError):
            ops.Failure(name, failed.refusals)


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
    shown = item_answer.applied(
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
        item_answer.applied(verdict(StoredRefusal("NO_SUCH_CODE", None, "m", None, "you")), None, T0)
