"""v2's commands (spec 166 section 2): `MOVED` names each command that runs on the core, by its
words, and `cli.run` runs a command it names from here and any other through the old parser.
It is empty through 4.0; 4.1 moves the first command"""

import json
import traceback
from collections.abc import Callable, Mapping, Sequence
from types import MappingProxyType
from typing import TextIO

from shipmill import ops, policy
from shipmill.domain.errors import ShipmillError
from shipmill.ops.result import internal, refused

type Command = Callable[[Sequence[str]], int]
"""A moved command: it takes the arguments after its words and returns the exit code"""

MOVED: Mapping[tuple[str, ...], Command] = MappingProxyType({})
"""The moved commands, each under its words (`("items", "show")`); empty after 4.0"""


def find(argv: Sequence[str], moved: Mapping[tuple[str, ...], Command]) -> tuple[Command, Sequence[str]] | None:
    """The moved command `argv` starts with, the one with the most words when two match, and the
    arguments after its words; None when `argv` names no moved command"""
    matches = [words for words in moved if words and tuple(argv[: len(words)]) == words]
    if not matches:
        return None
    words = max(matches, key=len)
    return moved[words], argv[len(words) :]


def run(words: Sequence[str], command: Command, rest: Sequence[str], out: TextIO, err: TextIO) -> int:
    """A moved command run as the output rule says (spec 166 section 5, O-1, O-2): its exit code
    when it returns; a `Refused` it raises prints the refusal object, `ops.Result`'s, on `out`
    and exits 2; any other exception prints the same shape with the one refusal `INTERNAL` and
    its traceback on `err`, and exits 1. Settings `policy.load` can't read (`policy.Invalid`) are
    the refusal `BAD_ARGUMENTS` (O-5), and any other `ShipmillError` that isn't a refusal is the
    refusal `FAILED` (S-143-5), each keeping the fix it names"""
    name = " ".join(words)
    try:
        return command(rest)
    except ops.Refused as exc:
        result = refused(name, exc)
    except policy.Invalid as exc:
        result = refused(name, ops.Refused([ops.Refusal(ops.Code.BAD_ARGUMENTS, str(exc), exc.fix)]))
    except ShipmillError as exc:
        result = refused(name, ops.Refused([ops.Refusal(ops.Code.FAILED, str(exc), exc.fix)]))
    except Exception as exc:  # noqa: BLE001 - an unexpected failure is a result too: INTERNAL, its traceback, exit 1
        traceback.print_exception(exc, file=err)
        result = internal(name, exc)
    print(json.dumps(result.refusal()), file=out)
    return result.exit_code
