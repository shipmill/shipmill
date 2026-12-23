"""The gate's pre-check (spec 103, Part 1): conditional REST reads, each reduced to a digest of
the fields that matter, so a tick tells whether anything moved without a GraphQL query.

Usage: precheck.py <owner/repo> --default BRANCH [--workflow FILE ...] [--kept FILE] [--json]

Each read sends If-None-Match with the ETag GitHub gave last time (--kept: a JSON list of
{"path", "etag", "digest"}, as this script prints them). A 304 is no move; a 200 is a move only
when its digest differs from the kept one, so a new ETag over the same content is none; a failed
read (anything but 200, 304, and the latest release's 404) is a move, and keeps the kept entry.

The reads, in order:
  repos/{repo}/issues?state=all&sort=updated&direction=desc&per_page=1
      the newest item's number and updated_at
  repos/{repo}/git/ref/heads/{default}           the head SHA
  repos/{repo}/releases/latest                   the tag, or none on a 404
  repos/{repo}/actions/workflows/{file}/runs?per_page=10, one per watched workflow
      each run's id, status, and conclusion
  repos/{repo}/actions/runs?per_page=10          total_count, and each run's id, status, conclusion

The gate alone, inside its --every window and with no session of its own working, also makes
the attribution read (spec 103, amended in #2209), never part of this command line:
  repos/{repo}/issues/comments?sort=updated&direction=desc&per_page=1
      the newest comment's item, updated_at, author's login, and author_association

The digest rules live here alone: the gate and watch_state.py import this module. The standard
library and `gh api -i`, run through gh_call.run.

The logic of skills/github-ship-watch/scripts/precheck.py, moved into the package as it was
(spec 148, S-148-7): that file keeps the guard and a shim, and `shipmill script precheck` calls
main here in process.
"""

import argparse
import hashlib
import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from shipmill.scripts import gh_call

CALLER = "precheck.py"  # S-155-2: the caller its gh calls' ledger lines name
RUNS = 10  # the newest runs each runs read asks for
NOT_MODIFIED = 304
OK = 200
NOT_FOUND = 404
LATEST = "releases/latest"
NONE = "none"  # the digest of the latest release's 404, and of an empty issue list
# a 200 answer of another shape; json.JSONDecodeError is a ValueError. A tuple, not
# `except A, B:`, which Python 3.10 can't parse and ruff's formatter writes for 3.14
UNREADABLE = (ValueError, KeyError, TypeError, IndexError)

# (path, the ETag kept or None) -> (status, the answer's ETag or None, its body); status 0: no answer
Transport = Callable[[str, str | None], tuple[int, str | None, str]]


@dataclass(frozen=True)
class Kept:
    """One read as precheck.json keeps it"""

    path: str
    etag: str | None
    digest: str | None

    def record(self) -> dict[str, str | None]:
        return {"path": self.path, "etag": self.etag, "digest": self.digest}


@dataclass(frozen=True)
class Newest:
    """The issues read's newest item on a 200 answer: its number and updated_at (#2209)"""

    number: int
    updated_at: str


@dataclass(frozen=True)
class Read:
    """One read's outcome: what to keep, whether it moved, answered 304, or failed; the issues
    read's newest item when it answered 200 with one, else None"""

    kept: Kept
    moved: bool
    not_modified: bool
    failed: bool
    newest: Newest | None = None


@dataclass(frozen=True)
class Comment:
    """The attribution read's newest issue comment (#2209): its item's number, updated_at,
    author's login, and author_association"""

    number: int
    updated_at: str
    login: str
    association: str


def attribution_path(repo: str) -> str:
    """The attribution read: the repo's newest issue or pull request conversation comment"""
    return f"repos/{repo}/issues/comments?sort=updated&direction=desc&per_page=1"


