"""`domain.items.texts.TextReads` on GitHub: GraphQL alone says when a text was last edited"""

import json
from collections.abc import Mapping
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.readings import text_of
from shipmill.domain.items.texts import ItemTexts
from shipmill.domain.reference import ItemRef
from shipmill.forge.item_hub import ItemHub
from shipmill.forge.whole_reads import to_end

_TEXT = "body createdAt lastEditedAt author { __typename login } authorAssociation"
_FIELDS = (
    f"{_TEXT} comments(first: 100, after: $after) {{ pageInfo {{ hasNextPage endCursor }} nodes {{ databaseId "
    f"{_TEXT} }} }}"
)
_ISSUE = f"{_FIELDS} assignees(first: 100) {{ nodes {{ login }} }}"
QUERY = (
    "query($owner: String!, $name: String!, $number: Int!, $after: String) { repository(owner: $owner, name: $name) {"
    f" issueOrPullRequest(number: $number) {{ ... on Issue {{ {_ISSUE} }} ... on PullRequest {{ {_FIELDS} }} }} }} }}"
)


class TextHub(ItemHub):
    """An `ItemHub` that also reads when each text was edited"""

    def texts(self, number: int) -> ItemTexts:
        ref = ItemRef(self.repo, number)
        node = self._page(ref, None)
        comments = to_end(node["comments"], lambda after: self._page(ref, after)["comments"], f"comments of {ref}")
        texts = (text_of(node, None), *(text_of(comment, comment.get("databaseId")) for comment in comments))
        app = self.bot()
        return ItemTexts(ref, texts, _assignees(node), app, None if app else self.viewer())

    def _page(self, ref: ItemRef, after: str | None) -> dict[str, Any]:
        owner, name = ref.repo.split("/")
        words = ["api", "graphql", "-f", f"query={QUERY}", "-f", f"owner={owner}", "-f", f"name={name}"]
        words += ["-F", f"number={ref.number}"] + ([] if after is None else ["-f", f"after={after}"])
        try:
            node = json.loads(self._writer.read(*words))["data"]["repository"]["issueOrPullRequest"]
        except json.JSONDecodeError, KeyError, TypeError:
            raise ShipmillError(f"gh api graphql answered no item for {ref}") from None
        if not isinstance(node, dict) or "comments" not in node:
            raise ShipmillError(f"{ref} is no issue or pull request")
        return node


def _assignees(node: Mapping[str, object]) -> tuple[str, ...]:
    """The logins an issue is assigned to; a pull request is read without them"""
    if "assignees" not in node:
        return ()
    match node["assignees"]:
        case {"nodes": [*nodes]} if all(isinstance(n, dict) and isinstance(n.get("login"), str) for n in nodes):
            return tuple(n["login"] for n in nodes)
    raise ShipmillError(f"an issue's assignees are {{nodes {{login}}}}, got {node['assignees']!r}")
