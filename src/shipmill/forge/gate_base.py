"""What the merge gate reads of a pull request's base branch: its head's checks (D-75) and whether the pull
request's head lacks its tip (#1944)"""

import json
from collections.abc import Callable
from dataclasses import dataclass

from shipmill.domain.gate.check_entries import CheckEntry
from shipmill.domain.gate.documentation import builds_spec, documentation
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.gate.verdict_inputs import unkeyed
from shipmill.forge.check_reads import head_checks, not_released
from shipmill.forge.gate_gh import api, gh

GAINED = (
    "[(.files // [])[] | [.filename, .previous_filename,"
    ' (if (.filename | startswith("docs/specs/")) then .patch else null end)]]'
)
"""The files GitHub's compare lists, each its path, a renamed file's old path or null, and its patch or
null, read only under docs/specs/, where `builds_spec` reads it (#2406)"""
COMPARE_FILES_CAP = 300


@dataclass(frozen=True, slots=True)
class BaseRead:
    """A base branch's head commit, the checks that count (a release job left out, #1485) and every check
    read, which GitHub's rollup of the head counts too, so the verdict key compares that rollup with them
    (#3076 N-1)"""

    sha: str
    entries: tuple[CheckEntry, ...]
    read: tuple[CheckEntry, ...]


def base_head(branch: str, number: int, repo: str | None, release_workflows: Callable[[], frozenset[str]]) -> BaseRead:
    """The base branch's head and its checks, for pull request number; release_workflows are the config's,
    asked for only once a check failed"""

    def read(args: list[str]) -> str:
        cmd, env = api(args, repo)
        return gh(cmd, number, env)

    head = head_checks(branch, read)
    return BaseRead(head.sha, not_released(head.entries, release_workflows, read), head.entries)


def behind(branch: str, tip: str, head: str, number: int, repo: str | None) -> str:
    """The `behind:` line when head lacks tip, the base branch's current head, else "": GitHub's count of the
    tip's commits the head lacks. A compare that isn't a count stops the gate, so no head reads READY on it.
    A head behind only by documentation reads as current (D-151)"""
    cmd, env = api([f"repos/{{owner}}/{{repo}}/compare/{tip}...{head}", "--jq", ".behind_by"], repo)
    out = gh(cmd, number, env).strip()
    if not out.isascii() or not out.isdigit():
        raise GateError(f"GitHub's compare of {branch}@{tip[:7]} with the head {head[:7]} is not a count: {out!r}")
    if not int(out) or docs_since(tip, head, number, repo):
        return ""
    return f"the head lacks origin/{branch} at {tip[:7]}"


def docs_since(tip: str, head: str, number: int, repo: str | None) -> bool:
    """Whether every file the base changed since the head's merge-base with it is documentation, a renamed
    file's old path too, and none a spec it sets to built (D-151, #2406). A list of 300 files may be cut, and
    an empty list or one that can't be read shows nothing, so each reads as code"""
    cmd, env = api([f"repos/{{owner}}/{{repo}}/compare/{head}...{tip}", "--jq", GAINED], repo)
    try:
        entries = json.loads(gh(cmd, number, env))
    except json.JSONDecodeError:
        return False
    if not isinstance(entries, list) or not entries:
        return False
    if len(entries) >= COMPARE_FILES_CAP:
        unkeyed(f"a compare of {len(entries)} files, which may be cut")  # S-159-3
        return False
    return all(_documented(entry) for entry in entries)


def _documented(entry: object) -> bool:
    if not isinstance(entry, list) or len(entry) != 3 or not isinstance(entry[0], str) or not entry[0]:
        return False
    path, previous, patch = entry
    if not isinstance(previous, str | None) or not isinstance(patch, str | None):
        return False
    return all(documentation(name) for name in (path, previous) if name) and not builds_spec(path, patch)