def comment_of(body: Any) -> Comment | None:
    """The attribution read's 200 answer reduced: None for an empty list; ValueError, KeyError,
    TypeError, or IndexError on another shape"""
    if not isinstance(body, list):
        raise ValueError("the comments answer is not a list")
    if not body:
        return None
    first = body[0]
    number = int(str(first["issue_url"]).rstrip("/").rsplit("/", 1)[1])
    fields = (first["updated_at"], first["user"]["login"], first["author_association"])
    if not all(isinstance(f, str) for f in fields):
        raise TypeError("updated_at, user.login, and author_association must be strings")
    return Comment(number, fields[0], fields[1], fields[2])


def attribution(repo: str, transport: Transport) -> Comment | None:
    """The attribution read, unconditional: the newest comment, or None when the read failed,
    its answer can't be read, or the repo has no comment, which can't tell who moved"""
    status, _, body = transport(attribution_path(repo), None)
    if status != OK:
        return None
    try:
        return comment_of(json.loads(body))
    except UNREADABLE:
        return None


def paths(repo: str, default: str, workflows: Sequence[str]) -> list[str]:
    """The reads of a pre-check, in order"""
    found = [
        f"repos/{repo}/issues?state=all&sort=updated&direction=desc&per_page=1",
        f"repos/{repo}/git/ref/heads/{default}",
        f"repos/{repo}/{LATEST}",
    ]
    found += [f"repos/{repo}/actions/workflows/{w}/runs?per_page={RUNS}" for w in workflows]
    found.append(f"repos/{repo}/actions/runs?per_page={RUNS}")
    return found


def _runs(body: Any) -> list[list[Any]]:
    runs = body["workflow_runs"]
    if not isinstance(runs, list):
        raise ValueError("workflow_runs is not a list")
    return [[r["id"], r["status"], r["conclusion"]] for r in runs]


def reduced(path: str, body: Any) -> Any:
    """The fields of a 200 answer that matter; ValueError, KeyError, or TypeError on another shape"""
    if "/issues?" in path:
        if not isinstance(body, list):
            raise ValueError("the issues answer is not a list")
        return NONE if not body else [body[0]["number"], body[0]["updated_at"]]
    if "/git/ref/heads/" in path:
        return body["object"]["sha"]
    if path.endswith(LATEST):
        return body["tag_name"]
    if "/actions/workflows/" in path:
        return _runs(body)
    if "/actions/runs" in path:
        return [body["total_count"], _runs(body)]
    raise ValueError(f"no digest rule for {path}")


