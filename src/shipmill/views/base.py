"""`View` (`docs/v2-architecture.md` section 2's output rule, spec 166 section 9, spec 169
section 2): what a person reads of a result type, and how its command exits, declared apart from
the data. The generic renderer `present` prints a result by its view knowing no field (P-1). A
declaration that names a field the result doesn't have, or leaves an outcome without an exit
code, is a TypeError at import. A result type with no view is a test failure"""

import dataclasses
import enum
import importlib
import typing
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from shipmill.ops.done import Done
from shipmill.ops.effect import Recorded
from shipmill.ops.result import Failure, Result, Unfinished

type Lines[T] = Callable[[T, tuple[str, ...]], list[str]]
"""A text exception: the result and the tree headings the reader asked for, to its text's lines,
each without its line end and unescaped"""


@dataclass(frozen=True)
class Exits:
    """The outcome field and the exit code of each of its values. The field's type is closed (an
    enum, a bool or a Literal), so a value left out is found at import"""

    field: str
    codes: Mapping[Any, int]


@dataclass(frozen=True)
class Rows:
    """The field that holds a list and the columns its text shows, one line per row"""

    field: str
    columns: tuple[str, ...]


@dataclass(frozen=True)
class View[T]:
    """What a person reads of a result type: `text`, the fields its text shows, one labelled line
    each in this order. Beside it a view may declare:

    - `exception`: the text's lines themselves (the graph's trees), reading the fields `text` names
    - `exits`: the exit code of each outcome, 0 when none is declared
    - `bare`: the one field printed as it is, a shell value or a document, unless `--json` is given
    - `stream`: the command returns results one after another: a JSON line each off a terminal, a
      text line each on one, or the lines of its `exception`
    - `rows`: a list printed one line per row, after `text`'s lines
    - `record`: the field `--json` prints alone, as it is and indented, with no `ok` or `command` beside
      it. Without `--json` the lines of the `exception` are printed, on a terminal or off one, unescaped.
      For a command whose output a log keeps, such as `gate` (spec 173, choice 8)
    - `passed`: the field with the exit code of a program whose output already went out as the
      command's own, so nothing is printed"""

    model: type[T]
    text: tuple[str, ...] = ()
    exception: Lines[T] | None = None
    exits: Exits | None = None
    bare: str | None = None
    stream: bool = False
    rows: Rows | None = None
    passed: str | None = None
    record: str | None = None

    def __post_init__(self) -> None:
        if not dataclasses.is_dataclass(self.model):
            raise TypeError(f"a view's model is a dataclass of fields, not {self.model!r}")
        forms = [name for name in ("exception", "bare", "rows", "passed") if getattr(self, name) is not None]
        forms += ["stream"] if self.stream and self.exception is None else []
        if len(forms) > 1:
            raise TypeError(f"{self._name}'s view declares one text form, not {forms}")
        if self.bare is not None and self.text:
            raise TypeError(f"{self._name}'s view prints {self.bare} bare, so it names no text beside it")
        if self.passed is not None and (self.text or self.exits is not None):
            raise TypeError(f"{self._name}'s view passes {self.passed} on, so it names no text or exits beside it")
        needed = self.bare is None and self.rows is None and self.passed is None
        if (needed and not self.text) or len(set(self.text)) != len(self.text):
            raise TypeError(f"{self._name}'s view names each field its text shows once, not {self.text!r}")
        self._known(self.model, self.text, "view")
        if self.record is not None:
            if self.exception is None or self.stream:
                raise TypeError(
                    f"{self._name}'s view prints {self.record} for --json, so its text is an exception's lines"
                )
            self._known(self.model, (self.record,), "record")
        if self.bare is not None:
            self._known(self.model, (self.bare,), "bare")
        if self.passed is not None:
            self._known(self.model, (self.passed,), "passed")
            if typing.get_type_hints(self.model)[self.passed] is not int:
                raise TypeError(f"{self._name}.{self.passed} is no int, so it is no exit code")
        if self.rows is not None:
            self._check_rows(self.rows)
        if self.exits is not None:
            self._check_exits(self.exits)

    @property
    def _name(self) -> str:
        return self.model.__name__

    def _known(self, model: type, named: tuple[str, ...], what: str) -> None:
        fields = [f.name for f in dataclasses.fields(model)]
        unknown = [name for name in named if name not in fields]
        if unknown:
            raise TypeError(f"{self._name}'s {what} names {unknown}, which are none of its fields {fields}")

    def _check_rows(self, rows: Rows) -> None:
        self._known(self.model, (rows.field,), "rows")
        if rows.field in self.text:
            raise TypeError(f"{self._name}'s view shows {rows.field} as rows, so its text doesn't name it too")
        if not rows.columns or len(set(rows.columns)) != len(rows.columns):
            raise TypeError(f"{self._name}'s rows name each column once, not {rows.columns!r}")
        held = typing.get_type_hints(self.model)[rows.field]
        row = next(iter(typing.get_args(held)), None)
        listed = typing.get_origin(held) in (tuple, list)
        if not listed or not isinstance(row, type) or not dataclasses.is_dataclass(row):
            raise TypeError(f"{self._name}.{rows.field} holds {held!r}, not a list of one dataclass's rows")
        self._known(row, rows.columns, "rows")

    def _check_exits(self, exits: Exits) -> None:
        self._known(self.model, (exits.field,), "exits")
        values = outcomes(typing.get_type_hints(self.model)[exits.field])
        if values is None:
            raise TypeError(f"{self._name}.{exits.field} is no enum, bool or Literal, so its outcomes can't be listed")
        left_out = [value for value in values if value not in exits.codes]
        other = [value for value in exits.codes if value not in values]
        if left_out or other:
            raise TypeError(
                f"{self._name}'s exits give each value of {exits.field} its code: left out {left_out}, unknown {other}"
            )
        bad = {value: code for value, code in exits.codes.items() if type(code) is not int or not 0 <= code <= 255}
        if bad:
            raise TypeError(f"{self._name}'s exit codes are whole numbers from 0 to 255, not {bad}")

    def exit_code(self, answer: T) -> int:
        """The exit code the answer passes on, or its outcome declares; 0 when the view declares none"""
        if self.passed is not None:
            return int(getattr(answer, self.passed))
        return 0 if self.exits is None else self.exits.codes[getattr(answer, self.exits.field)]

    @staticmethod
    def of(answer: object) -> View[Any]:
        """The view of answer's own type: a base type's from here, any other's from the module of
        the command or operation that declares the type; a TypeError naming the type when it has none"""
        kind = type(answer)
        found = {view.model: view for view in (*BASE, *_declared(kind))}.get(kind)
        if found is None:
            raise TypeError(f"a {kind.__name__} has no view: views/ declares one per result type")
        return found


