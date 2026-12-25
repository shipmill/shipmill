"""The files a pull request changes, as GitHub lists them for the merge gate. What the files API gave is
kept in the pull request's own read (`data`), so each judgment reads it once: `statuses`, `previous`, the
old paths of its renames, and `patch_of`"""

import json
from typing import Any

from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.gate.spec_text import SPEC_PATH
from shipmill.forge.gate_gh import api, gh


def all_files(data: dict[str, Any], number: int, repo: str | None) -> tuple[str, ...]:
    """Every file the pull request changes, each its path after the change: gh pr view lists the first 100,
    so past them the files API is read, which pages where `gh pr diff` refuses a diff over 300 files (#630)"""
    files: tuple[str, ...] = data["files"]
    if len(files) >= int(data.get("changedFiles") or 0):
        return files
    data["statuses"] = files_api(data, number, repo)
    return tuple(data["statuses"])


def files_api(data: dict[str, Any], number: int, repo: str | None) -> dict[str, str]:
    """Every file with its status (added, modified, renamed, ...). GitHub lists at most 3000, and a list
    short of changedFiles stops the gate rather than being judged"""
    changed = int(data.get("changedFiles") or 0)
    cmd, env = api(["--paginate", f"repos/{{owner}}/{{repo}}/pulls/{number}/files?per_page=100", "--jq", ".[]"], repo)
    entries = [json.loads(line) for line in gh(cmd, number, env).splitlines() if line.strip()]
    statuses = {str(e["filename"]): str(e["status"]) for e in entries}
    data["previous"] = tuple(str(e["previous_filename"]) for e in entries if e.get("previous_filename"))
    # a file's patch, None where GitHub omits it past its size limit; a pure rename changes no line (#1486)
    data["patch_of"] = {
        str(e["filename"]): str(e["patch"]) if "patch" in e else "" if e.get("changes") == 0 else None for e in entries
    }
    if len(statuses) < changed:
        raise GateError(
            f"#{number} changes {changed} files but GitHub lists {len(statuses)} (its files API stops at "
            "3000); the gate judges no partial list: review and land it by hand"
        )
    return statuses


def changed_paths(data: dict[str, Any], number: int, repo: str | None) -> tuple[str, ...]:
    """Every path the pull request changes, and each renamed file's old one (spec 085)"""
    data["files"] = all_files(data, number, repo)
    if "previous" not in data:
        data["statuses"] = files_api(data, number, repo)
    return (*data["files"], *data["previous"])


def added_specs(data: dict[str, Any], number: int, repo: str | None) -> tuple[str, ...]:
    """The spec files the pull request adds (spec 053)"""
    return _specs(data, number, repo, "added")


def modified_specs(data: dict[str, Any], number: int, repo: str | None) -> tuple[str, ...]:
    return _specs(data, number, repo, "modified")


def _specs(data: dict[str, Any], number: int, repo: str | None, status: str) -> tuple[str, ...]:
    """The spec files of a status. The files API is read only when a listed file has a spec's path, or gh pr
    view lists only part of the files, and not again"""
    if data.get("statuses") is None:
        files: tuple[str, ...] = data["files"]
        whole = len(files) >= int(data.get("changedFiles") or 0)
        if whole and not any(SPEC_PATH.fullmatch(f) for f in files):
            return ()
        data["statuses"] = files_api(data, number, repo)
    return tuple(f for f, found in data["statuses"].items() if found == status and SPEC_PATH.fullmatch(f))