def _hashed(value: Any) -> str:
    text = json.dumps(value, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def digest(path: str, body: Any) -> str:
    """The digest of a 200 answer's fields that matter"""
    return _hashed(reduced(path, body))


def head_digest(sha: str) -> str:
    """The digest the head read keeps for a head at sha, so the gate tells whether its
    origin/<default> is that head without a fetch (#2502, D-158)"""
    return _hashed(sha)


def newest_of(path: str, body: Any) -> Newest | None:
    """The issues read's newest item, for the attribution read; None for another read or an
    empty list. Its digest is unchanged, so a kept precheck.json still matches"""
    if "/issues?" not in path or not body:
        return None
    number, updated = reduced(path, body)
    if isinstance(number, bool) or not isinstance(number, int) or not isinstance(updated, str):
        raise TypeError("the newest item's number must be an integer and its updated_at a string")
    return Newest(number, updated)


def read_one(path: str, kept: Kept | None, transport: Transport) -> Read:
    """One conditional read, compared with what was kept"""
    before = kept if kept is not None else Kept(path, None, None)
    status, etag, body = transport(path, before.etag)
    if status == NOT_MODIFIED and before.digest is not None:
        return Read(Kept(path, etag or before.etag, before.digest), False, True, False)
    if status == NOT_FOUND and path.endswith(LATEST):
        return Read(Kept(path, etag, NONE), before.digest != NONE, False, False)
    if status == OK:
        try:
            answer = json.loads(body)
            found = digest(path, answer)
            newest = newest_of(path, answer)
        except UNREADABLE:
            return Read(before, True, False, True)
        return Read(Kept(path, etag, found), found != before.digest, False, False, newest)
    return Read(before, True, False, True)  # a 304 with nothing kept is a failed read too


def precheck(reads: Sequence[str], kept: Sequence[Kept], transport: Transport) -> list[Read]:
    """Every read, in order, each against the entry kept for its path"""
    by_path = {k.path: k for k in kept}
    return [read_one(p, by_path.get(p), transport) for p in reads]


STATUS = re.compile(r"^HTTP/\S+ (\d{3})")
ETAG = re.compile(r"^etag:\s*(.+?)\s*$", re.IGNORECASE)


def parse_include(text: str) -> tuple[int, str | None, str]:
    """`gh api -i`'s output: the status line, the headers, a blank line, the body"""
    head, _, body = text.replace("\r\n", "\n").partition("\n\n")
    lines = head.splitlines()
    status = STATUS.match(lines[0]) if lines else None
    if status is None:
        return 0, None, text
    etag = next((m.group(1) for m in (ETAG.match(line) for line in lines[1:]) if m), None)
    return int(status.group(1)), etag, body


def gh_transport(cwd: str | None = None, env: dict[str, str] | None = None) -> Transport:
    """`gh api -i`, with If-None-Match when an ETag was kept; gh exits 1 on a 304 or a 404, so
    the status comes from its output, not its exit code. gh runs through gh_call.run, so
    `forge.call` (S-155-2, S-166-28), its ledger line naming this script as its caller"""

    def transport(path: str, etag: str | None) -> tuple[int, str | None, str]:
        cmd = ["gh", "api", "-i"]
        if etag is not None:
            cmd += ["-H", f"If-None-Match: {etag}"]
        where = None if cwd is None else Path(cwd)
        try:
            proc = gh_call.run(cmd + [path], where, env, caller=gh_call.script_caller(CALLER, env))
        except OSError as exc:  # gh missing: a failed read, so a move
            return 0, None, str(exc)
        return parse_include(proc.stdout)

    return transport


def kept_of(data: Any) -> list[Kept]:
    """--kept's list, as Kept.record writes each"""
    if not isinstance(data, list):
        raise ValueError("expected a list of reads")
    found = []
    for entry in data:
        if not isinstance(entry, dict) or set(entry) != {"path", "etag", "digest"}:
            raise ValueError("each read needs exactly path, etag, and digest")
        if not isinstance(entry["path"], str) or not all(
            v is None or isinstance(v, str) for v in (entry["etag"], entry["digest"])
        ):
            raise ValueError("path must be a string, etag and digest strings or null")
        found.append(Kept(entry["path"], entry["etag"], entry["digest"]))
    return found


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="precheck.py", description=(__doc__ or "").splitlines()[0])
    parser.add_argument("repo", metavar="owner/repo")
    parser.add_argument("--default", required=True, help="the default branch whose head is read")
    parser.add_argument("--workflow", action="append", default=[], help="a watched workflow's file (repeatable)")
    parser.add_argument("--kept", help="a JSON file of the reads kept last time")
    parser.add_argument("--json", action="store_true", help="print the reads as one JSON object")
    args = parser.parse_args(argv)
    kept: list[Kept] = []
    if args.kept is not None:
        with open(args.kept, encoding="utf-8") as handle:
            kept = kept_of(json.load(handle))
    found = precheck(paths(args.repo, args.default, args.workflow), kept, gh_transport())
    moved = [r.kept.path for r in found if r.moved]
    if args.json:
        reads = [r.kept.record() for r in found]
        print(json.dumps({"reads": reads, "moved": moved, "requests": len(found)}, indent=2))
    else:
        for r in found:
            print(f"{'MOVED' if r.moved else 'SAME '} {r.kept.path}")
    return 1 if moved else 0
