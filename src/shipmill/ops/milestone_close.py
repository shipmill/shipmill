"""What a stable release does to the milestone titled it, on a lane with close_milestone (spec 068)"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.hub_items import MilestoneIssues, OpenMilestone
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.milestone_writes import close_milestone_args, set_milestone_args
from shipmill.domain.release.version import PATTERN, Version
from shipmill.policy.settings import Settings


class MilestoneHub(Protocol):
    def open_milestones(self) -> list[OpenMilestone]: ...

    def milestone_issues(self, title: str) -> MilestoneIssues: ...

    def set_milestone(self, issue: int, milestone: int) -> None:
        """Put the issue in the milestone with GitHub's number for it"""
        ...

    def close_milestone(self, number: int) -> None: ...


@dataclass(frozen=True, slots=True)
class Rollover:
    """What the release did to the milestone titled a stable release, under close_milestone
    (spec 068): the Release run's summary line, empty when it read or wrote none worth saying;
    and when a read or write failed, the problem with the command that does the write, else
    empty. It runs in land.yml's milestone job, after the land job, so the release stands"""

    said: str = ""
    failed: str = ""


def close_milestone(policy: Settings, hub: Callable[[], MilestoneHub], lane: Lane, version: Version) -> Rollover:
    """Spec 068: after the land job released version, after its publish and the references it
    moves (D-50), roll the milestone titled it when the lane sets close_milestone. A pre-release,
    or a lane without the key, reads nothing from GitHub (S-068-5), so the job needs no
    `issues` grant there, and hub isn't asked for"""
    if not (policy.rule(lane).close_milestone and version.is_stable):
        return Rollover()
    return roll_milestone(hub(), version)


def _writer() -> str:
    """The command a failed milestone write names, as the App where it is set (D-14), in
    cli_command()'s form, since the milestone job has no `shipmill` on PATH (#236)"""
    return f"{cli_command()} gh"


def _command(args: tuple[str, ...]) -> str:
    return " ".join((_writer(), *args))


def roll_milestone(github: MilestoneHub, version: Version) -> Rollover:
    """Spec 068, D-95: close the open milestone titled the stable version, first moving its
    open issues to the open milestone titled the lowest stable version above it. With open
    issues and no such milestone it writes nothing, and spec 022's overtaken rename applies
    (S-022-10); with no open milestone titled the version it reads nothing more. Closed issues
    stay where they are. A read or a write that fails is returned, never raised"""
    title = str(version)
    try:
        found = github.open_milestones()
    except ShipmillError as exc:
        return Rollover(
            failed=f"milestone {title}: reading the open milestones failed, so it was left as it is: {exc};"
            f" `{cli_command()} milestones` names the milestone's fix once it reads"
        )
    own = next((m for m in found if m.title == title), None)
    if own is None:
        return Rollover()
    close = _command(close_milestone_args(own.number))
    if own.open_issues == 0:
        return _close(github, own, close, ())
    later = _next_milestone(found, version)
    if later is None:
        return Rollover(
            f"milestone {title} left open: it has open issues, and no open milestone is titled a stable version"
            " above it (spec 022 renames it once overtaken)"
        )
    try:
        listed = github.milestone_issues(title)
    except ShipmillError as exc:
        return Rollover(
            failed=f"milestone {title}: reading its issues failed, so none moved to {later.title} and it stays"
            f" open: {exc}; for each open issue N of {title} run"
            f" {_writer()} api -X PATCH repos/{{owner}}/{{repo}}/issues/N -F milestone={later.number}, then {close}"
        )
    moved: list[int] = []
    for issue in listed.open:
        try:
            github.set_milestone(issue.number, later.number)
        except ShipmillError as exc:
            move = _command(set_milestone_args(issue.number, later.number))
            return Rollover(
                _moved(title, moved, later, closed=False),
                f"milestone {title}: moving #{issue.number} to {later.title} failed, so {title} stays open: {exc};"
                f" run {move}, the same for each open issue left in {title}, then {close}",
            )
        moved.append(issue.number)
    return _close(github, own, close, tuple(moved), later)


def _next_milestone(found: list[OpenMilestone], version: Version) -> OpenMilestone | None:
    """The open milestone titled the lowest stable version above version, as str of the
    version spells it; a title that is no stable version is ignored"""
    above: list[tuple[Version, OpenMilestone]] = []
    for m in found:
        if not PATTERN.fullmatch(m.title):
            continue
        titled = Version.parse(m.title)
        if titled.is_stable and str(titled) == m.title and titled > version:
            above.append((titled, m))
    return min(above, key=lambda pair: pair[0])[1] if above else None


def _moved(title: str, moved: Sequence[int], later: OpenMilestone | None, closed: bool) -> str:
    """`milestone X closed`, with `; #12, #14 moved to Y` when issues moved"""
    said = f"milestone {title} closed" if closed else f"milestone {title} left open"
    if moved and later is not None:
        said += f"; {', '.join(f'#{n}' for n in moved)} moved to {later.title}"
    return said


def _close(
    github: MilestoneHub, own: OpenMilestone, close: str, moved: tuple[int, ...], later: OpenMilestone | None = None
) -> Rollover:
    try:
        github.close_milestone(own.number)
    except ShipmillError as exc:
        return Rollover(
            _moved(own.title, moved, later, closed=False) if moved else "",
            f"milestone {own.title}: closing it failed: {exc}; run {close}",
        )
    return Rollover(_moved(own.title, moved, later, closed=True))
