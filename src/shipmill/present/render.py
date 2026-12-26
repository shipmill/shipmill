"""Spec 161, D-201, spec 166 section 9: the generic renderer. It knows no field of any result:
`json_of` serializes every field of a result, named as the result names it, nothing added,
dropped or renamed; the text is the result's view's fields, one labelled line per field from that
field's value alone, save a view declaring another text form (spec 169 section 2): an exception
(the graph's trees, P-3), whose lines it prints escaped, one bare value, a stream's one line per
result, or a list's rows. It imports only its own `Result` and `views.View` (P-2), and
no `re` (P-6).

It reads nothing: no GitHub, no cache, no clock (S-161-16). A command builds its result, picks
its format with `chosen` and prints `render`'s string.
"""

import dataclasses
import json
from collections.abc import Iterable, Mapping
from enum import Enum, StrEnum
from typing import Any

from shipmill.present.result import Result
from shipmill.views import View


class Format(StrEnum):
    """S-161-22: how a read command prints its answer"""

    JSON = "json"
    TEXT = "text"


def chosen(*, as_json: bool, as_text: bool, tty: bool, bare: bool = False) -> Format:
    """S-161-22: `--json` or `--text` when given, else JSON when stdout is not a terminal (an
    agent, a script, a pipe) and text when it is; a bare value is text unless `--json` is given
    (S-169-5). The CLI refuses the two flags together"""
    if as_json and as_text:
        raise ValueError("--json and --text are refused together")
    if as_json:
        return Format.JSON
    if as_text:
        return Format.TEXT
    return Format.TEXT if tty or bare else Format.JSON


def plain(value: object) -> object:
    """A field's value as JSON holds it: an enum its value, a moment or a date its ISO text, a
    value the model spells as text (its class defines `__str__`, as an item's ref) that text, any
    other dataclass its fields, a mapping an object, a sequence a list"""
    if isinstance(value, Enum):
        return plain(value.value)
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Mapping):  # before the dataclasses: one that is a mapping too prints its keys
        found = {key_of(k): plain(v) for k, v in value.items()}
        if len(found) != len(value):
            raise TypeError("an answer's mapping prints each key as its own text, so no two keys print as one")
        return found
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        if "__str__" in type(value).__dict__:
            return str(value)
        return {f.name: plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, (tuple, list)):
        return [plain(v) for v in value]
    isoformat = getattr(value, "isoformat", None)
    if callable(isoformat):
        return isoformat()
    raise TypeError(f"an answer's field holds a {type(value).__name__}, which has no JSON form")


def key_of(key: object) -> str:
    """S-162-2: a mapping's key as JSON holds it: text as it is, and a value the model spells as
    text (an item's ref, so a graph's `nodes` print keyed `owner/name#N`) that text; any other key
    is refused"""
    if isinstance(key, str):
        return key
    if dataclasses.is_dataclass(key) and not isinstance(key, type) and "__str__" in type(key).__dict__:
        return str(key)
    raise TypeError(f"an answer's mapping is keyed by text, or a value spelled as text, not a {type(key).__name__}")


def json_of(answer: object) -> dict[str, object]:
    """S-161-19: every field of the answer, in its order, named as the answer names it"""
    found = plain(answer)
    if not isinstance(found, dict) or "__str__" in type(answer).__dict__:
        raise TypeError(f"a {type(answer).__name__} is no answer: an answer is a dataclass of fields")
    return found


# a control character in a text an outsider wrote (a title, a reason) would start a new line or
# move the terminal's cursor, a bidirectional control would reorder what follows it on the line,
# a line or paragraph separator would break it and a zero-width character would hide in it: each
# prints escaped, as JSON escapes it (P-6: a `str.translate` table, no `re`)
SHORT = {"\n": "\\n", "\r": "\\r", "\t": "\\t"}
CONTROL: Mapping[int, str] = {
    code: SHORT.get(chr(code), f"\\u{code:04x}")
    for first, last in (
        (0x00, 0x1F),
        (0x7F, 0x9F),
        (0x061C, 0x061C),
        (0x200B, 0x200F),
        (0x2028, 0x202E),
        (0x2066, 0x2069),
        (0xFEFF, 0xFEFF),
    )
    for code in range(first, last + 1)
}


