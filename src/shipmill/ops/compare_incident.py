"""What a compare of two releases' answers writes (spec 084): its deployment status, and for a difference no pull
request explains, an incident at once, with the rollback a failed health check makes"""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.answers import Difference, JsonPath
from shipmill.domain.release.caller import OPERATE_CALLER
from shipmill.domain.release.deployment import DeploymentState
from shipmill.domain.release.incident_issue import Incident, compare_incident_title
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.release_marks import Cause, IncidentMark, IncidentState
from shipmill.domain.release.tag import Tag
from shipmill.domain.release.version import Version
from shipmill.ops.observed import Observed
from shipmill.ops.operate_hub import OperateHub, Starts
from shipmill.ops.rollback import Rollback, roll_back
from shipmill.policy.autonomy import Hold
from shipmill.policy.environments import Probe as DeclaredProbe
from shipmill.policy.settings import Settings

_POINTERS_SHOWN = 10  # differing JSON pointers a compare incident names per probe
_POINTER_LIMIT = 120  # characters of one pointer it shows


@dataclass(frozen=True, slots=True)
class Compared:
    """What comparing the current deployment found, before anything is written: the status
    it writes, and the differences no pull request explains"""

    previous: Version
    state: DeploymentState
    description: str
    text: str  # for the summary, without what was written
    differences: tuple[tuple[DeclaredProbe, Difference], ...] = ()  # the unexplained ones


def _shown_path(path: str) -> str:
    """A probe's path as an incident shows it: without its query or fragment, which may carry
    a token, and with no backtick to break a code span"""
    return path.split("?", 1)[0].split("#", 1)[0].replace("`", "'")


def _shown_pointer(path: JsonPath) -> str:
    """A JSON pointer as an incident shows it: escaped as RFC 6901 writes it, on one line,
    capped, in a code span; the answer's keys and indices only, never a value"""
    if not path:
        return "the whole answer"
    text = "".join("/" + s.replace("~", "~0").replace("/", "~1") for s in path)
    text = "".join(c if c.isprintable() and c != "`" else "?" for c in text)
    if len(text) > _POINTER_LIMIT:
        text = text[: _POINTER_LIMIT - 3] + "..."
    return f"`{text}`"


def _difference_lines(compared: Compared, tag: Version) -> list[str]:
    """One line per probe whose answers differ, unexplained: its name, its path without the
    query, both statuses, at most ten differing pointers, and an array's lengths"""
    lines = []
    for probe, diff in compared.differences:
        after = "no HTTP answer" if diff.after is None else f"HTTP {diff.after}"
        line = (
            f"- `{probe.name}` (`{_shown_path(probe.path)}`): HTTP {diff.before} on {compared.previous.tag},"
            f" {after} on {tag.tag}"
        )
        if diff.pointers:
            sized = {p: (a, b) for p, a, b in diff.lengths}
            shown = []
            for pointer in diff.pointers[:_POINTERS_SHOWN]:
                lengths = f": {sized[pointer][0]} vs {sized[pointer][1]} items" if pointer in sized else ""
                shown.append(_shown_pointer(pointer) + lengths)
            more = len(diff.pointers) - _POINTERS_SHOWN
            line += f"; differs at {', '.join(shown)}" + (f", and {more} more" if more > 0 else "")
        elif diff.note and diff.after is not None:
            line += f"; {diff.note}"
        lines.append(line)
    return lines


def compare_incident_body(policy: Settings, seen: Observed, compared: Compared, rollback: Rollback) -> str:
    """A compare incident's body: the probes whose answers differ and how, never a value of
    either answer, since an incident is an issue anyone with read access sees"""
    assert seen.tag is not None
    env = seen.env.name
    lanes = ", ".join(str(lane) for lane in Lane if lane in policy.blocker_lanes)
    lines = [
        IncidentMark(env, rollback.state, tag=seen.tag, to=rollback.to, cause=Cause.COMPARE).pair(),
        f"**{env}** answers differently on **{seen.tag.tag}** than on **{compared.previous.tag}**, the release"
        " before it, and no pull request merged between them names these probes on a `Changes answers:` line.",
        "",
        *_difference_lines(compared, seen.tag),
        "",
        f"**Rollback**: {rollback.text}.",
    ]
    if rollback.how:
        lines += ["", *rollback.how]
    passes = "that passes its health check" if seen.env.health is not None else "whose deployment reaches success"
    lines += [
        "",
        f"While this issue is open, the {lanes} lanes don't release: the `{policy.operate.incident_label}`"
        " label holds them like the blocker label. Close it once resolved, by hand or with a hotfix pull"
        f' request\'s "Fixes #N". shipmill comments here once {env} runs a tag other than {seen.tag.tag} {passes},'
        " and doesn't roll back a second time if the rollback fails its checks too.",
    ]
    return "\n".join(lines) + "\n"


