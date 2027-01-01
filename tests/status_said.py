"""What `shipmill status` says over given facts, for the tests of single rules: the text its view prints, every item
listed, and the machinery's problems and the maintainer's steps in words"""

import jsonschema

from shipmill.commands.status import Status
from shipmill.domain.gate import status_schema
from shipmill.domain.gate.status_report import Report
from shipmill.ops.status_report import Facts, report
from shipmill.present.render import json_of
from shipmill.views.base import View

SCHEMA = status_schema.schema()
CHECK = jsonschema.Draft202012Validator(SCHEMA)


def valid(answer: object) -> None:
    """S-009-40: answer, as `--json` prints it, validates against the schema `--schema` prints"""
    CHECK.validate(answer)


def text_of(found: Report) -> list[str]:
    answer = Status.of(found, None)
    exception = View.of(answer).exception
    assert exception is not None
    return exception(answer, ())


def lines(found: Facts) -> list[str]:
    """The answer's text, its JSON checked against the schema at each kind of limit"""
    whole = report(found)
    for limit in (0, 1, None):
        valid(json_of(Status.of(whole, limit)))
    return text_of(whole)


def problems(found: Report) -> list[str]:
    return [one.what for one in found.machinery.problems]


def notices(found: Report) -> list[str]:
    return [one.what for one in found.machinery.notices]


def steps(found: Report) -> list[tuple[str, str, str]]:
    """Each step of the maintainer's: its kind, the item or what it is about, and how to take it"""
    return [(s.action.value, str(s.ref or s.title), s.step) for s in found.waits_on_you.items]
