"""Keep a repo's decisions log: numbered rules the user settled, which triage and review
check every change against.

Usage:
  decisions.py check [--file F]
  decisions.py find [--file F] [--all] TERM...
  decisions.py add [--file F] --title T --rule R --why W --applies A --enforced E
                   --source owner/repo#N [--supersedes D-N] [--date YYYY-MM-DD]
                   [--zone ZONE [--config C] [--decided-at TIME]]

The log is DECISIONS.md or docs/decisions.md, whichever exists (docs/decisions.md is
created by the first add). Each entry is:

  ## D-7: <title>

  - Decided: 2026-10-03, in owner/repo#123
  - Rule: <one testable sentence>
  - Why: <the reason, so a later change can tell whether it still holds>
  - Applies to: <paths or globs, comma-separated, or areas such as "CLI flags">
  - Enforced by: <a test, lint, or audit rule; or "review">
  - Zone: interpretation (notify, veto until 2026-10-04T14:00:00Z)   (optional)
  - Supersedes: D-3            (optional)
  - Superseded by: D-9         (written by add, on the old entry)

check   every entry is well formed, ids run 1..n, supersede links agree both ways, and a
        Zone names a zone id of the decision policy (spec 030)
find    active entries whose Applies to matches a TERM (a path matches a glob or a
        prefix; a word matches as a substring of Applies to, Rule, or title). --all
        includes superseded entries. `find $(git diff --name-only origin/main...)`
        lists what a diff must respect
add     append the next entry and mark the one it supersedes; prints the new id. --zone
        records a rule an agent set at the notify level (spec 030, D-48): it writes
        `- Zone: <id> (notify, veto until <time>)`, the time being --decided-at (pass the
        decided comment's post time, so both name one time; default now) plus veto_hours
        from the [decisions] table of C (default .github/shipmill.toml; 24 without the
        file, the table, or the key), in UTC. A zone whose level there isn't notify, or
        a malformed [decisions] table, exits 2

The decision policy's zones and the [decisions] table are read by shipmill.policy.decide, and
the log's entries by shipmill.domain.gate.decision_log (spec 171).

Exit 0 on success (find: at least one match), 1 when check finds a problem or find
matches nothing, 2 on bad input.

Moved here from skills/github-issue-triage/scripts/decisions.py, as it was (spec 148, S-148-8),
less its own reader of [decisions]. That file keeps the
guard and a shim: a skill script that loads it by its path gets this module's names as the same
objects, and `shipmill script decisions` calls main here.
"""

import argparse
import datetime as dt
import re
import sys
from collections.abc import Sequence
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.decision_log import OPTIONAL, REQUIRED, LogEntry, matches, parse
from shipmill.policy.decide import ZONES, DecisionPolicy, Level, Zone
from shipmill.policy.table import Table, raw

PROG = "decisions.py"  # the usage's name, as the script printed it wherever it ran from

CANDIDATES = (Path("DECISIONS.md"), Path("docs/decisions.md"))
DECIDED = re.compile(r"^\d{4}-\d\d-\d\d, in [\w.-]+/[\w.-]+#\d+$")
REF = re.compile(r"^D-(\d+)$")

CONFIG = Path(".github/shipmill.toml")
ZONE_LINE = re.compile(r"^([a-z][a-z-]*) \(notify, veto until (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)\)$")
UNTIL = "%Y-%m-%dT%H:%M:%SZ"
UTC = dt.UTC
PREAMBLE = """# Decisions

Rules the maintainers settled, numbered in order. Triage designs and code reviews check
every change against the entries whose "Applies to" it touches. Change a rule by adding an
entry that supersedes it, never by editing an old one.
"""


class LogError(Exception):
    pass


