"""The failing tests of a GitHub Actions run, per job, read from the log of its failed steps: the tests' names,
their assertion lines, and pytest's summary"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

HEADER = re.compile(r"_+ (test\S*) _+")  # pytest pads a long name with a single "_"
FAILED_LINE = re.compile(r"FAILED (\S+)")
ERROR_LINE = re.compile(r"E {2,}(.*)")
LOCATION = re.compile(r"(\S+\.py:\d+): (\w+)")
SUMMARY = re.compile(r"=+ (.*\b(?:failed|error|errors)\b.*) =+")
TIMESTAMP = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+Z ?")
MAX_ERROR_LINES = 4  # the assertion lines kept of one test


@dataclass(frozen=True, slots=True)
class JobFailures:
    """A job's failing tests, what the log says of them, and pytest's summary lines"""

    job: str
    tests: tuple[str, ...]
    details: tuple[str, ...]
    summary: tuple[str, ...]


@dataclass
class _Read:
    tests: list[str] = field(default_factory=list)
    details: list[str] = field(default_factory=list)
    summary: list[str] = field(default_factory=list)
    shown: dict[str, int] = field(default_factory=dict)  # each test's assertion lines kept
    current: str | None = None

    def line(self, text: str) -> None:
        if m := HEADER.fullmatch(text):
            self.tests.append(m[1])
            self.current = m[1]
            self.details.append(f"[{m[1]}]")
        elif m := FAILED_LINE.match(text):
            if not any(m[1].endswith(test) for test in self.tests):
                self.tests.append(m[1])
        elif (m := ERROR_LINE.fullmatch(text)) and self.current is not None and m[1].strip():
            kept = self.shown.get(self.current, 0)
            if kept < MAX_ERROR_LINES:
                self.shown[self.current] = kept + 1
                self.details.append(f"  E {m[1].strip()}")
        elif m := LOCATION.fullmatch(text):
            self.details.append(f"  at {m[1]} ({m[2]})")
        elif m := SUMMARY.fullmatch(text):
            self.summary.append(m[1])


def failures(log: Iterable[str]) -> tuple[JobFailures, ...]:
    """The jobs of the log with a failing test or a summary, in its order; a line of the log is its job, its
    step and its text, tab-separated, and any other line is passed over"""
    jobs: dict[str, _Read] = {}
    for raw in log:
        parts = raw.split("\t", 2)
        if len(parts) == 3:
            jobs.setdefault(parts[0], _Read()).line(TIMESTAMP.sub("", parts[2]).rstrip())
    return tuple(
        JobFailures(job, tuple(read.tests), tuple(read.details), tuple(read.summary))
        for job, read in jobs.items()
        if read.tests or read.summary
    )
