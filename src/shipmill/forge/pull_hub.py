"""`domain.items.pull_hub` on GitHub, through one `Writer`"""

import json
from collections.abc import Callable, Sequence
from urllib.parse import quote

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import ISSUE_URL
from shipmill.domain.items.change import Created, Labelled
from shipmill.domain.items.credit import closed_by, issue_deciders, with_parents
from shipmill.domain.items.hub import Unsettled
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import LabelName, Labels
from shipmill.domain.items.pull_hub import HeadPull, PullDraft
from shipmill.domain.leaks import Finding, LeakRefused, Text
from shipmill.domain.marks.agent_marker import closed_with, decided_by
from shipmill.domain.reference import ItemRef
from shipmill.forge.credit_reads import GitHubCredit
from shipmill.forge.item_hub import ItemHub
from shipmill.forge.writer import Decided, Speaker, Writer


class PullHub:
    """Finds and opens a pull request as the identity the writer chose, or as the person who decided it"""

    def __init__(self, writer: Writer) -> None:
        self._writer = writer

    @property
    def repo(self) -> str:
        return self._writer.repo

    @property
    def app(self) -> bool:
        """Whether the App writes here"""
        return self._writer.app

    def leaks(self, texts: Sequence[tuple[str, str]]) -> tuple[tuple[str, str], ...]:
        """Each leak in the texts, given as (field, text), as its field and its kind"""
        return _named("the pull request", lambda: self._writer.leaks([Text(where, text) for where, text in texts]))

    def push_leaks(self, refspec: str) -> tuple[tuple[str, str], ...]:
        """Each leak in the commits a push of refspec to origin would send, as `leaks` gives them"""
        return _named("the commit", lambda: self._writer.push_leaks(refspec))

    def open_pull_of(self, head: str, base: str) -> HeadPull | None:
        named = quote(head if ":" in head else f"{self.repo.partition('/')[0]}:{head}", safe=":")
        route = f"repos/{self.repo}/pulls?state=open&head={named}&base={quote(base, safe='')}"
        try:
            pulls = [self._open(pull) for pull in json.loads(self._writer.read("api", route))]
        except (json.JSONDecodeError, KeyError, TypeError) as error:
            raise ShipmillError(f"gh api {route} answered no list of pull requests: {error!r}") from None
        return pulls[0] if pulls else None

    def _open(self, pull: dict[str, object]) -> HeadPull:
        number, labels = pull["number"], pull["labels"]
        if type(number) is not int or not isinstance(labels, list):
            raise TypeError(f"a pull request numbered {number!r}, labelled {labels!r}")
        names = Labels.of(str(label["name"]) for label in labels)
        return HeadPull(
            ItemRef(self.repo, number), str(pull["html_url"]), str(pull["title"]), str(pull["body"] or ""), names
        )

    def vet_pull(self, draft: PullDraft) -> None:
        self._writer.vetted("the title", draft.title)
        self._writer.sent(draft.body)

    def create_pull(self, draft: PullDraft) -> Created:
        self.vet_pull(draft)
        speaker = self._speaker(draft.body)
        body = self._writer.sent(draft.body)
        if speaker is not None and speaker.person is not None:
            body = self._writer.sent(closed_with(body, decided_by(speaker.person.login.value)))
        args = ["pr", "create", "-R", self.repo, "--head", draft.head, "--base", draft.base]
        args += ["--title", draft.title, "--body-file", "-"]
        args += [word for label in draft.labels for word in ("--label", label)]
        args += ["--draft"] if draft.draft else []
        out = self._writer.write(None, args, body, speaker)
        url = out.split()[-1] if out.split() else ""
        named = ISSUE_URL.fullmatch(url)
        if named is None:
            raise Unsettled(None, "gh pr create opened a pull request and printed no URL of it", landed=True)
        ref = ItemRef(named[1], int(url.rpartition("/")[2]))
        return Created(ref, Kind.PULL, draft.title, url, body, Labels.of(draft.labels))

    def label_pull(self, ref: ItemRef, labels: Sequence[str]) -> Labelled:
        added = [word for label in labels for word in ("--add-label", label)]
        self._writer.write(ref, ["pr", "edit", str(ref.number), "-R", ref.repo, *added])
        return Labelled(ref, tuple(LabelName(label) for label in labels), ())

    def _speaker(self, body: str) -> Speaker | None:
        """S-051-7: whom the pull request goes out as where `[agents] author` is `decider`: who decided
        the issues it closes. A record that can't be read names nobody, so the App writes"""
        if not self._writer.assisted:
            return None
        try:
            decided = self._decided(body)
        except ShipmillError as error:
            decided = Decided(None, f"its decider can't be read: {error}")
        return self._writer.speaker(decided)

    def _decided(self, body: str) -> Decided:
        numbers = closed_by(body, self.repo)
        if not numbers:
            return Decided(None, "the pull request's body closes no issue of the repo")
        reads = GitHubCredit(self._read)
        issues = [issue for issue in map(reads.credit_issue, numbers) if issue is not None]
        found = issue_deciders(reads, with_parents(issues), ItemHub(self._writer).viewer())
        if not found:
            return Decided(None, f"no trusted person decided {', '.join(f'#{n}' for n in numbers)}")
        return Decided(found[0].person.login, found[0].why)

    def _read(self, *args: str) -> str:
        """gh's answer, about the writer's repo where gh would take the checkout's"""
        owner, _, name = self.repo.partition("/")
        return self._writer.read(*(word.replace("{owner}", owner).replace("{repo}", name) for word in args))


def _named(what: str, read: Callable[[], tuple[Finding, ...]]) -> tuple[tuple[str, str], ...]:
    """Each finding as its field and its kind; a check that can't be made is one of what"""
    try:
        found = read()
    except LeakRefused as error:  # such as with no private file
        return tuple((what, kind) for kind in error.kinds or ("a leak",))
    return tuple(dict.fromkeys((leak.where, leak.detector.value) for leak in found))
