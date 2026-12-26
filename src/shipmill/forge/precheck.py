"""The pre-check's reads of GitHub (spec 103, Part 1): conditional REST reads, each reduced to a digest of the
fields that matter, so a tick tells whether anything moved without a GraphQL query.

Each read sends If-None-Match with the ETag GitHub gave last time. A 304 is no move; a 200 is a move only
when its digest differs from the kept one, so a new ETag over the same content is none; a failed read
(anything but 200, 304, and the latest release's 404) is a move, and keeps the kept entry. The reads, in order:

- `repos/{repo}/issues?state=all&sort=updated&direction=desc&per_page=1`: the newest item's number and updated_at
- `repos/{repo}/git/ref/heads/{default}`: the head SHA
- `repos/{repo}/releases/latest`: the tag, or none on a 404
- `repos/{repo}/actions/workflows/{file}/runs?per_page=10`, one per watched workflow: each run's id, status and
  conclusion
- `repos/{repo}/actions/runs?per_page=10`: total_count, and each run's id, status and conclusion

The digest rules live here alone. Lifted from `scripts/precheck.py` (spec 173, slice 12)"""

import json
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from shipmill.domain.gate.precheck import HEAD_READ, LATEST, Answered, KeptRead, Read, Transport, digest_of
from shipmill.forge import gh_call
from shipmill.forge.tick_read import TickReads

CALLER = "precheck.py"  # S-155-2: the caller its gh calls' ledger lines name
RUNS = 10  # the newest runs each runs read asks for
NOT_MODIFIED = 304
OK = 200
UNAUTHORIZED = 401
NOT_FOUND = 404
NONE = "none"  # what the latest release's 404 keeps, and an empty issue list reduces to
UNREADABLE = (ValueError, KeyError, TypeError, IndexError)  # a 200 answer of another shape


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
        if not body:
            return NONE
        number, updated = body[0]["number"], body[0]["updated_at"]
        if not isinstance(number, int) or not isinstance(updated, str):
            raise ValueError("the newest issue has no number or time")
        return [number, updated]
    if HEAD_READ in path:
        return body["object"]["sha"]
    if path.endswith(LATEST):
        return body["tag_name"]
    if "/actions/workflows/" in path:
        return _runs(body)
    if "/actions/runs" in path:
        return [body["total_count"], _runs(body)]
    raise ValueError(f"no digest rule for {path}")


def digest(path: str, body: Any) -> str:
    """The digest of a 200 answer's fields that matter"""
    return digest_of(reduced(path, body))


def read_one(path: str, kept: KeptRead | None, transport: Transport) -> Read:
    """One conditional read, compared with what was kept"""
    before = kept if kept is not None else KeptRead(path, None, None)
    status, etag, body = transport(path, before.etag)
    if status == NOT_MODIFIED and before.digest is not None:
        return Read(KeptRead(path, etag or before.etag, before.digest), False, True, False)
    if status == NOT_FOUND and path.endswith(LATEST):
        return Read(KeptRead(path, etag, NONE), before.digest != NONE, False, False)
    if status == OK:
        try:
            found = digest(path, json.loads(body))
        except UNREADABLE:
            return Read(before, True, False, True)
        return Read(KeptRead(path, etag, found), found != before.digest, False, False)
    return Read(before, True, False, True)  # a 304 with nothing kept is a failed read too


def read_all(paths: Sequence[str], kept: Sequence[KeptRead], transport: Transport, at_once: int = 1) -> list[Read]:
    """Every read, in order, each against the entry kept for its path; at_once of them run together (#2482)"""
    by_path = {k.path: k for k in kept}
    with ThreadPoolExecutor(max_workers=at_once) as pool:
        return list(pool.map(lambda path: read_one(path, by_path.get(path), transport), paths))


def parse_include(text: str) -> Answered:
    """`gh api -i`'s output: the status line, the headers, a blank line, the body. Anything else is no answer"""
    head, _, body = text.replace("\r\n", "\n").partition("\n\n")
    first, *lines = head.split("\n")
    protocol, _, status = first.partition(" ")
    code = status[:3]
    if not protocol.startswith("HTTP/") or len(code) < 3 or not (code.isascii() and code.isdigit()):
        return 0, None, text
    headers = (line.partition(":") for line in lines)
    etag = next((value.strip() for name, _, value in headers if name.lower() == "etag" and value.strip()), None)
    return int(code), etag, body


def gh_transport(cwd: str | None = None, env: dict[str, str] | None = None) -> Transport:
    """`gh api -i`, with If-None-Match when an ETag was kept; gh exits 1 on a 304 or a 404, so
    the status comes from its output, not its exit code. gh runs through gh_call.run, so
    `forge.call` (S-155-2, S-166-28), its ledger line naming this script as its caller"""

    def transport(path: str, etag: str | None) -> Answered:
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


def through_tick(workspace: Path, reads: TickReads) -> Transport:
    """`gh api -i` in the checkout, in the environment reads gives each read (S-093-1). A read GitHub
    refuses (401) is run once more when reads moved on from its token (#2482: the cached read token was
    refused and reads minted anew), so a refused token fails neither the pre-check nor the ticks after it;
    its kept ETag then answers 200"""

    def once(path: str, etag: str | None, env: Mapping[str, str] | None) -> Answered:
        return gh_transport(str(workspace), None if env is None else dict(env))(path, etag)

    def transport(path: str, etag: str | None) -> Answered:
        env = reads.env()
        found = once(path, etag, env)
        if found[0] == UNAUTHORIZED and reads.refused(env):
            return once(path, etag, reads.env())
        return found

    return transport
