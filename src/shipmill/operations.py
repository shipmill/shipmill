"""Spec 143: what every domain operation shares. An operation checks every rule before any
write and returns a `Done`, or raises `Refused` naming each rule that failed with its stable
`Code`. The CLI renders either as text or, with `--json`, as one JSON object (`as_json`); the
gate and later adapters call the operations in process. Nothing here knows one family of
operations: each lives in its own module of `ops/`.

Spec 158 (S-158-23): every `Done` names the items its operation wrote on (`touched`), and each
adapter that runs an operation hands the `Done` to `settle`, which drops those items' rows from
the item cache through `model.ItemSource.forget`; no operation deletes a row itself. Section 11
(D-217): a `Done` names its writes too (`wrote`), which `settle` applies to the cache first, so a
row and the kept listing follow the write and only what no change updated is dropped

Spec 166 section 5: the base types, `Code`, `Refusal`, `Refused`, `Done`'s writes and the
helpers that raise refusals, live in `shipmill.ops`; this module imports each back under its old
name, so its importers keep working, and `Done` here is a subclass of `ops.Done` that keeps the
old fields until each operation's result type declares its own in 4.2 (O-3)"""

import json
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.change import Change
from shipmill.domain.items.source import ItemWrites
from shipmill.domain.reference import ItemRef
from shipmill.ops import Code as Code
from shipmill.ops import Next as Next
from shipmill.ops import Refusal as Refusal
from shipmill.ops import Refused as Refused
from shipmill.ops import checked as checked
from shipmill.ops import collect as collect
from shipmill.ops import refuse as refuse
from shipmill.ops.done import Done as OpsDone


@dataclass(frozen=True, slots=True)
class Done(OpsDone):
    """An operation's result in the old tree: the comment it wrote (None on a dry run), whether
    needs-decision came off, on a dry run the lines it would write, and the keys one operation
    adds, such as progress's `created` and wait's `link` (spec 147), over `ops.Done`'s touched and
    wrote, which stay out of the JSON object. A dry run writes nothing, so it touches nothing and
    names no change"""

    comment: str | None
    dry_run: bool
    label_removed: bool
    lines: tuple[str, ...] = ()
    extra: tuple[tuple[str, object], ...] = ()

    def __post_init__(self) -> None:
        OpsDone.__post_init__(self)
        if self.dry_run and self.touched:
            raise ShipmillError(f"a dry run writes nothing, so it touches nothing, not {self.touched!r}")
        if self.dry_run and self.wrote:
            raise ShipmillError(f"a dry run writes nothing, so it names no change, not {self.wrote!r}")

    def as_dict(self) -> dict[str, object]:
        result: dict[str, object] = {
            "comment": self.comment,
            "dry_run": self.dry_run,
            "label_removed": self.label_removed,
            **dict(self.extra),
        }
        if self.dry_run:
            result["lines"] = list(self.lines)
        return result


def settle(done: Done, items: ItemWrites) -> Done:
    """S-158-7, S-158-23, spec 158 section 11: the shared path after an operation's writes: apply
    the changes it names to the items' rows and the kept listing (`model.ItemWrites.apply`), then
    drop the rows of the items it wrote on that no change updated, so the next reader reads them
    from GitHub. Every adapter runs it on every `Done` it gets; it reads nothing. The `Done`, as it
    was"""
    updated = items.apply(done.wrote) if done.wrote else frozenset()
    rest = tuple(ref for ref in done.touched if ref not in updated)
    if rest:
        items.forget(rest)
    return done


class Written(ShipmillError):
    """A step after the relay failed: the comment is on the item, so a retry must not write it
    again; --json names it as `written` beside the FAILED refusal. touched names the items it
    wrote on, as `Done.touched` would have, and wrote the writes it made, as `Done.wrote` would
    have, so the adapter settles them all the same (#2934)"""

    def __init__(
        self, message: str, comment: str, *, touched: tuple[ItemRef, ...], wrote: tuple[Change, ...] = ()
    ) -> None:
        super().__init__(message)
        if not touched or not all(isinstance(ref, ItemRef) for ref in touched):
            raise ShipmillError(f"a write names the items it touched, not {touched!r}")
        self.comment = comment
        self.touched = touched
        self.wrote = checked(wrote, "Written.wrote")  # spec 158 section 11: the writes before the failure


def failure(error: ShipmillError) -> Refused:
    """A failure that is no rule's, such as a GitHub read that failed, as the refusal FAILED
    (S-143-5); a Refused as it is"""
    if isinstance(error, Refused):
        return error
    return Refused([Refusal(Code.FAILED, str(error), None, Next.YOU)])


def as_json(operation: str, item: str, outcome: Done | ShipmillError, written: str | None = None) -> str:
    """The one JSON object every operation's --json prints (S-143-2, S-143-3). written, or a
    Written outcome's comment, is the relay a failure after it left on the item: the object then
    carries `written`, its URL, so a caller doesn't post the relay again"""
    if isinstance(outcome, Done):
        return json.dumps({"ok": True, "operation": operation, "item": item, "result": outcome.as_dict()})
    refused = failure(outcome)
    found: dict[str, object] = {
        "ok": False,
        "operation": operation,
        "item": item,
        "refusals": [r.as_dict() for r in refused.refusals],
    }
    comment = outcome.comment if isinstance(outcome, Written) else written
    if comment is not None:
        found["written"] = comment
    return json.dumps(found)
