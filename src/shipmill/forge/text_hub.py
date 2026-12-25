"""`ops.text_write`'s hub on GitHub, over one call of `forge.gh_text`'s"""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.change import Created
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.items.text_write import Act, TextRecord, Went
from shipmill.domain.items.thread import Thread
from shipmill.domain.reference import ItemRef
from shipmill.forge import gh_output
from shipmill.forge.gh_text import TextCall, item_ref
from shipmill.forge.item_hub import read_thread

STEPS = '.[] | select(.state == "open") | [.html_url, [.labels[].name]] | @json'


@dataclass(frozen=True, slots=True)
class TextHub:
    """`ops.text_write`'s hub over one call: `read` runs a gh read as the identity that writes, `send`
    gives gh the write's words and passes on what it prints, and `author` says who decided a new issue,
    whom the write then goes out as. `login` is the App's bot, None where the host writes"""

    call: TextCall
    read: Callable[..., str]
    send: Callable[[list[str]], tuple[int, str]]
    author: Callable[[int | None], str | None]
    login: Callable[[], str]
    app: bool

    def thread(self, ref: ItemRef) -> Thread:
        return read_thread(self.read, ref, self.login())

    def record(self, path: str) -> TextRecord:
        """The text at a REST path; GitHub's null, a record written with no body, is empty"""
        found = self._json(path)
        body = found.get("body", 0)
        if body is not None and not isinstance(body, str):
            raise ShipmillError(f"gh api {path} answered no body, so the write didn't run")
        named = gh_output.API_ITEM.search(str(found.get("issue_url") or path))
        kind = None
        if gh_output.API_ITEM.fullmatch(path):
            pull = "/pulls/" in path.lower() or found.get("pull_request") is not None
            kind = Kind.PULL if pull else Kind.ISSUE
        return TextRecord(body or "", kind, ItemRef(named[1], int(named[2])) if named else None)

    def _json(self, path: str) -> Mapping[str, object]:
        try:
            found = json.loads(self.read("api", path))
        except json.JSONDecodeError:
            found = None
        if not isinstance(found, dict):
            raise ShipmillError(f"gh api {path} answered no JSON object, so the write didn't run")
        return found

    def steps(self, ref: ItemRef) -> list[tuple[ItemRef, Labels]]:
        """The issue's open sub-issues, each with its labels"""
        path = f"repos/{ref.repo}/issues/{ref.number}/sub_issues"
        found = []
        for line in self.read("api", "--paginate", path, "--jq", STEPS).splitlines():
            try:
                url, labels = json.loads(line)
                step = item_ref(url, None)
                names = Labels.of(name for name in labels if name)
            except ValueError, TypeError:
                step = None
            if step is None:
                raise ShipmillError(f"gh api {path} printed {line[:80]!r}, not a sub-issue, so the write didn't run")
            found.append((step, names))
        return found

    def head(self, ref: ItemRef) -> str:
        """A pull request's head commit in full"""
        path = f"repos/{ref.repo}/pulls/{ref.number}"
        head = self._json(path).get("head")
        sha = head.get("sha") if isinstance(head, dict) else None
        if not isinstance(sha, str) or len(sha) != 40:
            raise ShipmillError(f"gh api {path} named no head commit, so the write didn't run")
        return sha

    def write(self, body: str | None) -> Went:
        code, printed = self.send(self.call.words(body))
        lines = printed.strip().splitlines() if self.call.write.act is Act.CREATE else []
        url = gh_output.ITEM_URL.fullmatch(lines[-1].strip()) if lines else None
        if code != 0 or url is None or "/issues/" not in url[0]:
            return Went(code)
        return Went(code, Created(ItemRef(url[1], int(url[2])), Kind.ISSUE, self.call.write.title, url[0]))