def escaped(text: str) -> str:
    """Text on one line: each control character as its JSON escape (`\\n`, `\\u001b`)"""
    return text.translate(CONTROL)


def shown(value: object) -> str:
    """One field's JSON value on a text line: text as it is, its control characters escaped;
    `none` for null or an empty list; a list of scalars joined by `, ` when no item holds a
    comma, so the list reads one way; anything else its compact JSON"""
    if value is None:
        return "none"
    if isinstance(value, str):
        return escaped(value)
    if isinstance(value, list) and all(v is None or isinstance(v, (str, int, float, bool)) for v in value):
        if not value:
            return "none"
        if not any(isinstance(v, str) and "," in v for v in value):
            return ", ".join(shown(v) for v in value)
    return json.dumps(value, separators=(", ", ": "))


def printed(lines: Iterable[str]) -> str:
    """A text exception's lines as the terminal prints them: each escaped, on its own line"""
    return "".join(f"{escaped(line)}\n" for line in lines)


def pair(record: Mapping[str, object], name: str) -> str:
    """`<field>: <value>`"""
    return f"{name}: {shown(record[name])}"


def one_line(record: Mapping[str, object], names: Iterable[str]) -> str:
    """A row, or a stream's result, on one line: each named field's pair, two spaces between"""
    return "  ".join(pair(record, name) for name in names) + "\n"


def bare_text(value: object) -> str:
    """A bare value as the shell or a file takes it: its text as it is, ending in a line end"""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise TypeError(f"a bare value is text or a number, not {value!r}")
    text = str(value)
    return text if text.endswith("\n") else f"{text}\n"


def rows_of(record: Mapping[str, object], name: str, columns: tuple[str, ...]) -> str:
    """A list field's text: one line per row with its columns, or `<field>: none`"""
    rows = record[name]
    if not isinstance(rows, list):
        raise TypeError(f"{name} is shown as rows and holds {rows!r}, not a list")
    return "".join(one_line(row, columns) for row in rows) if rows else f"{pair(record, name)}\n"


def labelled(answer: Result, asked: Iterable[str] = (), view: View[Any] | None = None) -> str:
    """The result's text by its view: one `<field>: <value>` line per field the view names, then
    its rows; or the lines of the view's text exception, asked naming the tree headings it prints
    even when empty; or its one bare value; or a stream's one line"""
    view = view or View.of(answer)
    if view.exception is not None:
        return printed(view.exception(answer, tuple(asked)))
    record = json_of(answer)
    if view.bare is not None:
        return bare_text(record[view.bare])
    if view.stream:
        return one_line(record, view.text)
    text = "".join(f"{pair(record, name)}\n" for name in view.text)
    return text if view.rows is None else text + rows_of(record, view.rows.field, view.rows.columns)


def render(answer: Result, how: Format, asked: Iterable[str] = (), view: View[Any] | None = None) -> str:
    """The result as the command prints it: its JSON on one line, or its text by its view (its
    type's own when none is given), asked naming the tree headings the graph's text prints even
    when empty. A view with a `record` has forms of its own: that field's JSON alone, indented, or
    its lines as they are"""
    if view is not None and view.record is not None and view.exception is not None:
        if how is Format.JSON:
            return json.dumps(plain(getattr(answer, view.record)), allow_nan=False, indent=2) + "\n"
        return "".join(f"{line}\n" for line in view.exception(answer, tuple(asked)))
    if how is Format.JSON:
        return json.dumps(json_of(answer), allow_nan=False) + "\n"
    return labelled(answer, asked, view)
