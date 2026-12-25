"""`domain.items.spec_hub` on GitHub, through one `Writer`"""

import json

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.change import Rewritten
from shipmill.domain.items.spec_hub import SpecPull
from shipmill.domain.reference import ItemRef
from shipmill.forge.item_hub import ItemHub
from shipmill.forge.pull_hub import PullHub
from shipmill.forge.writer import Writer


class SpecHub(ItemHub, PullHub):
    def __init__(self, writer: Writer) -> None:
        ItemHub.__init__(self, writer)

    def pull(self, number: int) -> SpecPull:
        route = f"repos/{self.repo}/pulls/{number}"
        try:
            found = json.loads(self._writer.read("api", route))
            author, head, base = found["user"]["login"], found["head"]["sha"], found["base"]["ref"]
            return SpecPull(str(author), str(found["body"] or ""), found["state"] == "open", str(head), str(base))
        except (json.JSONDecodeError, KeyError, TypeError) as error:
            raise ShipmillError(f"gh api {route} answered no pull request: {error!r}") from None

    def rewrite_pull(self, ref: ItemRef, body: str) -> Rewritten:
        fields = json.dumps({"body": self._writer.sent(body)})
        route = f"repos/{ref.repo}/pulls/{ref.number}"
        self._writer.write(ref, ["api", route, "--silent", "-X", "PATCH", "--input", "-"], fields)
        return Rewritten(ref)
