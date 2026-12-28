"""What the gate still asks of GitHub through gh: the upgrade issues, the hold, and who set a label. 4.5 and 4.6
move the rest (specs 175 and 176)"""

import json
import os
import re
import subprocess
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

from shipmill import gh_call
from shipmill.agent_marker import BODY_LIMIT as AGENT_BODY_LIMIT
from shipmill.agent_marker import ROOM as MARKER_ROOM
from shipmill.agent_marker import marked
from shipmill.domain.items.credit import Actor
from shipmill.domain.items.label_registry import created_description
from shipmill.domain.items.labelled_issue import LabelledIssue
from shipmill.domain.release.cut_text import fit
from shipmill.domain.release.workflow_run import Forbidden as Forbidden
from shipmill.domain.release.workflow_run import Missing as Missing
from shipmill.errors import ReleaseError
from shipmill.forge.credit_reads import actor_of
from shipmill.forge.labelled_issues import labelled_command as labelled_command
from shipmill.forge.labelled_issues import parse_labelled as parse_labelled
from shipmill.forge.write_answers import commented, created, item_closed, write_answer
from shipmill.host.gh_path import find_gh
from shipmill.label_registry import (
    PROPOSAL,
    UPGRADE,
    UPGRADE_LATER,
)
from shipmill.model import (
    Change,
    ItemRef,
    Labelled,
    LabelName,
)

# The labels' names are the registry's (spec 128)
Issue = LabelledIssue
PROPOSAL_LABEL = PROPOSAL  # on every issue proposing a release or a deploy
UPGRADE_LABEL = UPGRADE  # on every issue proposing a config upgrade (spec 014)
# on an upgrade issue whose maintainer answered "not now": asked again only once a newer
# shipmill release changes the upgrade (S-014-14)
UPGRADE_LATER_LABEL = UPGRADE_LATER
# GitHub's limit, in characters, of an issue's body or a comment (#499)
BODY_LIMIT = AGENT_BODY_LIMIT


@dataclass(frozen=True, slots=True)
class WriteThrough:
    """Spec 158 section 11: where GhCli's writes name their changes: the repo its `{owner}/{repo}`
    stands for, and what follows them (the item cache's apply, through the CLI's shared path):
    the changes, and the items written on whose change GitHub's answer couldn't name, whose
    rows it drops"""

    repo: str
    apply: Callable[[Sequence[Change], Sequence[ItemRef]], None]


