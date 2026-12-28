"""Spec 012's AGENT_AS_PERSON reads: one GraphQL search of the items of the last 7 days, the host's own login
when a record needs it, and each candidate's App over REST. `domain.items.agent_as_person` judges the answers"""

import datetime as dt
import json

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import PERSON
from shipmill.domain.items.agent_as_person import NAME, WINDOW, Flagged, Record, candidates, counted, get
from shipmill.forge.gh_call import Execute

ITEMS = 100  # issues and pull requests updated in the window, newest first
COMMENTS = 100  # the newest comments on each
USER = ["gh", "api", "user", "--jq", ".login"]  # the host's own login, as the host's token reads it

_FIELDS = "url createdAt body author { __typename login }"
QUERY = f"""query($q: String!) {{
  search(query: $q, type: ISSUE, first: {ITEMS}) {{
    nodes {{
      ... on Issue {{ {_FIELDS} number comments(last: {COMMENTS}) {{ nodes {{ {_FIELDS} databaseId }} }} }}
      ... on PullRequest {{ {_FIELDS} number comments(last: {COMMENTS}) {{ nodes {{ {_FIELDS} databaseId }} }} }}
    }}
  }}
}}"""


def host_login(run: Execute) -> str | None:
    """The host's own gh login, or None when gh can't read it (an App token's 403, a bad
    answer): the caller then keeps every Claude Code record flagged (D-62)"""
    try:
        proc = run(USER)
    except OSError as exc:  # gh missing
        raise ShipmillError(f"can't run gh: {exc}") from None
    login = proc.stdout.strip()
    return login if proc.returncode == 0 and PERSON.fullmatch(login) else None


def search(repo: str, since: dt.datetime) -> str:
    """Sorted by update, as search's default best-match order isn't the newest ITEMS"""
    return f"repo:{repo} updated:>={since.astimezone(dt.UTC):%Y-%m-%dT%H:%M:%SZ} sort:updated-desc"


def command(repo: str, since: dt.datetime) -> list[str]:
    return ["gh", "api", "graphql", "-f", f"query={QUERY}", "-f", f"q={search(repo, since)}"]


def via_app(path: str, run: Execute, app_id: int) -> bool:
    """True only when REST reads the record and its performed_via_github_app's id is app_id; a
    failed read, an answer that isn't JSON, or a missing or malformed field is False, so the
    record stays flagged (D-62: a failure is never a skipped agent record)"""
    try:
        proc = run(["gh", "api", path])
    except OSError as exc:  # gh missing
        raise ShipmillError(f"can't run gh: {exc}") from None
    if proc.returncode != 0:
        return False
    try:
        record = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return False
    if not isinstance(record, dict) or "performed_via_github_app" not in record:
        return False
    found = get(record["performed_via_github_app"], "id")
    return isinstance(found, int) and not isinstance(found, bool) and found == app_id


def read(repo: str, run: Execute, now: dt.datetime, app_id: int) -> Flagged:
    """One `gh api graphql` search for the repo's items updated in the last 7 days, the host's
    login once when a candidate carries the Claude Code line alone (#1870), then one `gh api`
    read of each counted candidate's performed_via_github_app; the repo's App's are skipped"""
    since = now - WINDOW
    try:
        proc = run(command(repo, since))
    except OSError as exc:  # gh missing
        raise ShipmillError(f"can't run gh: {exc}") from None
    if proc.returncode != 0:
        raise ShipmillError(f"gh api graphql failed (exit {proc.returncode}): {proc.stderr.strip()[-500:]}")
    try:
        found = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ShipmillError(f"gh api graphql printed no JSON for the {NAME} check: {exc}") from None
    pool = candidates(found, since, repo)
    host = host_login(run) if any(c.generic for c in pool) else None
    hits = [c for c in pool if counted(c, host) and not via_app(c.path, run, app_id)]
    ordered = sorted(hits, key=lambda c: (c.when, c.url), reverse=True)
    return Flagged(tuple(Record(c.url, c.author) for c in ordered))