def policy(path: Path) -> DecisionPolicy:
    """The [decisions] table of the config at path, every zone at its default without the file or the
    table, read by the package's one parser; a malformed table is a LogError"""
    if not path.is_file():
        return DecisionPolicy()
    try:
        config = Table(raw(path.read_text(encoding="utf-8"), str(path)), str(path))
        return DecisionPolicy.parse(config.table("decisions", optional=True))
    except ShipmillError as exc:
        raise LogError(str(exc)) from None


def zone_problem(value: str) -> str | None:
    """What is wrong with a Zone field's value, or None"""
    line = ZONE_LINE.match(value)
    if line is None:
        return "Zone must read '<zone id> (notify, veto until YYYY-MM-DDTHH:MM:SSZ)'"
    if line.group(1) not in ZONES:
        return f"Zone names no zone id '{line.group(1)}'; zone ids: {', '.join(ZONES)}"
    try:
        dt.datetime.strptime(line.group(2), UNTIL)
    except ValueError:
        return f"Zone's veto time {line.group(2)} is no date and time"
    return None


def locate(given: str | None, create: bool = False, here: Path = Path()) -> Path:
    """The log: given, else the first of CANDIDATES that is a file, each read in here (default:
    the working folder), so a path prints as it was given"""
    if given:
        return here / given
    for path in CANDIDATES:
        if (here / path).is_file():
            return here / path
    if create:
        return here / CANDIDATES[1]
    raise LogError("no DECISIONS.md or docs/decisions.md: nothing has been decided yet")


def check(entries: list[LogEntry]) -> list[str]:
    problems = []
    by_number = {e.number: e for e in entries}
    for i, entry in enumerate(entries, 1):
        tag = f"D-{entry.number} (line {entry.line})"
        if entry.number != i:
            problems.append(f"{tag}: expected D-{i}; ids run 1..n in order")
        for name in REQUIRED:
            if name not in entry.fields:
                problems.append(f"{tag}: missing '{name}'")
        decided = entry.fields.get("Decided")
        if decided is not None and not DECIDED.match(decided):
            problems.append(f"{tag}: Decided must read 'YYYY-MM-DD, in owner/repo#N'")
        zone = entry.fields.get("Zone")
        wrong = zone_problem(zone) if zone is not None else None
        if wrong is not None:
            problems.append(f"{tag}: {wrong}")
        for name, back in (("Supersedes", "Superseded by"), ("Superseded by", "Supersedes")):
            ref = entry.fields.get(name)
            if ref is None:
                continue
            match = REF.match(ref)
            other = by_number.get(int(match.group(1))) if match else None
            if other is None:
                problems.append(f"{tag}: {name} {ref} names no entry")
            elif other.fields.get(back) != f"D-{entry.number}":
                problems.append(f"{tag}: {name} {ref}, but {ref} lacks '{back}: D-{entry.number}'")
    return problems


def render(entry: LogEntry) -> str:
    lines = [f"## D-{entry.number}: {entry.title}", ""]
    lines += [f"- {name}: {entry.fields[name]}" for name in REQUIRED + OPTIONAL if name in entry.fields]
    return "\n".join(lines) + "\n"


def decided_at(given: str | None) -> dt.datetime:
    """--decided-at, an ISO 8601 time with its zone, else now"""
    if given is None:
        return dt.datetime.now(UTC)
    try:
        moment = dt.datetime.fromisoformat(given.replace("Z", "+00:00"))
    except ValueError:
        moment = None
    if moment is None or moment.tzinfo is None:
        raise LogError(f"--decided-at {given} must be an ISO 8601 time with its zone, such as 2026-10-03T14:00:00Z")
    return moment


def zone_field(zone: str, config: Path, now: dt.datetime) -> str:
    """The Zone field of a rule set at notify: its veto window ends veto_hours after now"""
    if zone not in ZONES:
        raise LogError(f"--zone {zone} is no zone id; zone ids: {', '.join(ZONES)}")
    found = policy(config)
    level = found.level(Zone(zone))
    if level is not Level.NOTIFY:
        raise LogError(
            f"--zone {zone} is at {level} in {config}, not notify: only a rule an agent set at notify "
            "carries a Zone line; record a maintainer's answer without --zone"
        )
    until = now.astimezone(UTC).replace(microsecond=0) + dt.timedelta(hours=int(found.veto_hours))
    return f"{zone} (notify, veto until {until.strftime(UNTIL)})"


