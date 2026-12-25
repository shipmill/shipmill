"""The merge gate's cheap poll between two judgments of --wait (#2790): GitHub answers a conditional read of
an unchanged resource 304 Not Modified, which spends no rate limit"""

import json
import urllib.parse
from collections.abc import Iterable
from dataclasses import dataclass, field

from shipmill.forge.gate_gh import api, gh_run

NOT_MODIFIED = 304
PROBE_PAGE = 100  # a list of check runs or statuses longer than its page always reads as moved


@dataclass
class Probe:
    """A conditional GET of each pull request, its head's check runs and commit statuses, and each base branch
    head's, with the ETag of the last answer. The call before each judgment takes the ETags it is compared
    with, so no change after it is missed. An answer that is no 304 to a held ETag reads as moved: a change, a
    failed read (which the judgment then reads and reports), or a list longer than one page, whose ETag covers
    its first page alone"""

    repo: str | None
    etags: dict[str, str] = field(default_factory=dict)
    pulls: dict[int, tuple[str, str]] = field(default_factory=dict)
    """Each pull request's head sha and base branch, from its read"""

    def read(self, path: str) -> tuple[bool, object]:
        """Whether path moved since its held ETag, and its answer's body when it was read whole"""
        etag = self.etags.pop(path, None)
        cmd, env = api([*(["-H", f"If-None-Match: {etag}"] if etag is not None else []), path], self.repo)
        proc = gh_run(cmd, env)
        status = getattr(proc, "status", None)  # gh_call's Response: a single-page read runs with --include
        if etag is not None and status == NOT_MODIFIED:
            self.etags[path] = etag
            return False, None
        if status != 200:
            return True, None
        try:
            body = json.loads(proc.stdout)
        except ValueError:
            return True, None
        listed = body.get("check_runs", body.get("statuses")) if isinstance(body, dict) else None
        whole = not isinstance(listed, list) or len(listed) >= int(body.get("total_count") or 0)
        found = getattr(proc, "headers", {}).get("etag")
        if whole and isinstance(found, str) and found:
            self.etags[path] = found
        return True, body

    def moved(self, numbers: Iterable[int]) -> bool:
        """Whether any pull request, or a head or base branch head's checks, changed since the last call:
        every one is read, so each holds its newest ETag for the next"""
        changed = False
        for number in numbers:
            moved, body = self.read(f"repos/{{owner}}/{{repo}}/pulls/{number}")
            changed = changed or moved
            head = body.get("head") if isinstance(body, dict) else None
            base = body.get("base") if isinstance(body, dict) else None
            sha = head.get("sha") if isinstance(head, dict) else None
            ref = base.get("ref") if isinstance(base, dict) else None
            if isinstance(sha, str) and isinstance(ref, str):
                self.pulls[number] = (sha, ref)
            elif moved:
                self.pulls.pop(number, None)
        for commit in sorted({name for pull in self.pulls.values() for name in pull}):
            at = urllib.parse.quote(commit, safe="")
            for listing in ("check-runs", "status"):
                moved, _ = self.read(f"repos/{{owner}}/{{repo}}/commits/{at}/{listing}?per_page={PROBE_PAGE}")
                changed = changed or moved
        return changed
