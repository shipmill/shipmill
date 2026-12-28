"""The major version a repository's workflows pin of shipmill's reusable workflows,
`uses: shipmill/shipmill/.github/workflows/<name>.yml@v0`. An exact tag, a commit or a branch is a
choice of the repository's own and is no pin here"""

import re
from collections.abc import Mapping
from dataclasses import dataclass

from shipmill.domain.release.version import Version
from shipmill.domain.release.workflow_file import calls, jobs

_CALLED = re.compile(
    r"(?P<head>shipmill/shipmill/\.github/workflows/(?P<file>[\w.-]+\.ya?ml)@v)(?P<major>[0-9]+)", re.IGNORECASE
)
_USES = re.compile(r"""^(?P<key>\s+(?P<quote>["']?)uses(?P=quote):.*?)""" + _CALLED.pattern, re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Pin:
    path: str  # the calling workflow's
    job: str
    file: str  # shipmill's workflow it calls, such as land.yml
    major: int

    def __str__(self) -> str:
        return f"{self.path} job {self.job} calls {self.file}@v{self.major}"


def pinned_major(running: Version) -> int:
    """The major version whose tag a workflow written by running pins: its own, and the one before for a
    pre-release of X.0.0, whose tag `vX` isn't there yet"""
    first = running.minor == running.patch == 0 and (running.pre is not None or running.dev is not None)
    return max(running.major - 1, 0) if first else running.major


def pins(workflows: Mapping[str, str]) -> tuple[Pin, ...]:
    """The pins of the workflow files, each text by its path"""
    return tuple(
        Pin(path, job.id, found["file"], int(found["major"]))
        for path, text in workflows.items()
        for job in jobs(text)
        if (found := _CALLED.fullmatch(calls(text, job) or "")) is not None
    )


def raised(text: str, major: int) -> str:
    """A workflow's text with each pin below major moved to it, every other byte kept"""
    lines = text.splitlines(keepends=True)
    for job in jobs(text):
        called = _CALLED.fullmatch(calls(text, job) or "")
        if called is None or int(called["major"]) >= major:
            continue
        for at in range(job.start, job.end - 1):  # the lines under the job's own, which is 1-based
            found = _USES.match(lines[at])
            if found is not None:
                lines[at] = f"{found['key']}{found['head']}{major}{lines[at][found.end() :]}"
                break
    return "".join(lines)
