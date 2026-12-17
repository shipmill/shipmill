"""Spec 161, D-201: the one renderer of the read commands' answers (`items show N`'s, D-205). It
is generic and knows no field: `json_of` serializes every field of an answer, named as the answer
names it, nothing added, dropped or renamed; `text_of` prints one labelled line for each field a
`views.View` names, from that field's value alone, and every field under `-v`. So no text line
exists without a JSON field behind it.

It reads nothing: no GitHub, no cache, no clock (S-161-16). A command builds its answer, picks
its format with `chosen` and prints `render`'s string.
"""

import dataclasses
import json
import re
from collections.abc import Mapping
from enum import Enum, StrEnum

from shipmill.views import View, fields_of


class Format(StrEnum):
    """S-161-22: how a read command prints its answer"""

    JSON = "json"
    TEXT = "text"


def chosen(*, as_json: bool, as_text: bool, tty: bool) -> Format:
    """S-161-22: `--json` or `--text` when given, else JSON when stdout is not a terminal (an
    agent, a script, a pipe) and text when it is. The CLI refuses the two flags together"""
    if as_json and as_text:
        raise ValueError("--json and --text are refused together")
    if as_json:
        return Format.JSON
    if as_text:
        return Format.TEXT
    return Format.TEXT if tty else Format.JSON


def plain(value: object) -> object:
    """A field's value as JSON holds it: an enum its value, a moment or a date its ISO text, a
    value the model spells as text (its class defines `__str__`, as an item's ref) that text, any
    other dataclass its fields, a mapping an object, a sequence a list"""
    if isinstance(value, Enum):
        return plain(value.value)
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        if "__str__" in type(value).__dict__:
            return str(value)
        return {f.name: plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, Mapping):
        if not all(isinstance(k, str) for k in value):
            raise TypeError("an answer's mapping is keyed by text alone, so no two keys print as one")
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [plain(v) for v in value]
    isoformat = getattr(value, "isoformat", None)
    if callable(isoformat):
        return isoformat()
    raise TypeError(f"an answer's field holds a {type(value).__name__}, which has no JSON form")


def json_of(answer: object) -> dict[str, object]:
    """S-161-19: every field of the answer, in its order, named as the answer names it"""
    found = plain(answer)
    if not isinstance(found, dict) or "__str__" in type(answer).__dict__:
        raise TypeError(f"a {type(answer).__name__} is no answer: an answer is a dataclass of fields")
    return found


# a control character in a text an outsider wrote (a title, a reason) would start a new line or
# move the terminal's cursor, a bidirectional control would reorder what follows it on the line,
# a line or paragraph separator would break it and a zero-width character would hide in it: each
# prints escaped, as JSON escapes it
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u061c\u200b-\u200f\u2028-\u202e\u2066-\u2069\ufeff]")
SHORT = {"\n": "\\n", "\r": "\\r", "\t": "\\t"}


def escaped(text: str) -> str:
    """Text on one line: each control character as its JSON escape (`\\n`, `\\u001b`)"""
    return CONTROL.sub(lambda m: SHORT.get(m.group(), f"\\u{ord(m.group()):04x}"), text)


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


def text_of(answer: object, view: View, *, verbose: bool = False) -> str:
    """S-161-21: one `<field>: <value>` line for each field the View's text names, in that order,
    every field of the answer under verbose"""
    if type(answer) is not view.answer:
        raise TypeError(f"the View of {view.answer.__name__} can't print a {type(answer).__name__}")
    names = fields_of(view.answer) if verbose else view.text
    return "".join(f"{name}: {shown(plain(getattr(answer, name)))}\n" for name in names)


def render(answer: object, view: View, how: Format, *, verbose: bool = False) -> str:
    """The answer as the command prints it: its JSON on one line, or its text by its View"""
    if how is Format.JSON:
        return json.dumps(json_of(answer), allow_nan=False) + "\n"
    return text_of(answer, view, verbose=verbose)