def add(path: Path, args: argparse.Namespace, here: Path = Path()) -> int:
    text = path.read_text(encoding="utf-8") if path.is_file() else PREAMBLE
    entries, problems = parse(text)
    problems += check(entries)
    if problems:
        raise LogError(f"{path} must pass check before an add: {problems[0]}")
    number = len(entries) + 1
    fields = {
        "Decided": f"{args.date}, in {args.source}",
        "Rule": args.rule,
        "Why": args.why,
        "Applies to": args.applies,
        "Enforced by": args.enforced,
    }
    if args.zone is not None:
        fields["Zone"] = zone_field(args.zone, here / args.config, decided_at(args.decided_at))
    if args.supersedes:
        match = REF.match(args.supersedes)
        old = next((e for e in entries if match and e.number == int(match.group(1))), None)
        if old is None:
            raise LogError(f"--supersedes {args.supersedes} names no entry")
        if not old.active:
            raise LogError(f"{args.supersedes} is already superseded by {old.fields['Superseded by']}")
        fields["Supersedes"] = args.supersedes
        lines = text.splitlines()
        end = next((e.line - 1 for e in entries if e.number == old.number + 1), len(lines))
        while end > old.line and not lines[end - 1].strip():
            end -= 1
        lines.insert(end, f"- Superseded by: D-{number}")
        text = "\n".join(lines) + "\n"
    new = LogEntry(number, args.title, 0, fields)
    if not DECIDED.match(fields["Decided"]):
        raise LogError("--source must be owner/repo#N and --date YYYY-MM-DD")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip("\n") + "\n\n" + render(new), encoding="utf-8")
    print(f"D-{number}")
    return 0


def main(argv: Sequence[str] | None = None, cwd: Path | None = None) -> int:
    """The script's command line: argv, the words after its name (default: sys.argv's); cwd, the
    folder its relative paths read in (default: the working folder, #3141)"""
    here = Path() if cwd is None else cwd
    parser = argparse.ArgumentParser(prog=PROG, description=str(__doc__).splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("check", "find", "add"):
        p = sub.add_parser(name)
        p.add_argument("--file", help="the log (default: DECISIONS.md or docs/decisions.md)")
        if name == "find":
            p.add_argument("--all", action="store_true", help="include superseded entries")
            p.add_argument("terms", nargs="+", metavar="TERM")
        if name == "add":
            for flag in ("title", "rule", "why", "applies", "enforced", "source"):
                p.add_argument(f"--{flag}", required=True)
            p.add_argument("--supersedes")
            p.add_argument("--date", default=dt.date.today().isoformat())
            p.add_argument("--zone", help="the zone of a rule set at notify (spec 030); writes its Zone line")
            p.add_argument("--config", default=str(CONFIG), help="with --zone: the config holding [decisions]")
            p.add_argument(
                "--decided-at", help="with --zone: when it was decided, ISO 8601 with its zone (default: now)"
            )
    args = parser.parse_args(argv)
    try:
        if args.command == "add":
            return add(locate(args.file, create=True, here=here), args, here)
        path = locate(args.file, here=here)
        entries, problems = parse(path.read_text(encoding="utf-8"))
        if args.command == "check":
            problems += check(entries)
            for problem in problems:
                print(f"{path}: {problem}")
            return 1 if problems else 0
        found = [e for e in entries if (args.all or e.active) and any(matches(e, t) for t in args.terms)]
        for entry in found:
            print(f"D-{entry.number}: {entry.title}\n  Rule: {entry.fields.get('Rule', '')}")
        return 0 if found else 1
    except (LogError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