def outcomes(held: object) -> tuple[object, ...] | None:
    """Every value of a closed type: an enum's members, a bool's two, a Literal's; None for a type
    whose values can't be listed"""
    if isinstance(held, type) and issubclass(held, enum.Enum):
        return tuple(held)
    if held is bool:
        return (True, False)
    if typing.get_origin(held) is typing.Literal:
        return typing.get_args(held)
    return None


def refused_lines(refused: Iterable[Mapping[str, str]]) -> list[str]:
    """A line per key a config's read dropped, as `RefusedKey.record` gives it; a removed key has no why"""
    return [f"refused: {key['key']} {key.get('why', 'was removed')}; {key['fix']}" for key in refused]


HOMES = ("shipmill.commands.", "shipmill.ops.")


def _declared(kind: type) -> tuple[View[Any], ...]:
    """The views of the command or the operation whose module kind is declared in, loaded now; none
    for another type"""
    home = next((home for home in HOMES if kind.__module__.startswith(home)), None)
    if home is None:
        return ()
    module = f"shipmill.views.{kind.__module__.removeprefix(home)}"
    try:
        views: tuple[View[Any], ...] = importlib.import_module(module).VIEWS
    except ModuleNotFoundError as exc:
        if exc.name != module:
            raise
        return ()
    return views


RESULT = View(Result, text=("command",))
"""v2's base result (O-1): its command"""

FAILURE = View(Failure, text=("command", "refusals"))
"""A command that was refused or failed: its command and each refusal"""

DONE = View(Done, text=("touched", "wrote"))
"""An operation's result (O-3): what it wrote on and its writes"""

UNFINISHED = View(Unfinished, text=("command", "refusals", "written"))
"""A command that failed after a write: each refusal, and the URLs of what it wrote"""


def _recorded(answer: Recorded, asked: tuple[str, ...]) -> list[str]:
    if answer.dry_run:
        return [line for text in answer.lines for line in text.split("\n")]
    return [f"already posted: {answer.comment}" if answer.already else str(answer.comment)]


RECORDED = View(Recorded, text=("item", "comment", "dry_run", "label_removed", "already", "lines"), exception=_recorded)
"""An operation whose text is one comment: the comment's URL, or on a dry run what it would write"""

BASE: tuple[View[Any], ...] = (RESULT, FAILURE, UNFINISHED, DONE, RECORDED)
