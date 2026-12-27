"""What gates a merge to the default branch, judged at a land level (spec 080, S-080-8 to S-080-13), for
`merge-checks`, `decide classify` and doctor's row"""

from collections.abc import Mapping
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.command_kind import coverage
from shipmill.domain.release.required_check import UNMATCHED, GatingCheck, Load, Reporter, reporters
from shipmill.ops.required_contexts import RulesReader, required_contexts
from shipmill.policy.autonomy import Autonomy

ROW = "merge-checks"
FIX = 'require one that runs tests, a type check, or a lint, or set [autonomy] land = "propose"'


def land_level(value: str) -> Autonomy:
    """A `--land` value, one of the levels"""
    try:
        return Autonomy(value)
    except ValueError:
        levels = ", ".join(level.value for level in Autonomy)
        raise ShipmillError(f"--land {value!r} isn't a level: use one of {levels}") from None


def _count(n: int) -> str:
    return f"{n} check" if n == 1 else f"{n} checks"


@dataclass(frozen=True, slots=True)
class Report:
    """The reading judged at a land level: a line per required check, then the summing line"""

    branch: str
    land: Autonomy
    checks: tuple[GatingCheck, ...]
    unrequired: tuple[Reporter, ...]
    unread: tuple[str, ...]

    @property
    def proving(self) -> tuple[GatingCheck, ...]:
        return tuple(c for c in self.checks if c.coverage.proves)

    def _facts(self) -> str:
        if not self.checks and self.unread:  # a read that failed may have held some
            return f"no required check was read; land is {self.land}"
        if not self.checks:
            return f"{self.branch} requires no status check; land is {self.land}"
        kinds = coverage(c for check in self.proving for job in check.jobs for c in job.reading.commands)
        if self.proving:
            proves = f"{len(self.proving)} {'proves' if len(self.proving) == 1 else 'prove'} ({kinds})"
        else:
            proves = f"none proves ({self._unproven()})"
        return f"{self.branch} requires {_count(len(self.checks))}; {proves}; land is {self.land}"

    def _unproven(self) -> str:
        return ", ".join(f"{c.label()} {c.coverage}" for c in self.checks)

    def _also(self) -> str:
        if not self.unrequired:
            return ""
        jobs_said = ", ".join(f"{job} ({coverage(job.reading.commands)})" for job in self.unrequired)
        return f"; these jobs run on pull requests and prove something: {jobs_said}"

    def last(self) -> tuple[str, str]:
        """The summing line's status and detail: a WARN for a read that failed, at every level;
        under act a WARN when nothing is required or nothing required proves; else a PASS"""
        if self.unread:
            return "WARN", f"{'; '.join(self.unread)}; the checks stay unjudged; {self._facts()}"
        if self.land is Autonomy.ACT and not self.checks:
            detail = (
                f"no status check is required on {self.branch}, so a pull request can merge on whichever checks"
                f" reported: {FIX}"
            )
            return "WARN", detail + self._also()
        if self.land is Autonomy.ACT and not self.proving:
            detail = (
                f"{self.branch} requires {_count(len(self.checks))} and none runs tests, a type check, a lint, or an"
                f" import-boundary check ({self._unproven()}): {FIX}"
            )
            return "WARN", detail + self._also()
        return "PASS", self._facts()

    def lines(self) -> list[tuple[str, str]]:
        return [("PASS", check.line()) for check in self.checks] + [self.last()]


def check_record(check: GatingCheck) -> dict[str, object]:
    found = check.coverage
    return {
        "context": check.required.context,
        "sources": list(check.required.sources),
        "jobs": [_job_record(job) for job in check.jobs],
        "kinds": [str(kind) for kind in found.kinds],
        "reads": str(found),
        "note": None if check.jobs else UNMATCHED,
    }


def _job_record(job: Reporter) -> dict[str, object]:
    return {
        "workflow": job.workflow,
        "job": job.job,
        "matrix": job.matrix,
        "commands": [{"text": c.text, "kind": str(c.kind)} for c in job.reading.commands],
        "actions": list(job.reading.actions),
    }


def unrequired_record(job: Reporter) -> dict[str, object]:
    """A job that runs on pull requests, proves something and is no required check"""
    kinds = coverage(job.reading.commands).kinds
    return {"workflow": job.workflow, "job": job.job, "kinds": [str(kind) for kind in kinds]}


def report(
    workflows: Mapping[str, str],
    scripts: Load,
    repo: str | None,
    branch: str,
    land: Autonomy,
    reader: RulesReader | None,
) -> Report:
    """What gates a merge to the branch, judged at the land level: the required contexts read
    through the reader (None: gh isn't installed) from repo (None: no GitHub origin), each matched
    to the jobs of the checkout's pull-request workflows, each text by its path. Reads only;
    writes nothing (S-080-16)"""
    contexts = required_contexts(reader, repo, branch)
    found = reporters(workflows, scripts)
    checks = tuple(GatingCheck(r, tuple(job for job in found if job.reports(r.context))) for r in contexts.required)
    matched = {job for check in checks for job in check.jobs}
    unrequired = tuple(job for job in found if job not in matched and coverage(job.reading.commands).proves)
    return Report(branch, land, checks, unrequired, contexts.unread)
