"""A repository's issues with a label, open and closed, read in one gh call"""

import datetime as dt
import json

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.label import Labels
from shipmill.domain.items.labelled_issue import LabelledIssue


def labelled_command(label: str) -> tuple[str, ...]:
    """gh's arguments that list the issues with the label, open and closed, the newest 100"""
    fields = "number,title,body,state,closedAt,labels"
    return ("issue", "list", "--label", label, "--state", "all", "--json", fields, "--limit", "100")


def parse_labelled(text: str) -> list[LabelledIssue]:
    """labelled_command's output, newest first"""
    found = json.loads(text)
    issues = [
        LabelledIssue(
            int(i["number"]),
            i["title"],
            i["body"],
            None if i["state"] == "OPEN" else _time(i["closedAt"]),
            Labels.of(str(label["name"]) for label in i["labels"]),
        )
        for i in found
    ]
    return sorted(issues, key=lambda i: i.number, reverse=True)


def _time(text: str) -> dt.datetime:
    when = dt.datetime.fromisoformat(text)
    if when.tzinfo is None:
        raise ShipmillError(f"GitHub sent a time without a zone: {text!r}")
    return when