class GhCli:
    """GitHub through the gh CLI, authenticated by GH_TOKEN in Actions. A body or release
    notes go on stdin, never in argv, which Linux caps at 128 KiB an argument (#499); one
    over GitHub's limit is cut to fit, linking the changelog that holds the full text"""

    def __init__(
        self,
        root: Path,
        gh: str = "gh",
        changelog: str = "CHANGELOG.md",
        env: Mapping[str, str] | None = None,
        through: WriteThrough | None = None,
        pause: Callable[[float], None] = time.sleep,
        ledger: Path | None = None,
    ) -> None:
        """env, when given, is gh's whole environment (`shipmill gh`'s, with the App's token);
        else gh gets this process's. gh is found on that environment's PATH here, before any
        call, so a host without it fails with the fix rather than a traceback (#1000). through,
        when given, takes the change each write that files, comments on, closes or unlabels an
        issue names (spec 158 section 11). pause waits before a transient read's one rerun, the
        real sleep unless a test passes its own (#3136). ledger is the host's budget folder each
        call records in (spec 155), None the real one"""
        find_gh(os.environ if env is None else env, gh)
        self.root = root
        self.gh = gh
        self.changelog = changelog
        self.env = None if env is None else dict(env)
        self.through = through
        self.pause = pause
        self.ledger = ledger
        self._url: str | None = None

    def _run(self, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
        # gh reads and writes UTF-8, whatever the locale says; a transient read run once more (#2117)
        return gh_call.run([self.gh, *args], self.root, self.env, stdin, pause=self.pause, ledger=self.ledger)

    def _changelog_at_head(self) -> str:
        """The changelog's URL at HEAD; the repository's URL is asked of gh once"""
        if self._url is None:
            url = self._gh("repo", "view", "--json", "url", "--jq", ".url").strip()
            if not url.startswith("https://"):
                raise ReleaseError(f"gh repo view printed {url!r}, not the repository's URL")
            self._url = url
        return f"{self._url}/blob/HEAD/{self.changelog}"

    def _fit(self, text: str, limit: int, kept: int = 0) -> str:
        return text if len(text) <= limit - kept else fit(text, limit, self._changelog_at_head(), kept)

    def _marked(self, body: str) -> str:
        """An issue's body or a comment as shipmill writes it: cut to leave room for the agent
        marker, then ended with it (spec 050), so a cut body keeps it too"""
        return marked(self._fit(body, BODY_LIMIT, kept=MARKER_ROOM))

    def _gh(self, *args: str, stdin: str | None = None) -> str:
        proc = self._run(*args, stdin=stdin)
        if proc.returncode != 0:
            raise _failure(args, proc.stderr)
        return proc.stdout

    def open_issues(self, label: str) -> list[str]:
        found = json.loads(
            self._gh(
                "issue",
                "list",
                "--label",
                label,
                "--state",
                "open",
                "--json",
                "number,title",
                "--limit",
                "50",
            )
        )
        return [f"#{i['number']} {i['title']}" for i in found]

    def label_names(self) -> frozenset[str]:
        return frozenset(
            str(label["name"]) for label in json.loads(self._gh("label", "list", "--json", "name", "--limit", "1000"))
        )

    def _create_labels(self, labels: Sequence[str]) -> None:
        """Create each label the repository lacks, as `gh issue create --label` won't. One
        another run created meanwhile (GitHub's 422, "already exists") is there: success"""
        if not labels:
            return
        have = {LabelName(name) for name in self.label_names()}
        for label in labels:
            if LabelName(label) not in have:
                described = created_description(label)
                proc = self._run("label", "create", label, "--description", described)
                if proc.returncode != 0 and "already exists" not in proc.stderr:
                    raise ReleaseError(f"gh label create {label} failed: {proc.stderr.strip()}")

    def _wrote(self, number: int, change: Callable[[ItemRef], Change]) -> None:
        """Spec 158 section 11: the change a write on issue number named, handed to through when
        given; none is built without it, so GitHub's answer is read only for the cache"""
        if self.through is None:
            return
        ref = ItemRef(self.through.repo, number)
        try:
            found = change(ref)
        except ReleaseError:  # the write went through: its row goes, as one no change names does
            self.through.apply((), (ref,))
            raise
        self.through.apply((found,), ())

    def create_issue(self, title: str, body: str, labels: Sequence[str] = (), assignees: Sequence[str] = ()) -> int:
        self._create_labels(labels)
        # spec 158 section 11: REST's create, whose JSON answer names the issue the cache follows
        args = ["-f", f"title={title}", "-F", "body=@-"]
        args += [a for label in labels for a in ("-f", f"labels[]={label}")]
        args += [a for login in assignees for a in ("-f", f"assignees[]={login}")]  # spec 060: assigned at once
        what = "gh api repos/{owner}/{repo}/issues"
        sent = self._marked(body)
        answer = write_answer(self._gh("api", "repos/{owner}/{repo}/issues", *args, stdin=sent), what)
        number = answer.get("number")
        if type(number) is not int or number < 1:
            raise ReleaseError(f"{what} answered no issue number")
        self._wrote(number, lambda ref: created(ref, title, sent, answer, what))
        return number

    def update_issue(self, number: int, title: str, body: str, labels: Sequence[str] = ()) -> None:
        self._create_labels(labels)
        args = [a for label in labels for a in ("--add-label", label)]
        self._gh("issue", "edit", str(number), "--title", title, "--body-file", "-", *args, stdin=self._marked(body))

    def close_issue(self, number: int, comment: str) -> None:
        # the comment first, as `gh issue close --comment` posts it; then REST's close, whose answer names it
        self.comment_issue(number, comment)
        route = f"repos/{{owner}}/{{repo}}/issues/{number}"
        out = self._gh("api", "-X", "PATCH", route, "-f", "state=closed")
        self._wrote(number, lambda ref: item_closed(ref, write_answer(out, f"gh api {route}"), f"gh api {route}"))

    def comment_issue(self, number: int, body: str) -> None:
        route = f"repos/{{owner}}/{{repo}}/issues/{number}/comments"
        sent = self._marked(body)
        out = self._gh("api", route, "-F", "body=@-", stdin=sent)
        self._wrote(number, lambda ref: commented(ref, sent, write_answer(out, f"gh api {route}"), f"gh api {route}"))

    def remove_label(self, number: int, label: str) -> None:
        # `gh issue edit`, which takes a label the issue lacks as done: its arguments name the change
        self._gh("issue", "edit", str(number), "--remove-label", label)
        self._wrote(number, lambda ref: Labelled(ref, (), (LabelName(label),)))

    def labelled_issues(self, label: str) -> list[Issue]:
        return parse_labelled(self._gh(*labelled_command(label)))

    def _api(self, *args: str) -> Any:
        return json.loads(self._gh("api", *args))

    def _pages(self, path: str) -> list[Any]:
        """Every entry of a listing, across its pages, one JSON value a line"""
        listed = self._gh("api", "--paginate", path, "--jq", ".[]")
        return [json.loads(line) for line in listed.splitlines() if line.strip()]

    def item_labels(self, number: int) -> tuple[str, ...]:
        """The names of the labels issue or pull request number carries now (spec 087, Per item)"""
        labels = self._api(f"repos/{{owner}}/{{repo}}/issues/{number}").get("labels")
        named = isinstance(labels, list) and all(isinstance(x, dict) and isinstance(x.get("name"), str) for x in labels)
        if not named:
            raise ReleaseError(f"gh api of #{number} gave no list of named labels: {labels!r}")
        return tuple(str(x["name"]) for x in labels)

    def label_events(self, number: int) -> tuple[tuple[str, Actor | None, bool], ...]:
        """Every `labeled` and `unlabeled` event of issue or pull request number, oldest first as
        GitHub lists them: the label's name, its actor (None when GitHub names none), and whether
        it added the label (spec 087, Per item)"""
        found = []
        for e in self._pages(f"repos/{{owner}}/{{repo}}/issues/{number}/events?per_page=100"):
            if not isinstance(e, dict) or e.get("event") not in ("labeled", "unlabeled"):
                continue
            label, actor = e.get("label"), e.get("actor")
            if not isinstance(label, dict) or not isinstance(label.get("name"), str):
                raise ReleaseError(f"a {e['event']} event of #{number} names no label: {label!r}")
            if actor is not None and not (isinstance(actor, dict) and isinstance(actor.get("login"), str)):
                raise ReleaseError(f"a {e['event']} event of #{number} names no actor's login: {actor!r}")
            person = None if actor is None else actor_of(actor)
            found.append((str(label["name"]), person, e["event"] == "labeled"))
        return tuple(found)

    def credit_permission(self, login: str) -> str:
        return str(self._api(f"repos/{{owner}}/{{repo}}/collaborators/{quote(login)}/permission")["permission"])


def _failure(args: Sequence[str], stderr: str) -> ReleaseError:
    """The error a gh command that exited non-zero raises"""
    error = stderr.strip()
    message = f"gh {' '.join(args[:3])} failed: {error}"
    # gh prints "<GitHub's message> (HTTP 403)"; a 403 for a rate limit isn't a permission
    if re.search(r"\bHTTP 403\b", error) and "rate limit" not in error.lower():
        return Forbidden(message)
    if re.search(r"\bHTTP (?:404|410)\b", error):
        return Missing(message)
    return ReleaseError(message)
