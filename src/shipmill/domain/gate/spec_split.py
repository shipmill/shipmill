"""The split of an approved spec into build issues (specs 013, 099 and 160): which criteria each issue
delivers, the issues it depends on, and its title and body"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.spec_format import ASSIGNED, Spec
from shipmill.domain.grammar import OWNER_NAME
from shipmill.domain.items import item_marks

EDGE = re.compile(r"(\d+):(\d+)")


@dataclass(frozen=True, slots=True)
class SplitIssue:
    """A build issue to file: its key, its text, the criteria it delivers, the keys it depends on, the line
    of the spec's Issues section that names it, by key until it has a number, and its milestone"""

    key: str
    title: str
    body: str
    criteria: tuple[str, ...]
    depends_on: tuple[str, ...]
    issues_line: str
    milestone: str | None = None


def criterion_number(spec: Spec, name: str) -> int:
    """A criterion named as 3 or S-007-3"""
    text = name.strip()
    full = ASSIGNED.match(text)
    if full and int(full.group(1)) == spec.number:
        return int(full.group(2))
    if text.isdigit():
        return int(text)
    raise ShipmillError(f"a criterion of {spec.id} is named k or {spec.id}-k, got {text!r}")


def groups_of(spec: Spec, groups: Sequence[str], unassigned: list[int], assigned: Mapping[int, str]) -> list[list[int]]:
    """Each --group's criterion numbers (default: every unassigned criterion in one), each
    unassigned criterion in exactly one"""
    chosen = [[criterion_number(spec, n) for n in g.split(",") if n.strip()] for g in groups] or [unassigned]
    known = {c.number for c in spec.criteria}
    dropped = {c.number for c in spec.criteria if c.dropped}
    seen: dict[int, int] = {}
    for k, group in enumerate(chosen, 1):
        if not group:
            raise ShipmillError(f"--group {k} names no criteria")
        for number in group:
            if number not in known:
                raise ShipmillError(f"--group {k}: {spec.id} has no criterion {spec.id}-{number}")
            if number in dropped:
                raise ShipmillError(f"--group {k}: {spec.id}-{number} is dropped; no build issue delivers it")
            if number in assigned:
                raise ShipmillError(f"--group {k}: {spec.id}-{number} is already in {assigned[number]}")
            if number in seen:
                raise ShipmillError(f"{spec.id}-{number} is in both --group {seen[number]} and --group {k}")
            seen[number] = k
    left = [n for n in unassigned if n not in seen]
    if left:
        raise ShipmillError(f"{', '.join(f'{spec.id}-{n}' for n in left)} in no --group; each criterion needs one")
    return chosen


def dependencies(after: Sequence[str], count: int) -> dict[int, list[int]]:
    """Each build issue (1..count) to the earlier ones it depends on, from --after B:A"""
    depends: dict[int, list[int]] = {k: [] for k in range(1, count + 1)}
    for edge in after:
        match = EDGE.fullmatch(edge.strip())
        if match is None:
            raise ShipmillError(f"--after is B:A (build issue B depends on A, numbered as the groups), got {edge!r}")
        later, earlier = int(match.group(1)), int(match.group(2))
        if later not in depends or earlier not in depends:
            raise ShipmillError(f"--after {edge}: the groups are numbered 1 to {count}")
        if earlier >= later:
            raise ShipmillError(
                f"--after {edge}: a build issue depends only on an earlier group; give them in build order"
            )
        if earlier not in depends[later]:
            depends[later].append(earlier)
    return {k: sorted(v) for k, v in depends.items()}


def task_graph(
    spec: Spec, groups: Sequence[str], after: Sequence[str], repo: str | None, milestone: str | None = None
) -> tuple[SplitIssue, ...]:
    """The build issues proposed for an approved spec's criteria that no build issue has yet,
    in the order to file them. Each names the keys of the ones it depends on, which the session
    links as blocked-by relations once filed (spec 160: no Depends on line), its Issues line
    names it by key, {B1}, until it has a number, and it carries the feature issue's milestone
    when one is given. Each body opens with the `item builds=` pair the triage read reads (spec
    160), its prose line under it for people"""
    if spec.status != "approved":
        raise ShipmillError(f"{spec.id} is {spec.status or 'without a status'}; only an approved spec is split")
    if repo is not None and OWNER_NAME.fullmatch(repo) is None:
        raise ShipmillError(f"--repo must be owner/repo, got {repo!r}")
    if milestone is not None and (not milestone.strip() or milestone != milestone.strip() or "\n" in milestone):
        raise ShipmillError(
            f"--milestone must be a milestone's title, one line without outer spaces, got {milestone!r}"
        )
    assigned = {n: issue.ref for issue in spec.issues for n in issue.criteria}
    unassigned = [c.number for c in spec.criteria if c.number not in assigned and not c.dropped]
    chosen = groups_of(spec, groups, unassigned, assigned)
    depends = dependencies(after, len(chosen))
    texts = {c.number: c.text for c in spec.criteria}
    prefix = repo or ""
    issues = []
    for k, group in enumerate(chosen, 1):
        ids = [f"{spec.id}-{n}" for n in group]
        body = [
            item_marks.pair(repo or item_marks.HOME, builds=spec.path.as_posix()),
            f"Builds part of spec {spec.id}, `{spec.path.as_posix()}`: the acceptance criteria below. Each needs a "
            f"test that names its id (`test_s{spec.number:03d}_<k>_...`, or a `proves: {ids[0]}` comment line).",
            "",
            *(f"- {spec.id}-{n}: {texts[n]}" for n in group),
        ]
        issues.append(
            SplitIssue(
                key=f"B{k}",
                title=f"{spec.title} ({', '.join(ids)})",
                body="\n".join(body) + "\n",
                criteria=tuple(ids),
                depends_on=tuple(f"B{d}" for d in depends[k]),
                issues_line=f"- {prefix}#{{B{k}}}: {', '.join(ids)}",
                milestone=milestone,
            )
        )
    return tuple(issues)


def unsplit(spec: Spec) -> bool:
    """Whether a criterion still wants a build issue: none lists it and no change dropped it"""
    return any(not c.dropped and all(c.number not in i.criteria for i in spec.issues) for c in spec.criteria)
