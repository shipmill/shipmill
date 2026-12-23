"""github-ship-watch's fleet file, the repos a person watches: `[[repos]]` tables (R-7). The old
`deprecations_report` holds its own copy, which goes with it in 4.6 (D-220 (2))"""

import tomllib
from collections.abc import Sequence
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import OWNER_NAME, RepoName

FLEET_KEYS = ("repo", "incident_label")  # the keys of a [[repos]] entry, as fleet.py reads it


def unique(repos: Sequence[RepoName]) -> tuple[RepoName, ...]:
    """The repos in order, each once, whatever its case"""
    seen: dict[str, RepoName] = {}
    for repo in repos:
        seen.setdefault(repo.key, repo)
    return tuple(seen.values())


def fleet_repos(path: Path) -> tuple[RepoName, ...]:
    """The repos of github-ship-watch's fleet file, in order, read as fleet.py reads it:
    [[repos]] tables of repo and an optional incident_label, nothing else, no repo twice"""
    if not path.is_file():
        raise ShipmillError(f"{path}: no such fleet file")
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ShipmillError(f"{path}: not TOML: {exc}") from None
    unknown = sorted(set(raw) - {"repos"})
    if unknown:
        raise ShipmillError(f"{path}: unknown key {unknown[0]!r}: a fleet file holds only [[repos]] tables")
    tables = raw.get("repos")
    if not isinstance(tables, list) or not tables:
        raise ShipmillError(f"{path}: no [[repos]]")
    repos = []
    for index, table in enumerate(tables):
        where = f"{path}: repos[{index}]"
        if not isinstance(table, dict):
            raise ShipmillError(f"{where} is not a table")
        extra = sorted(set(table) - set(FLEET_KEYS))
        if extra:
            raise ShipmillError(f"{where} has an unknown key {extra[0]!r}: only repo and incident_label")
        if "repo" not in table:
            raise ShipmillError(f"{where} has no repo")
        repo = table["repo"]
        if not isinstance(repo, str) or not OWNER_NAME.fullmatch(repo):
            raise ShipmillError(f"{where}: repo {repo!r} is not in owner/name form")
        label = table.get("incident_label")
        if label is not None and (not isinstance(label, str) or not label.strip()):
            raise ShipmillError(f"{where}: incident_label must be a non-empty string")
        repos.append(RepoName(repo))
    if len(unique(repos)) != len(repos):
        twice = next(r for i, r in enumerate(repos) if r.key in {s.key for s in repos[:i]})
        raise ShipmillError(f"{path}: lists {twice} twice")
    return tuple(repos)
