"""`domain.gate.revert_hub` on GitHub, through one `Writer`. A red head and a merge are read by the functions
`script base-red`'s `read` calls, so the two never disagree on one"""

import functools
import json
from collections.abc import Sequence
from typing import Any
from urllib.parse import quote

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.check_entries import CheckEntry
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.gate.red_base import Suspect, repairing
from shipmill.domain.gate.revert_hub import CompletedIssue, MergedPull, PlacedMerge, RedHead
from shipmill.domain.items.change import Reopened
from shipmill.domain.items.hub import Unsettled
from shipmill.domain.items.item_text import timestamp
from shipmill.domain.items.label import LabelName, Labels
from shipmill.domain.items.label_registry import look
from shipmill.domain.reference import ItemRef
from shipmill.forge.branch_gh import int_of, paged, str_of
from shipmill.forge.check_reads import head_checks
from shipmill.forge.item_hub import ItemHub
from shipmill.forge.merge_reads import History, Tags, candidate, open_items
from shipmill.forge.pull_hub import PullHub
from shipmill.forge.writer import Writer

LIMIT = 100
"""The newest first-parent commits a merge commit is looked for in"""
CLOSING = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      closingIssuesReferences(first: 100) {
        nodes { number state stateReason closedAt repository { nameWithOwner } }
      }
    }
  }
}
"""


class _Reads:
    """`forge.branch_gh.BranchReads` as the identity that writes"""

    def __init__(self, writer: Writer) -> None:
        self._writer = writer
        self.owner, _, self.name = writer.repo.partition("/")

    def text(self, args: list[str]) -> str:
        return self._writer.read("api", *(arg.replace("{owner}/{repo}", self._writer.repo) for arg in args))

    def json(self, args: list[str]) -> object:
        try:
            found: object = json.loads(self.text(args))
        except json.JSONDecodeError as error:
            raise ShipmillError(f"gh api {' '.join(args)[:200]} printed no JSON: {error}") from None
        return found

    def lines(self, path: str, jq: str) -> list[dict[str, Any]]:
        try:
            return [json.loads(line) for line in self.text(paged(path, jq)).splitlines() if line.strip()]
        except json.JSONDecodeError as error:
            raise ShipmillError(f"gh api {path} printed no JSON: {error}") from None


class RevertHub(ItemHub, PullHub):
    def __init__(self, writer: Writer) -> None:
        ItemHub.__init__(self, writer)
        self._reads = _Reads(writer)
        self._tags = Tags(self._reads)
        self._history = functools.cache(lambda head: History(self._reads, head, LIMIT))

    def red_head(self, branch: str) -> RedHead:
        try:
            found = head_checks(branch, self._reads.text)
        except (GateError, json.JSONDecodeError) as error:
            raise ShipmillError(f"the checks of {branch}'s head can't be read: {error}") from None
        return RedHead(found.sha, tuple(entry for entry in found.entries if entry.red))

    def repairing(self, failed: Sequence[CheckEntry]) -> tuple[int, ...]:
        return repairing(open_items(self._reads), failed)

    def merged_pull(self, number: int) -> MergedPull:
        what = f"pull request #{number}"
        found = self._reads.json([f"repos/{{owner}}/{{repo}}/pulls/{number}"])
        base = str_of(found.get("base") if isinstance(found, dict) else None, "ref", f"{what}'s base")
        assert isinstance(found, dict)  # `str_of` refused anything else
        title, body, commit = str_of(found, "title", what), found.get("body"), found.get("merge_commit_sha")
        merged = bool(found.get("merged_at"))
        return MergedPull(number, title, str(body or ""), merged, base, str(commit) if commit else None)

    def placed(self, head: str, commit: str) -> PlacedMerge | None:
        history = self._history(head)
        index = next((i for i in range(LIMIT) if history.at(i) in (commit, None)), None)
        if index is None or history.at(index) != commit:
            return None
        try:
            return PlacedMerge(index, candidate(self._reads, Suspect(index, commit), self.bot(), self._tags, history))
        except GateError as error:
            raise ShipmillError(str(error)) from None

    def completed_issues(self, number: int) -> tuple[CompletedIssue, ...]:
        data = self._writer.graphql(CLOSING, {"owner": self._reads.owner, "name": self._reads.name, "number": number})
        nodes: object = data
        for key in ("data", "repository", "pullRequest", "closingIssuesReferences", "nodes"):
            nodes = nodes.get(key) if isinstance(nodes, dict) else None
        if not isinstance(nodes, list):
            raise ShipmillError(f"the issues #{number} closes can't be read: {str(data)[:200]}")
        what = f"a closing reference of #{number}"
        return tuple(
            CompletedIssue(int_of(node, "number", what), timestamp(str_of(node, "closedAt", what)))
            for node in nodes
            if (node["state"], node["stateReason"]) == ("CLOSED", "COMPLETED")
            and str_of(node["repository"], "nameWithOwner", what).lower() == self.repo.lower()
        )

    def closed_pull_of(self, head: str) -> str | None:
        named = f"{self._reads.owner}:{quote(head, safe='')}"
        found = self._reads.json([f"repos/{{owner}}/{{repo}}/pulls?state=closed&head={named}"])
        if not isinstance(found, list):
            raise ShipmillError(f"the closed pull requests of {head} are not a list: {str(found)[:200]}")
        return str_of(found[0], "html_url", "a pull request") if found else None

    def ensure_label(self, name: str) -> None:
        every = self._reads.lines("repos/{owner}/{repo}/labels?per_page=100", ".[]")
        if LabelName(name) in Labels.of(str_of(label, "name", "a label") for label in every):
            return
        color, about = look(name)
        self._writer.write(None, ["label", "create", name, "-R", self.repo, "--color", color, "--description", about])

    def reopen(self, ref: ItemRef) -> Reopened:
        route = f"repos/{ref.repo}/issues/{ref.number}"
        out = self._writer.write(ref, ["api", "-X", "PATCH", route, "--input", "-"], json.dumps({"state": "open"}))
        try:
            state = str_of(json.loads(out), "state", str(ref))
        except (json.JSONDecodeError, ShipmillError) as error:
            raise Unsettled(ref, f"the reopening of {ref} went through, but {error}", landed=True) from error
        if state != "open":
            raise ShipmillError(f"GitHub answered that {ref} is {state}, not open")
        return Reopened(ref)
