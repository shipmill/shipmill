"""The config upgrades' issues of the repository whose workflow's job runs, written with the workflow's own
token (specs 014, 174): `ops.upgrade_issue.UpgradeIssues`, which names each write's change so the item
cache follows it (S-175-11)"""

import json
from collections.abc import Sequence

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.change import Change, Labelled, Rewritten
from shipmill.domain.items.item import Closed
from shipmill.domain.items.label import LabelName, Labels
from shipmill.domain.items.label_registry import description
from shipmill.domain.items.labelled_issue import LabelledIssue
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.reference import ItemRef
from shipmill.forge.item_hub import ItemHub
from shipmill.forge.labelled_issues import labelled_command, parse_labelled
from shipmill.forge.workflow_writer import WorkflowWriter


class _Marking:
    """The job's writer as `ItemHub` takes one: it marks a text as an agent's, which the job's own
    writer leaves to its caller"""

    app = False

    def __init__(self, job: WorkflowWriter) -> None:
        self._job = job
        self.repo = job.repo

    def read(self, *args: str) -> str:
        return self._job.read(*args)

    def sent(self, body: str) -> str:
        return marked(body)

    def write(self, ref: ItemRef | None, args: Sequence[str], stdin: str | None = None) -> str:
        return self._job.write(args, stdin)


class JobUpgradeIssues:
    def __init__(self, job: WorkflowWriter) -> None:
        self._job = job
        self._hub = ItemHub(_Marking(job))
        self.wrote: list[Change] = []
        """What each write changed, in order, a failed run's first writes included"""

    def labelled_issues(self, label: str) -> list[LabelledIssue]:
        return parse_labelled(self._job.read(*labelled_command(label), "-R", self._job.repo))

    def create_issue(self, title: str, body: str, labels: Sequence[str] = ()) -> int:
        self._create_labels(labels)
        made = self._hub.create_issue(title, body, labels)
        self.wrote.append(made)
        return made.ref.number

    def update_issue(self, number: int, title: str, body: str, labels: Sequence[str] = ()) -> None:
        self._create_labels(labels)
        ref = self._ref(number)
        added = [word for label in labels for word in ("--add-label", label)]
        words = ["issue", "edit", str(number), "-R", ref.repo, "--title", title, "--body-file", "-", *added]
        self._job.write(words, marked(body))
        self.wrote.append(Rewritten(ref))

    def close_issue(self, number: int, comment: str) -> None:
        ref = self._ref(number)
        self.wrote.append(self._hub.comment(ref, comment))
        self.wrote.append(self._hub.close_issue(ref, Closed.COMPLETED))

    def remove_label(self, number: int, label: str) -> None:
        ref = self._ref(number)
        # `gh issue edit` takes a label the issue lacks as done
        self._job.write(["issue", "edit", str(number), "-R", ref.repo, "--remove-label", label])
        self.wrote.append(Labelled(ref, (), (LabelName(label),)))

    def _ref(self, number: int) -> ItemRef:
        return ItemRef(self._job.repo, number)

    def _create_labels(self, labels: Sequence[str]) -> None:
        """Each label the repository lacks, created first. One another run created meanwhile is there"""
        if not labels:
            return
        repo = ["-R", self._job.repo]
        listed = json.loads(self._job.read("label", "list", "--json", "name", "--limit", "1000", *repo))
        have = Labels.of(str(label["name"]) for label in listed)
        for label in labels:
            if LabelName(label) in have:
                continue
            try:
                self._job.write(["label", "create", label, "--description", description(label), *repo])
            except ShipmillError as exc:
                if "already exists" not in str(exc):
                    raise
