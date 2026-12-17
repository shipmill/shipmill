"""Spec 161, D-201: the one renderer of the read commands' answers. It is generic and knows no
field: `json_of` serializes every field of an answer, named as the answer names it, nothing
added, dropped or renamed; `text_of` prints one labelled line for each field a `views.View` names,
from that field's value alone, and every field under `-v`. So no text line exists without a JSON
field behind it.

It reads nothing: no GitHub, no cache, no clock (S-161-16). A command builds its answer, picks
its format with `chosen` and prints `render`'s string.
"""

import dataclasses
import json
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
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (tuple, list, frozenset)):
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


def shown(value: object) -> str:
    """One field's JSON value on a text line: text as it is, `none` for null or an empty list, a
    list of scalars joined by commas, anything else its compact JSON"""
    if value is None:
        return "none"
    if isinstance(value, str):
        return value
    if isinstance(value, list) and all(v is None or isinstance(v, (str, int, float, bool)) for v in value):
        return ", ".join(shown(v) for v in value) if value else "none"
    return json.dumps(value, separators=(", ", ": "))


def text_of(answer: object, view: View, *, verbose: bool = False) -> str:
    """S-161-21: one `<field>: <value>` line for each field the View's text names, in that order,
    every field of the answer under verbose; a listing's answers after its own lines, grouped
    under the View's group field, each by its own View"""
    if type(answer) is not view.answer:
        raise TypeError(f"the View of {view.answer.__name__} can't print a {type(answer).__name__}")
    names = fields_of(view.answer) if verbose else view.text
    lines = [f"{name}: {shown(plain(getattr(answer, name)))}" for name in names if name != view.items]
    if view.items is None or view.each is None:
        return "".join(f"{line}\n" for line in lines)
    listed = getattr(answer, view.items)
    groups: dict[str, list[object]] = {}
    for each in listed:
        key = "" if view.group is None else shown(plain(getattr(each, view.group)))
        groups.setdefault(key, []).append(each)
    for key, members in groups.items():
        indent = "" if view.group is None else "  "
        if view.group is not None:
            lines.append(f"{view.group}: {key}")
        for each in members:
            first, *rest = text_of(each, view.each, verbose=verbose).splitlines()
            lines.append(f"{indent}- {first}")
            lines.extend(f"{indent}  {line}" for line in rest)
    return "".join(f"{line}\n" for line in lines)


def render(answer: object, view: View, how: Format, *, verbose: bool = False) -> str:
    """The answer as the command prints it: its JSON on one line, or its text by its View"""
    if how is Format.JSON:
        return json.dumps(json_of(answer)) + "\n"
    return text_of(answer, view, verbose=verbose)
