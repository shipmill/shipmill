"""`script fleet`'s three commands for the tests written before they moved to `shipmill.commands` (spec
169): `main` runs one with a stand-in for what it runs and a clock, and prints its text, or with --json its
object; the names below are the parts a test reads on their own, a child's rows given as the JSON lines the
fakes write"""

import datetime as dt
import json
import subprocess
import sys
import tomllib
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from shipmill.commands import script_fleet_overview, script_fleet_queue, script_fleet_report
from shipmill.commands._script_fleet import ordering, rows, specs, steps, waiting
from shipmill.commands._script_fleet.rows import Row
from shipmill.commands._script_fleet.steps import RepoError, StepFailed
from shipmill.commands._script_fleet.waiting import ASKED, INTAKE_KINDS, ITEM_KEYS, Item, Kind
from shipmill.commands.script_fleet_report import incident_label
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.watch_row import ACTION
from shipmill.domain.grammar import RepoName
from shipmill.forge import fleet_reads
from shipmill.forge.fleet_reads import FIELDS, in_order, queue_watch_command, watch_command
from shipmill.plugin_pin import shipmill_cli
from shipmill.policy import fleet as fleet_file
from shipmill.policy.fleet import FleetRepo
from shipmill.script_commands import SCRIPT, STATE, child
from shipmill.views.script_fleet_queue import waited_text

from .moved_commands import command

__all__ = [
    "ACTION",
    "ASKED",
    "CHAINS",
    "FIELDS",
    "INTAKE_KINDS",
    "ITEM_KEYS",
    "RepoError",
    "Row",
    "incident_label",
    "in_order",
    "queue_watch_command",
    "shipmill_cli",
    "waited_text",
    "watch_command",
]

WATCH_STATE = child(STATE, "watch")
TRIAGE_STATE = child(STATE, "triage")
INTAKE_STATE = child(STATE, "intake")
METRICS = child(SCRIPT, "metrics")
CHAINS = child(SCRIPT, "chains")

QUESTION, SPEC_TO_MERGE, TO_MERGE = Kind.QUESTION, Kind.SPEC_TO_MERGE, Kind.TO_MERGE
OPPORTUNITY, PLAN, NO_REASON, UPSTREAM = Kind.OPPORTUNITY, Kind.PLAN, Kind.NO_REASON, Kind.UPSTREAM

COMMANDS = {"report": script_fleet_report, "queue": script_fleet_queue, "overview": script_fleet_overview}

Unreadable = StepFailed
Refused = ShipmillError

type Runner = Callable[..., subprocess.CompletedProcess[str]]


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def main(argv: Sequence[str], runner: Runner, clock: Callable[[], dt.datetime] = now) -> int:
    """The command's exit, its text or with --json its object printed; a refusal exits 2 as the old CLI's
    readers saw one, `error: <message>` on stderr"""
    name, *rest = argv
    how = () if "--json" in rest else ("--text",)
    done = command(COMMANDS[name], *rest, *how, execute=runner, clock=clock)
    if done.code == 2 and (found := refusals(done.out)):
        print("\n".join(f"error: {refusal['message']}" for refusal in found), file=sys.stderr)
        raise SystemExit(2)
    print(done.err, end="", file=sys.stderr)
    print(done.out, end="")
    return done.code


def refusals(out: str) -> list[dict[str, Any]]:
    try:
        found = json.loads(out)
    except json.JSONDecodeError:
        return []
    listed: list[dict[str, Any]] = found.get("refusals", [])
    return listed


def Entry(repo: str, label: str | None) -> FleetRepo:  # noqa: N802 - the old class's name
    return FleetRepo(RepoName(repo), label)


def load(path: Path) -> list[FleetRepo]:
    return list(fleet_file.fleet(path))


def parse(text: str) -> dict[str, Any]:
    return tomllib.loads(text)


def printed(text: str) -> list[dict[str, Any]]:
    """JSON lines, a row each"""
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def watch_rows(repo: str, text: str) -> list[Row]:
    return list(rows.watch_rows(repo, printed(text)))


def person_items(text: str, repo: str, login: str) -> dict[int, dt.datetime]:
    return waiting.person_items(printed(text), repo, login)


def intake_items(text: str, repo: str) -> dict[int, Kind]:
    return waiting.intake_items(printed(text), repo)


def intake_notes(text: str, repo: str) -> dict[int, str]:
    return waiting.intake_notes(printed(text), repo)


def plan_holds_met(text: str, repo: str) -> dict[int, dt.datetime]:
    return waiting.plan_holds_met(printed(text), repo)


def spec_item(repo: str, node: dict[str, Any], bot: str | None, maintainers: frozenset[str]) -> Item | None:
    return specs.spec_item(repo, node, bot, maintainers, script_fleet_queue.gate_readers())


def impact_command(fleet: Sequence[FleetRepo], bot: str | None) -> list[str]:
    return fleet_reads.impact_command([entry.repo for entry in fleet], bot)


decoded = steps.decoded
queue_item, role_values, wanted = waiting.queue_item, waiting.role_values, waiting.wanted
impact_counts = ordering.impact_counts
