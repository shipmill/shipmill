"""Spec 012: the AGENT_AS_PERSON check. With [agents] app_id set, agents write as the App, so
an issue, pull request, or issue comment of the last 7 days that carries an agent's marker but
a person (a `User`, not a `Bot`) wrote went out under that person's login. One GraphQL search
reads them all; only URLs are shown, never titles or bodies (untrusted text).

Spec 051 (S-051-14): assisted mode writes as a person through the repo's App, and GitHub
records that App in the record's `performed_via_github_app`. GraphQL's Issue, PullRequest,
and IssueComment don't expose it, so each record the search would flag is read once more over
REST, and one whose `performed_via_github_app.id` is the repo's `[agents] app_id` is skipped.
A record that can't be read that way stays flagged, as does one another App or no App made.

#1870 (D-129): the Claude Code line is every Claude Code user's default attribution, so a
record whose only marker is that line counts only when its author is the host's own gh login,
read once with `gh api user`; when that read fails every such record stays flagged (D-62). The
stronger markers flag a record by any person, and the summary names each record's author"""

import datetime as dt
import json
import re
from dataclasses import dataclass
from typing import Any

from shipmill import agent_marker, cli_command, marker_text, verdicts
from shipmill.errors import ReleaseError
from shipmill.forge.gh_call import Execute as StateRunner
from shipmill.question_family import is_question

NAME = "AGENT_AS_PERSON"
WINDOW = dt.timedelta(days=7)
SHOWN = 3  # URLs named; the count says how many more
ITEMS = 100  # issues and pull requests updated in the window, newest first
COMMENTS = 100  # the newest comments on each
GENERATED = "Generated with [Claude Code]"  # anywhere in the body
USER = ["gh", "api", "user", "--jq", ".login"]  # the host's own login, as the host's token reads it
LOGIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,38}")  # `_` for an Enterprise Managed User's login
# a verdict pair's marker line, `<!-- shipmill:verdict ... -->`, past leading spaces
VERDICT_LINE = re.compile(rf" *{re.escape(marker_text.OPEN)}:{verdicts.KIND}(?=[ :]|-->)")

_FIELDS = "url createdAt body author { __typename login }"
QUERY = f"""query($q: String!) {{
  search(query: $q, type: ISSUE, first: {ITEMS}) {{
    nodes {{
      ... on Issue {{ {_FIELDS} number comments(last: {COMMENTS}) {{ nodes {{ {_FIELDS} databaseId }} }} }}
      ... on PullRequest {{ {_FIELDS} number comments(last: {COMMENTS}) {{ nodes {{ {_FIELDS} databaseId }} }} }}
    }}
  }}
}}"""


@dataclass(frozen=True, slots=True)
class Record:
    """A flagged item: its URL and its author's login"""

    url: str
    author: str

    def shown(self) -> str:
        """CLI output, never a GitHub comment, so the login's @ mentions no one (D-61)"""
        return f"{self.url} (by @{self.author})"


@dataclass(frozen=True, slots=True)
class Flagged:
    """The flagged items, newest first"""

    records: tuple[Record, ...]

    @property
    def urls(self) -> tuple[str, ...]:
        return tuple(r.url for r in self.records)

    def summary(self) -> str:
        """The count and up to SHOWN URLs, each with its author (#1870)"""
        shown = ", ".join(r.shown() for r in self.records[:SHOWN])
        more = f" and {len(self.records) - SHOWN} more" if len(self.records) > SHOWN else ""
        count = f"{len(self.records)} item(s) of the last 7 days"
        return f"{count} carry an agent's marker but a person wrote them: {shown}{more}"

    @staticmethod
    def fix(command: str) -> str:
        return f"post the agents' GitHub writes through `{command} gh ...` so they run as the App"

    def detail(self) -> str:
        """doctor's one line: the summary and the fix"""
        return f"{self.summary()}; fix: {self.fix(cli_command())}"


@dataclass(frozen=True, slots=True)
class Candidate:
    """A marked record a User wrote in the window: flagged unless REST shows the repo's App made it"""

    when: dt.datetime
    url: str
    path: str  # the record's REST path, which carries performed_via_github_app
    author: str  # the User's login
    generic: bool  # its only marker is the Claude Code line: counted only on the host's own login


def strong(body: str) -> bool:
    """A marker that flags a record by any person: a needs-decision question, the agent marker
    on any line (spec 050), or a verdict pair opening it, signed or not (spec 160, #3041)"""
    return is_question(body) or agent_marker.carries(body) or verdict_opened(body)


def verdict_opened(body: str) -> bool:
    """#3041 (F-2 of #3038's review): a body that a triage verdict pair opens, as marker_text's
    opening pairs place them, whether the agent marker signs it or not, as the `Triage:` first
    line used to flag it"""
    lines = body.splitlines()
    return any(VERDICT_LINE.match(lines[n - 1]) for n in marker_text.opening_lines(body))


def marked(body: str) -> bool:
    """An agent's marker: a strong one, or the Claude Code line anywhere"""
    return GENERATED in body or strong(body)


def host_login(run: StateRunner) -> str | None:
    """The host's own gh login, or None when gh can't read it (an App token's 403, a bad
    answer): the caller then keeps every Claude Code record flagged (D-62)"""
    try:
        proc = run(USER)
    except OSError as exc:  # gh missing
        raise ReleaseError(f"can't run gh: {exc}") from None
    login = proc.stdout.strip()
    return login if proc.returncode == 0 and LOGIN.fullmatch(login) else None


