"""`domain.items.move_hub` on GitHub, every call through one `Writer`"""

import datetime as dt
import json

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.item_text import timestamp
from shipmill.domain.items.label import HUMAN, ROLE, LabelName, Labels
from shipmill.domain.items.label_registry import look
from shipmill.domain.reference import ItemRef
from shipmill.forge.writer import Writer

EDITED = (
    "query($owner:String!,$name:String!,$number:Int!)"
    "{repository(owner:$owner,name:$name){issue(number:$number){lastEditedAt}}}"
)
OPEN_SUBS = '.[] | select(.state == "open") | [.html_url, [.labels[].name]] | @json'


class MoveHub:
    def __init__(self, writer: Writer) -> None:
        self._writer = writer

    @property
    def repo(self) -> str:
        return self._writer.repo

    def has_label(self, name: str) -> bool:
        read = self._writer.read("api", "--paginate", f"repos/{self.repo}/labels", "--jq", ".[].name")
        return name in Labels.of(line.strip() for line in read.splitlines() if line.strip())

    def ensure_label(self, name: str) -> None:
        color, description = look(name)
        words = ["label", "create", name, "-R", self.repo, "--color", color, "--description", description]
        try:
            self._writer.write(None, words)
        except ShipmillError:
            if not self.has_label(name):  # else a concurrent run made it, or this one did
                raise

    def edited(self, ref: ItemRef) -> dt.datetime | None:
        owner, name = ref.repo.split("/")
        given = ("-f", f"owner={owner}", "-f", f"name={name}", "-F", f"number={ref.number}")
        jq = '.data.repository.issue.lastEditedAt // ""'
        at = self._writer.read("api", "graphql", "-f", f"query={EDITED}", *given, "--jq", jq).strip()
        return timestamp(at) if at else None

    def person_items(self, ref: ItemRef) -> tuple[ItemRef, ...]:
        route = f"repos/{ref.repo}/issues/{ref.number}/sub_issues"
        found = []
        for line in self._writer.read("api", "--paginate", route, "--jq", OPEN_SUBS).splitlines():
            url, names = json.loads(line)
            if any(LabelName(name) == LabelName(HUMAN) or LabelName(name).starts(ROLE) for name in names if name):
                repo, _, number = url.removeprefix("https://github.com/").partition("/issues/")
                found.append(ItemRef(repo, int(number)))
        return tuple(found)
