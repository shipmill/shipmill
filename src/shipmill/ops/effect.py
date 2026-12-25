"""What an operation gives back: its `Effect`, or a `Partial` when it failed after a write"""

from dataclasses import dataclass, replace
from types import TracebackType
from typing import Self

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.change import Change, Commented, CommentEdited, Created, Reviewed, changed
from shipmill.domain.items.hub import Unsettled
from shipmill.domain.leaks import LeakRefused
from shipmill.domain.reference import ItemRef
from shipmill.ops.done import NOTHING, Done
from shipmill.ops.refusal import Code, Refusal, Refused
from shipmill.ops.result import Failure, Result, Unfinished, refused
from shipmill.policy import Invalid

RETRY = "run the same command again: it looks for what this run wrote, and makes only the steps that are left"


@dataclass(frozen=True, slots=True)
class Effect[R: Result]:
    """An operation's outcome: `result`, which its command prints, and `done`, what it wrote, which
    the item cache follows"""

    result: R
    done: Done


@dataclass(frozen=True, slots=True, kw_only=True)
class Recorded(Result):
    """The result of every operation whose one text is a comment: the comment's URL, None on a dry
    run, and on a dry run the lines it would write. `item` is None where a dry run would file it.
    `already` is true when an earlier run had posted the comment, so this one posted nothing"""

    item: ItemRef | None
    comment: str | None
    dry_run: bool = False
    label_removed: bool = False
    already: bool = False
    lines: tuple[str, ...] = ()


class Partial(Refused):
    """An operation that failed after a write: why, the URLs of what it wrote, and the `Done` of
    those writes. A write that may have landed is in the message and in `done.touched`, never in
    `written`"""

    def __init__(self, error: BaseException, done: Done) -> None:
        found = reported(error).refusals
        again = isinstance(error, Unsettled) and error.ref is not None  # a rerun finds it on its item
        super().__init__(
            [replace(r, fix=RETRY) if r.code is Code.FAILED and (again or r.fix is None) else r for r in found]
        )
        self.written = urls(done)
        if isinstance(error, Unsettled) and error.landed and error.ref is not None:
            self.written = tuple(dict.fromkeys((*self.written, _page(error.ref))))
        self.done = done


def reported(error: BaseException) -> Refused:
    """Any failure as the refusals a command prints: a `Refused` as it is, a leak as `LEAK` naming
    the kinds alone, never the text, settings that can't be read as `BAD_ARGUMENTS`, and anything else as
    `FAILED`"""
    if isinstance(error, Refused):
        return error
    if isinstance(error, LeakRefused):
        kinds = ", ".join(error.kinds)
        fix = f"run `{cli_command()} leaks check` on the text to see where, and take it out"
        return Refused([Refusal(Code.LEAK, f"the leak check found {kinds} in the text, which was not sent", fix)])
    if isinstance(error, Invalid):
        return Refused([Refusal(Code.BAD_ARGUMENTS, str(error), error.fix)])
    if isinstance(error, ShipmillError):
        return Refused([Refusal(Code.FAILED, str(error), error.fix)])
    return Refused([Refusal(Code.FAILED, f"{type(error).__name__}: {error}")])


def failed(command: str, error: Exception, done: Done = NOTHING) -> Failure:
    """What a command prints when it failed: the refusals, and with them the URLs of what it wrote,
    done's when the operation itself went through"""
    if done.touched and not isinstance(error, Partial):
        error = Partial(error, done)
    failure = refused(command, reported(error))
    return Unfinished(command, failure.refusals, error.written) if isinstance(error, Partial) else failure


def urls(done: Done) -> tuple[str, ...]:
    """Where to read the writes: each text's own URL, or the item's for writes with none"""
    texts = [change.url for change in done.wrote if isinstance(change, Commented | CommentEdited | Created | Reviewed)]
    items = [_page(ref) for change in done.wrote for ref in changed(change)]
    return tuple(dict.fromkeys(texts or items))


def _page(ref: ItemRef) -> str:
    return f"https://github.com/{ref.repo}/issues/{ref.number}"


class Writes:
    """The writes of one operation, taken down as they land:

        with ops.Writes() as writes:
            posted = writes.made(hub.comment(ref, body))
            writes.made(hub.remove_label(thread, label))
        return ops.Effect(result, writes.done)

    A failure inside leaves as a `Partial` once a write landed or may have; one before that leaves as
    it is. An operation reads for its earlier run's writes first, so running it again repeats none"""

    def __init__(self) -> None:
        self._wrote: list[Change] = []
        self._touched: list[ItemRef] = []

    def made[C: Change](self, change: C) -> C:
        self._wrote.append(change)
        self._touched.extend(changed(change))
        return change

    @property
    def done(self) -> Done:
        return Done(touched=tuple(dict.fromkeys(self._touched)), wrote=tuple(self._wrote))

    def __enter__(self) -> Self:
        return self

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None, at: TracebackType | None) -> None:
        unsettled = isinstance(error, Unsettled)
        if isinstance(error, Unsettled) and error.ref is not None:
            self._touched.append(error.ref)
        if isinstance(error, Exception) and not isinstance(error, Partial) and (self._touched or unsettled):
            raise Partial(error, self.done) from error
