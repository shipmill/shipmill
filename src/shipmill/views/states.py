"""`states`' view: the windows counted, a line per repo with the records it counted, and the table of
each triage state's hands and reads, summed over the repos and hosts (S-129-8). The sums and the
labels are the text's alone, so they live here, not in `states`' helper (spec 170 section 4)"""

import datetime as dt
from collections.abc import Sequence

from shipmill.commands.states import Source, States, Summed, Tally
from shipmill.domain.items.triage_states import states
from shipmill.views.base import View

HEADS = ("STATE", "HANDS", "NO SUBJECTS", "SUBJECTS", "READS", "PEAK", "REPOS")
UNSTATED = ("SPEC_UNSPLIT",)  # the walk's tier 6 kinds that are no triage state, by name


def utc(when: dt.datetime) -> str:
    return when.astimezone(dt.UTC).strftime("%Y-%m-%d %H:%M UTC")


def triage_rows() -> tuple[str, ...]:
    """S-129-8: every triage state of triage_state.py, in its table's order, then every kind of the
    walk's tier 6 that is no triage state"""
    return tuple(states()) + UNSTATED


def earliest(a: dt.datetime | None, b: dt.datetime | None) -> dt.datetime | None:
    return b if a is None else a if b is None else min(a, b)


def latest(a: dt.datetime | None, b: dt.datetime | None) -> dt.datetime | None:
    return b if a is None else a if b is None else max(a, b)


def summed(sources: Sequence[Source]) -> tuple[Summed, ...]:
    """Each repo once, in the order the sources name them, its counts summed over them"""
    found: dict[str, Summed] = {}
    for source in sources:
        for r in source.repos:
            was = found.get(r.repo.key, Summed(r.repo, (), None, None, (), {}))
            rows = dict(was.rows)
            for name, tally in r.kinds.items():
                rows[name] = rows.get(name, Tally()).plus(tally)
            found[r.repo.key] = Summed(
                was.repo,
                (*was.hosts, source.host),
                earliest(was.first, r.first),
                latest(was.last, r.last),
                was.samples if r.sample is None else (*was.samples, (source.host, r.sample)),
                rows,
            )
    return tuple(found.values())


def names(sources: Sequence[Source]) -> tuple[str, ...]:
    """S-129-8: the table's rows, every triage state and tier 6 kind first, then any other the
    records named, sorted"""
    fixed = triage_rows()
    more = sorted({name for s in sources for r in s.repos for name in r.kinds} - set(fixed))
    return fixed + tuple(more)


def label(r: Summed, across: bool) -> str:
    """A repo's name, with the hosts it was counted on when an --add file brought another host"""
    return f"{r.repo} (on {', '.join(str(h) for h in r.hosts)})" if across else str(r.repo)


def sampled(r: Summed, across: bool) -> str:
    where = (f" on {host}" if across else "" for host, _ in r.samples)
    return ("; " if across else ", ").join(
        f"one sample{on} at {utc(at)}" for on, (_, at) in zip(where, r.samples, strict=True)
    )


def rows(sources: Sequence[Source]) -> list[tuple[str, Tally, tuple[str, ...]]]:
    """Each row's counts summed over the repos, with the repos that had it, a sampled repo's
    read marked with its sample's time"""
    across, repos = len(sources) > 1, summed(sources)
    found = []
    for name in names(sources):
        total, had = Tally(), []
        for r in repos:
            tally = r.rows.get(name, Tally())
            total = total.plus(tally)
            if not tally.seen:
                continue
            mark = f" ({sampled(r, across)})" if r.samples and tally.reads else ""
            had.append(f"{label(r, across)}{mark}")
        found.append((name, total, tuple(had)))
    return found


def lines(answer: States, asked: tuple[str, ...]) -> list[str]:
    sources = answer.sources
    here, across = sources[0], len(sources) > 1
    found = [f"states over {here.window}, {utc(here.since)} to {utc(here.until)}"]
    found += [f"added from {s.host}: states over {s.window}, {utc(s.since)} to {utc(s.until)}" for s in sources[1:]]
    for r in summed(sources):
        if r.first is None or r.last is None:
            said = "no record in the window"
        else:
            said = f"records {utc(r.first)} to {utc(r.last)}"
        if r.samples:
            said += f"; reads from {sampled(r, across)}, as no tick line in the window kept states"
        found.append(f"{label(r, across)}: {said}")
    for i, s in enumerate(sources):
        if s.missing:
            where = "this host" if i == 0 else str(s.host)
            found.append(f"no records on {where}: {', '.join(str(m) for m in s.missing)}")
    table = [
        (name, str(t.hands), str(t.no_subjects), str(t.subjects), str(t.reads), str(t.peak), ", ".join(had) or "-")
        for name, t, had in rows(sources)
    ]
    widths = [max(len(row[i]) for row in (HEADS, *table)) for i in range(len(HEADS) - 1)]
    found.append("")
    for row in (HEADS, *table):
        cells = [row[0].ljust(widths[0]), *(c.rjust(w) for c, w in zip(row[1:-1], widths[1:], strict=True))]
        found.append("  ".join([*cells, row[-1]]))
    return found


VIEWS = (View(States, ("sources",), lines),)
