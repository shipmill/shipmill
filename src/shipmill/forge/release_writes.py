"""The writes of `propose`, `close-proposal`, `close-milestone` and `operate`, each by the workflow's own token
(`forge.workflow_writer`). A body or a comment ends with the agent marker, and one over GitHub's limit is cut
to fit, linking the changelog (#499)"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import label_registry
from shipmill.domain.items.label import LabelName
from shipmill.domain.marks.agent_marker import BODY_LIMIT, marked
from shipmill.domain.marks.agent_marker import ROOM as MARKER_ROOM
from shipmill.domain.release.cut_text import fit
from shipmill.domain.release.milestone_writes import close_milestone_args, set_milestone_args
from shipmill.forge.release_reads import ReleaseReads
from shipmill.forge.workflow_writer import WorkflowWriter

NEWEST = 500
"""The open issues read for a proposal opened before its label"""


class Calls(Protocol):
    """gh's reads and writes, a failure of either refused: `WorkflowWriter`, or in a dry run reads alone"""

    def read(self, *args: str) -> str: ...

    def write(self, args: Sequence[str], stdin: str | None = None) -> str: ...


@dataclass(frozen=True, slots=True)
class FiledIssue:
    """An open issue as gh lists it, an App's login as `app/<slug>`"""

    number: int
    title: str
    body: str
    author: str | None


def parse_filed(text: str) -> list[FiledIssue]:
    """`gh issue list --json number,title,body,author`'s output"""
    found = []
    for issue in json.loads(text):
        author = issue.get("author")  # null for a deleted account
        login = author.get("login") if isinstance(author, dict) else None
        found.append(FiledIssue(int(issue["number"]), str(issue["title"]), str(issue["body"]), login))
    return found


class ProposalGh:
    """The issues of `ops.release_proposal`. changelog is the policy's path of it, which a cut body links"""

    def __init__(self, writer: Calls, changelog: str) -> None:
        self._writer = writer
        self._changelog = changelog
        self._reads = ReleaseReads(writer.read)

    def open_labelled_issues(self, label: str, limit: int = 100) -> list[FiledIssue]:
        return self._listed("--label", label, "--limit", str(limit))

    def newest_issues(self) -> list[FiledIssue]:
        return self._listed("--limit", str(NEWEST))

    def _listed(self, *args: str) -> list[FiledIssue]:
        return parse_filed(
            self._writer.read("issue", "list", "--state", "open", "--json", "number,title,body,author", *args)
        )

    def app_id(self, slug: str) -> int:
        return self._reads.app_id(slug)

    def _sent(self, body: str) -> str:
        if len(body) > BODY_LIMIT - MARKER_ROOM:
            url = self._writer.read("repo", "view", "--json", "url", "--jq", ".url").strip()
            if not url.startswith("https://"):
                raise ShipmillError(f"gh repo view printed no repository URL: {url!r}")
            body = fit(body, BODY_LIMIT, f"{url}/blob/HEAD/{self._changelog}", MARKER_ROOM)
        return marked(body)

    def _create_labels(self, labels: Sequence[str]) -> None:
        """Create each label the repository lacks, as `gh issue create --label` won't"""
        if not labels:
            return
        for label in labels:
            if LabelName(label) not in self._labels():
                try:
                    self._writer.write(
                        ["label", "create", label, "--description", label_registry.created_description(label)]
                    )
                except ShipmillError:
                    if LabelName(label) not in self._labels():  # else another run made it meanwhile
                        raise

    def _labels(self) -> set[LabelName]:
        listed = json.loads(self._writer.read("label", "list", "--json", "name", "--limit", "1000"))
        return {LabelName(str(label["name"])) for label in listed}

    def create_issue(self, title: str, body: str, labels: Sequence[str] = ()) -> int:
        self._create_labels(labels)
        named = [a for label in labels for a in ("-f", f"labels[]={label}")]
        args = ["api", "repos/{owner}/{repo}/issues", "-f", f"title={title}", "-F", "body=@-", *named]
        answer = json.loads(self._writer.write(args, self._sent(body)))
        number = answer.get("number") if isinstance(answer, dict) else None
        if type(number) is not int or number < 1:
            raise ShipmillError("gh api repos/{owner}/{repo}/issues answered no issue number")
        return number

    def update_issue(self, number: int, title: str, body: str, labels: Sequence[str] = ()) -> None:
        self._create_labels(labels)
        named = [a for label in labels for a in ("--add-label", label)]
        args = ["issue", "edit", str(number), "--title", title, "--body-file", "-", *named]
        self._writer.write(args, self._sent(body))

    def close_issue(self, number: int, comment: str) -> None:
        """Comment, then close, as `gh issue close --comment` does"""
        route = f"repos/{{owner}}/{{repo}}/issues/{number}"
        self._writer.write(["api", f"{route}/comments", "-F", "body=@-"], self._sent(comment))
        self._writer.write(["api", "-X", "PATCH", route, "-f", "state=closed"])


class MilestoneGh(ReleaseReads):
    """The milestones of `ops.milestone_close`"""

    def __init__(self, writer: WorkflowWriter) -> None:
        super().__init__(writer.read)
        self._writer = writer

    def close_milestone(self, number: int) -> None:
        self._writer.write(close_milestone_args(number))

    def set_milestone(self, issue: int, milestone: int) -> None:
        self._writer.write(set_milestone_args(issue, milestone))
