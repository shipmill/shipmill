"""`states`' view: the windows counted, a line per repo with the records it counted, and the table of
each triage state's hands and reads, summed over the repos and hosts (S-129-8)"""

from shipmill.commands.states import States
from shipmill.domain.state_counts import label, rows, sampled, summed, utc
from shipmill.views.base import View

HEADS = ("STATE", "HANDS", "NO SUBJECTS", "SUBJECTS", "READS", "PEAK", "REPOS")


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
