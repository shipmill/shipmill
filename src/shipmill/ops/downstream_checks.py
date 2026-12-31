"""What `downstream start` and `downstream collect` share (spec 032): the library's repository as they read
and write it, and a check that has ended"""

from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.downstream import CheckRun, Conclusion, Pull, Status, Written, check_name
from shipmill.policy.downstream import Downstream


class Library(Protocol):
    """The library's repository, as its workflow's own token reaches it"""

    def pull(self, number: int) -> Pull: ...

    def read_check(self, sha: str, name: str) -> Written | None:
        """The check with the name that a workflow's token wrote on the commit, the newest when there are
        several; None when there is none"""
        ...

    def create_check(self, sha: str, check: CheckRun) -> int: ...

    def update_check(self, check_id: int, check: CheckRun) -> None: ...

    def dispatch_collect(self, ref: str, pr: int, sha: str) -> None:
        """Start the library's caller on ref with pr and collect=sha, and sha=sha when the
        caller on ref declares the sha input"""
        ...


def ended(
    d: Downstream, conclusion: Conclusion, title: str, summary: str, details_url: str = "", mark: bool = True
) -> CheckRun:
    """A completed check: a report-only downstream's is neutral, its title marked so unless
    mark is False"""
    if d.report_only:
        shown = f"report-only: {title}" if mark else title
        return CheckRun(
            check_name(d.name), Status.COMPLETED, Conclusion.NEUTRAL, shown, summary, details_url=details_url
        )
    return CheckRun(check_name(d.name), Status.COMPLETED, conclusion, title, summary, details_url=details_url)


def put(library: Library, sha: str, check: CheckRun) -> int:
    """Update the check a workflow already wrote on the commit with that name, else create
    it, so a rerun never adds a second"""
    found = library.read_check(sha, check.name)
    if found is None:
        return library.create_check(sha, check)
    library.update_check(found.id, check)
    return found.id


def named(name: str, exc: ShipmillError) -> ShipmillError:
    """The error to exit 2 with for a downstream's failure: a plain ShipmillError gains the check's name, and
    a narrower kind is kept as it is, so whatever reads its type still reads it"""
    if type(exc) is ShipmillError:
        return ShipmillError(f"{name}: {exc}", exc.fix)
    return exc


def ref_text(d: Downstream) -> str:
    return d.ref if d.ref is not None else "its default branch"
