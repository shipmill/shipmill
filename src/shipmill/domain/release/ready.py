"""Whether a release commit is ready to tag: each check on what was read of it (`script release-ready`).
The changelog's checks assume Keep a Changelog"""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError

MANIFESTS = ("pyproject.toml", "Cargo.toml", "package.json")
GREEN = frozenset({"success", "skipped", "neutral"})
RELEASED = re.compile(r"^## \[(?!Unreleased\])([^\]]+)\](.*)$", re.MULTILINE)
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
VERSION = re.compile(r'^version\s*=\s*"([^"]+)"', re.MULTILINE)


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    passed: bool
    detail: str


@dataclass(frozen=True, slots=True)
class WorkflowRun:
    """A run on the commit; conclusion is None until it completes"""

    name: str
    status: str
    conclusion: str | None


@dataclass(frozen=True, slots=True)
class OpenPull:
    number: int
    title: str
    updated: str


def ci(runs: Sequence[WorkflowRun]) -> Check:
    """Every workflow run on the commit completed with success; none at all fails"""
    bad = [f"{r.name}={r.conclusion or r.status}" for r in runs if r.status != "completed" or r.conclusion not in GREEN]
    said = ", ".join(bad) or (f"{len(runs)} run(s) green" if runs else "no runs on this commit yet")
    return Check("ci", bool(runs) and not bad, said)


def manifest_version(text: str, path: str) -> str | None:
    """The top-level version a TOML or JSON manifest declares"""
    if not path.endswith(".json"):
        found = VERSION.search(text)
        return found[1] if found else None
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ShipmillError(f"{path} is not JSON: {exc}") from None
    version = value.get("version") if isinstance(value, dict) else None
    return version if isinstance(version, str) else None


def manifest(text: str, path: str, version: str) -> Check:
    declared = manifest_version(text, path)
    return Check("manifest", declared == version, f"{path}: version = {declared or '?'}")


def changelog(text: str, version: str) -> list[Check]:
    """The first released section is the version's and dated; a Breaking one says "not additive" in its
    summary; and the version has its compare link"""
    checks = []
    released = RELEASED.search(text)
    if released is None:
        checks.append(Check("changelog", False, "no released section"))
    else:
        dated = released[1] == version and DATE.search(released[2]) is not None
        checks.append(Check("changelog", dated, released[0]))
        section = re.split(r"^## \[", text[released.end() :], maxsplit=1, flags=re.MULTILINE)[0]
        checks.append(breaking(section))
    link = re.search(rf"^\[{re.escape(version)}\]: \S+", text, re.MULTILINE)
    checks.append(Check("links", link is not None, link[0] if link else f"no [{version}]: link"))
    return checks


def breaking(section: str) -> Check:
    if "### Breaking" not in section:
        return Check("breaking", True, "no Breaking section")
    if "not additive" in section.split("###", 1)[0].lower():
        return Check("breaking", True, "has Breaking; summary says not additive")
    return Check("breaking", False, "has Breaking but the summary doesn't say not additive")
