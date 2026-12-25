"""A pull request's reviews on GitHub (`domain.items.review_hub`), every call through one `Writer`"""

import json
from collections.abc import Sequence
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.change import Reviewed
from shipmill.domain.items.hub import Unsettled
from shipmill.domain.items.review_hub import PullReview, PushedCommit
from shipmill.domain.reference import ItemRef
from shipmill.forge.item_hub import ItemHub
from shipmill.forge.writer import Writer

COMMITS = ".[] | {sha: .sha, message: .commit.message}"
REVIEWS = '.[] | {login: (.user.login // "ghost"), commit: (.commit_id // ""), body: (.body // ""), url: .html_url}'


class ReviewHub:
    def __init__(self, writer: Writer) -> None:
        self._writer = writer
        self.bot = ItemHub(writer).bot

    @property
    def repo(self) -> str:
        return self._writer.repo

    def vet(self, body: str) -> None:
        self._writer.sent(body)

    def head(self, number: int) -> str:
        route = f"repos/{self.repo}/pulls/{number}"
        try:
            sha = json.loads(self._writer.read("api", route))["head"]["sha"]
        except json.JSONDecodeError, KeyError, TypeError:
            sha = None
        if not isinstance(sha, str):
            raise ShipmillError(f"gh api {route} answered no pull request's head")
        return sha

    def commits(self, number: int) -> Sequence[PushedCommit]:
        route = f"repos/{self.repo}/pulls/{number}/commits?per_page=100"
        read = self._writer.read("api", "--paginate", route, "--jq", COMMITS)
        return [PushedCommit(**row) for row in _lines(read, route, "sha", "message")]

    def reviews(self, number: int) -> Sequence[PullReview]:
        route = f"repos/{self.repo}/pulls/{number}/reviews?per_page=100"
        read = self._writer.read("api", "--paginate", route, "--jq", REVIEWS)
        return [PullReview(**row) for row in _lines(read, route, "login", "commit", "body", "url")]

    def review(self, ref: ItemRef, head: str, body: str) -> Reviewed:
        route = f"repos/{ref.repo}/pulls/{ref.number}/reviews"
        fields = {"event": "COMMENT", "commit_id": head, "body": self._writer.sent(body)}
        out = self._writer.write(ref, ["api", route, "--input", "-"], json.dumps(fields))
        try:
            return Reviewed(ref, json.loads(out)["html_url"])
        except (json.JSONDecodeError, KeyError, TypeError, ShipmillError) as error:
            why = f"the review of {ref} went through, but gh api {route} named no URL of it"
            raise Unsettled(ref, why, landed=True) from error


def _lines(read: str, route: str, *names: str) -> list[dict[str, Any]]:
    """The objects gh printed, one a line, each holding a text under every name"""
    try:
        rows = [json.loads(line) for line in read.splitlines() if line.strip()]
    except json.JSONDecodeError:
        rows = [None]
    if any(not isinstance(row, dict) or not all(isinstance(row.get(name), str) for name in names) for row in rows):
        raise ShipmillError(f"gh api {route} answered something else than its {', '.join(names)}")
    return rows