def _compare_incident(
    policy: Settings,
    github: OperateHub,
    dispatcher: Starts,
    seen: Observed,
    compared: Compared,
    tags: Sequence[Tag],
    known: Sequence[Incident],
    hold: Hold,
    dry_run: bool,
) -> Rollback | str:
    """Open the environment's incident for answers that differ, at once, and roll back as a
    failed health check does; comment on the tag's open incident instead of opening another.
    What it did, or the rollback it made or tried"""
    assert seen.tag is not None
    env = seen.env.name
    would = "would " if dry_run else ""
    opened = [i for i in known if i.env == env and i.tag == seen.tag and not i.issue.closed]
    if opened:
        incident = opened[0]
        # an incident healthy again is rolled back for this as for a failed check; any other
        # has its rollback made, proposed, or stopped already
        rollback = (
            roll_back(policy, github, dispatcher, seen, tags, hold, dry_run)
            if incident.state is IncidentState.HEALTHY
            else None
        )
        if not dry_run:
            text = [f"{env} answers differently on {seen.tag.tag} than {compared.previous.tag}.", ""]
            text += _difference_lines(compared, seen.tag)
            if rollback is not None:
                text += ["", f"**Rollback**: {rollback.text}.", *(("", *rollback.how) if rollback.how else ())]
            github.comment_issue(incident.number, "\n".join(text))
            state, to = (rollback.state, rollback.to) if rollback is not None else (incident.state, incident.to)
            github.update_issue(incident.number, incident.issue.title, incident.moved(state, to, Cause.COMPARE))
        did = f"{would}comment on incident #{incident.number}: answers differently"
        return did if rollback is None else replace(rollback, text=f"{did}; {rollback.text}")
    rollback = roll_back(policy, github, dispatcher, seen, tags, hold, dry_run)
    if dry_run:
        return replace(rollback, text=f"would open an incident; {rollback.text}")
    fix = f"grant `issues: write` to the job that calls operate.yml in {OPERATE_CALLER}"
    try:
        number = github.create_issue(
            compare_incident_title(env, seen.tag, compared.previous),
            compare_incident_body(policy, seen, compared, rollback),
            (policy.operate.incident_label,),
        )
    except ShipmillError as exc:
        raise ShipmillError(f"{exc}; if GitHub refused it (403): {fix}") from exc
    return replace(rollback, text=f"opened incident #{number}; {rollback.text}")


def mark_compared(
    policy: Settings,
    github: OperateHub,
    dispatcher: Starts,
    seen: Observed,
    compared: Compared,
    tags: Sequence[Tag],
    known: Sequence[Incident],
    hold: Hold,
    dry_run: bool,
) -> Rollback | str:
    """Write the compare's status, and for a difference no pull request explains, its incident
    first: if opening it fails, the next run compares again and tries again. What it did, or the
    rollback its incident made or tried, whose refusal ends the run in exit 2"""
    assert seen.current is not None
    mark = "would mark" if dry_run else "marked"
    marked = f"{compared.text}, {mark} {compared.state}"
    did: Rollback | str | None = None
    if compared.state is DeploymentState.FAILURE:
        did = _compare_incident(policy, github, dispatcher, seen, compared, tags, known, hold, dry_run)
    if not dry_run:
        github.create_deployment_status(seen.current.id, compared.state, compared.description)
    if isinstance(did, Rollback):
        return replace(did, text=f"{marked}; {did.text}")
    return marked if did is None else f"{marked}; {did}"
