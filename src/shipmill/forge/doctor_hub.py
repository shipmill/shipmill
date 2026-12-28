"""What `doctor` reads of the repository on GitHub, through the person's own gh: the open issues of a label, the
repository's labels, the open items that carry one and the merge methods its settings allow. Every call is a read"""

import json
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.labelled_issue import LabelledIssue
from shipmill.domain.items.repo_labels import LabelledItems, RepoLabel
from shipmill.forge.labelled_issues import labelled_command, parse_labelled
from shipmill.forge.merge_settings import MergeMethods
from shipmill.forge.release_writes import parse_filed
from shipmill.forge.repo_gh import RepoGh

OPEN_LIMIT = 100  # open issues read per label
LABELLED_LIMIT = 10  # the open items a labelled search reads, as doctor names them (spec 128)


def parse_repo_labels(listed: str) -> tuple[RepoLabel, ...]:
    """The labels a paginated `gh api .../labels --jq '.[] | {name, description}'` printed,
    one JSON object a line; a line that isn't one fails"""
    labels = []
    for line in listed.splitlines():
        if not line.strip():
            continue
        found = json.loads(line)
        name = found.get("name") if isinstance(found, dict) else None
        description = found.get("description") if isinstance(found, dict) else None
        if not isinstance(name, str) or not isinstance(description, str | None):
            raise ShipmillError(f"gh api of the repository's labels printed no named label: {line[:300]}")
        labels.append(RepoLabel(name, description or ""))
    return tuple(labels)


def parse_labelled_items(found: Any, label: str) -> LabelledItems:
    """The open items a search for the label answered; an incomplete answer, or one without
    a count and numbered items, fails"""
    if not isinstance(found, dict) or not isinstance(found.get("total_count"), int):
        raise ShipmillError(f"gh api search/issues for the {label} label gave no count: {str(found)[:300]}")
    if found.get("incomplete_results") is not False:
        raise ShipmillError(f"gh api search/issues for the {label} label gave an incomplete answer")
    items = found.get("items")
    if not isinstance(items, list) or not all(isinstance(i, dict) and isinstance(i.get("number"), int) for i in items):
        raise ShipmillError(f"gh api search/issues for the {label} label gave no numbered items: {str(items)[:300]}")
    return LabelledItems(tuple(int(i["number"]) for i in items), int(found["total_count"]))


class DoctorHub:
    """The reads, each one call unless its docstring says more"""

    def __init__(self, gh: RepoGh) -> None:
        self._gh = gh

    def _json(self, *args: str) -> Any:
        text = self._gh.read(*args)
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            raise ShipmillError(f"gh {' '.join(args[:3])} printed no JSON: {text.strip()[:200]!r}") from None

    def open_issues(self, label: str) -> list[str]:
        """'#N title' for each open issue with the label"""
        return self._gh.open_issues(label)

    def open_labelled_issues(self, label: str) -> list[LabelledIssue]:
        """The open issues with the label, newest first (the newest OPEN_LIMIT)"""
        listed = self._gh.read(
            "issue", "list", "--label", label, "--state", "open", "--json", "number,title,body,author",
            "--limit", str(OPEN_LIMIT),
        )  # fmt: skip
        issues = [LabelledIssue(i.number, i.title, i.body, author=i.author) for i in parse_filed(listed)]
        return sorted(issues, key=lambda i: i.number, reverse=True)

    def labelled_issues(self, label: str) -> list[LabelledIssue]:
        """The issues with the label, open and closed, newest first (the newest 100)"""
        return parse_labelled(self._gh.read(*labelled_command(label)))

    def label_names(self) -> frozenset[str]:
        """The names of the repository's labels (the first 1000)"""
        return frozenset(
            str(label["name"]) for label in self._json("label", "list", "--json", "name", "--limit", "1000")
        )

    def described_labels(self) -> tuple[RepoLabel, ...]:
        """Every label of the repository with its description, across the listing's pages (spec 128)"""
        where = "repos/{owner}/{repo}/labels?per_page=100"
        return parse_repo_labels(self._gh.read("api", "--paginate", where, "--jq", ".[] | {name, description}"))

    def open_labelled(self, label: str) -> LabelledItems:
        """The open issues and pull requests carrying the label: the first LABELLED_LIMIT
        numbers and the count of all, in one search (spec 128)"""
        query = "repo:{owner}/{repo} is:open label:" + json.dumps(label, ensure_ascii=False)
        found = self._json("api", "-X", "GET", "search/issues", "-F", f"q={query}", "-F", f"per_page={LABELLED_LIMIT}")
        return parse_labelled_items(found, label)

    def merge_methods(self) -> MergeMethods:
        """The merge methods the repository's settings allow (spec 072)"""
        return MergeMethods.parse(self._json("api", "-X", "GET", "repos/{owner}/{repo}"))