def counted(candidate: Candidate, host: str | None) -> bool:
    """A strong marker counts on anyone; the Claude Code line alone only on the host's own
    login, or on everyone's when that login couldn't be read"""
    return not candidate.generic or host is None or candidate.author.casefold() == host.casefold()


def search(repo: str, since: dt.datetime) -> str:
    """Sorted by update, as search's default best-match order isn't the newest ITEMS"""
    return f"repo:{repo} updated:>={since.astimezone(dt.UTC):%Y-%m-%dT%H:%M:%SZ} sort:updated-desc"


def command(repo: str, since: dt.datetime) -> list[str]:
    return ["gh", "api", "graphql", "-f", f"query={QUERY}", "-f", f"q={search(repo, since)}"]


def _refuse(what: object) -> ReleaseError:
    """Names the answer's shape and URL or errors, never a body or title (untrusted text)"""
    if isinstance(what, dict) and what.get("errors"):
        shown = f"errors {str(what['errors'])[:300]}"
    elif isinstance(what, dict):
        url = what.get("url")
        shown = f"an object with keys {sorted(map(str, what))}" + (f" at {url}" if isinstance(url, str) else "")
    else:
        shown = type(what).__name__
    return ReleaseError(f"gh api graphql printed {shown} for the {NAME} check")


def _get(holder: Any, key: str) -> Any:
    return holder.get(key) if isinstance(holder, dict) else None


def _count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _node(node: Any, since: dt.datetime, key: str, path: str) -> Candidate | None:
    """The node as a candidate when it is marked, a User's, and in the window, else None; key
    names its REST id (number or databaseId), appended to path"""
    if not isinstance(node, dict) or not {"url", "createdAt", "body", "author", key} <= node.keys():
        raise _refuse(node)
    url, created, body, author, ident = node["url"], node["createdAt"], node["body"], node["author"], node[key]
    if not isinstance(url, str) or not isinstance(created, str) or not isinstance(body, str) or not _count(ident):
        raise _refuse(node)
    if author is not None and not (isinstance(author, dict) and isinstance(author.get("__typename"), str)):
        raise _refuse(node)
    try:
        when = dt.datetime.fromisoformat(created)
    except ValueError:
        raise _refuse(node) from None
    if when.tzinfo is None:
        raise _refuse(node)
    person = author is not None and author["__typename"] == "User"  # a deleted account (None) is no one's
    if author is None or not person or when < since or not marked(body):
        return None
    login = author.get("login")
    if not isinstance(login, str) or not LOGIN.fullmatch(login):
        raise _refuse(node)
    return Candidate(when, url, f"{path}/{ident}", login, not strong(body))


def candidates(found: Any, since: dt.datetime, repo: str) -> tuple[Candidate, ...]:
    """The search's answer: the issues, pull requests, and comments created since `since`,
    with a marker and a User author"""
    if not isinstance(found, dict) or found.get("errors"):
        raise _refuse(found)
    nodes = _get(_get(_get(found, "data"), "search"), "nodes")
    if not isinstance(nodes, list):
        raise _refuse(found)
    hits: list[Candidate] = []
    for node in nodes:
        comments = _get(_get(node, "comments"), "nodes")
        if not isinstance(comments, list):
            raise _refuse(node)
        if (hit := _node(node, since, "number", f"repos/{repo}/issues")) is not None:
            hits.append(hit)
        for each in comments:
            if (hit := _node(each, since, "databaseId", f"repos/{repo}/issues/comments")) is not None:
                hits.append(hit)
    return tuple(hits)


def via_app(path: str, run: StateRunner, app_id: int) -> bool:
    """True only when REST reads the record and its performed_via_github_app's id is app_id; a
    failed read, an answer that isn't JSON, or a missing or malformed field is False, so the
    record stays flagged (D-62: a failure is never a skipped agent record)"""
    try:
        proc = run(["gh", "api", path])
    except OSError as exc:  # gh missing
        raise ReleaseError(f"can't run gh: {exc}") from None
    if proc.returncode != 0:
        return False
    try:
        record = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return False
    if not isinstance(record, dict) or "performed_via_github_app" not in record:
        return False
    found = _get(record["performed_via_github_app"], "id")
    return isinstance(found, int) and not isinstance(found, bool) and found == app_id


def read(repo: str, run: StateRunner, now: dt.datetime, app_id: int) -> Flagged:
    """One `gh api graphql` search for the repo's items updated in the last 7 days, the host's
    login once when a candidate carries the Claude Code line alone (#1870), then one `gh api`
    read of each counted candidate's performed_via_github_app; the repo's App's are skipped"""
    since = now - WINDOW
    try:
        proc = run(command(repo, since))
    except OSError as exc:  # gh missing
        raise ReleaseError(f"can't run gh: {exc}") from None
    if proc.returncode != 0:
        raise ReleaseError(f"gh api graphql failed (exit {proc.returncode}): {proc.stderr.strip()[-500:]}")
    try:
        found = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ReleaseError(f"gh api graphql printed no JSON for the {NAME} check: {exc}") from None
    pool = candidates(found, since, repo)
    host = host_login(run) if any(c.generic for c in pool) else None
    hits = [c for c in pool if counted(c, host) and not via_app(c.path, run, app_id)]
    ordered = sorted(hits, key=lambda c: (c.when, c.url), reverse=True)
    return Flagged(tuple(Record(c.url, c.author) for c in ordered))
