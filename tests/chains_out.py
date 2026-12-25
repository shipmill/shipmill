"""`script chains` for the tests written before its reads moved to `shipmill.commands` (spec 171, S-171-21):
`main` runs `show`, `impact`, `stalled` or `path` with a stand-in for each read of GitHub and a clock, and
prints its text, or with --json its object, its notes on stderr; `link` and `unlink` go to the old module,
whose names are found here too. The names below are the parts a test reads on their own"""

import dataclasses
import datetime as dt
import json
import subprocess
import sys
from collections.abc import Callable, Sequence
from typing import Any

from shipmill.commands import script_chains_impact, script_chains_path, script_chains_show, script_chains_stalled
from shipmill.domain.items.chain import ChainRow, ChainState, Gate, WaitingFor
from shipmill.domain.items.item_rules import shortest_loop as shortest_loop
from shipmill.domain.items.kind import Kind
from shipmill.domain.reference import ItemRef
from shipmill.forge import gh_call
from shipmill.forge.chain_reads import MILESTONE_ISSUES as MILESTONE_ISSUES
from shipmill.forge.chain_reads import OPEN_ISSUES as OPEN_ISSUES
from shipmill.forge.chain_reads import OPEN_MILESTONES as OPEN_MILESTONES
from shipmill.forge.chain_reads import ChainGh as ChainGh
from shipmill.forge.chain_reads import gh_collaborator as gh_collaborator
from shipmill.forge.chain_reads import gh_config as gh_contents
from shipmill.forge.chain_reads import gh_graphql as gh_graphql
from shipmill.forge.chain_reads import items_query as items_query
from shipmill.forge.permission import RepoPermission
from shipmill.scripts import chains
from shipmill.views import script_chains_show as show_view

from .fleet_out import refusals
from .moved_commands import command

READS = {
    "show": script_chains_show,
    "impact": script_chains_impact,
    "stalled": script_chains_stalled,
    "path": script_chains_path,
}

type Execute = Callable[[list[str]], subprocess.CompletedProcess[str]]


def __getattr__(name: str) -> Any:
    return getattr(chains, name)


def gh_of(forge: Any, execute: Execute = gh_call.run) -> ChainGh:
    """The reads of a fake forge, an author's permission asked through execute"""
    return ChainGh(forge, forge.config, forge.standing, lambda repo: RepoPermission(repo, execute))


def main(
    argv: Sequence[str],
    run: Any = gh_graphql,
    contents: Any = gh_contents,
    standing: Any = gh_collaborator,
    execute: Execute = gh_call.run,
    now: dt.datetime | None = None,
    **writes: Any,
) -> int:
    """The command's exit; a refusal exits 2 as `error: <message>` on stderr"""
    name, *rest = argv
    if name not in READS:
        given = {} if run is gh_graphql else {"run": run}
        given |= {} if execute is gh_call.run else {"execute": execute}
        return chains.main(list(argv), **given, **writes)
    gh = ChainGh(run, contents, standing, lambda repo: RepoPermission(repo, execute))
    done = command(READS[name], *rest, *(() if "--json" in rest else ("--text",)), gh=gh, now=now)
    print(done.err, end="", file=sys.stderr)
    if done.code == 2 and (found := refusals(done.out)):
        print("\n".join(f"error: {refusal['message']}" for refusal in found), file=sys.stderr)
        raise SystemExit(2)
    if "--json" in rest:
        notes = json.loads(done.out)["notes"]
        print(done.out, end="")
    else:
        lines = done.out.splitlines()
        notes = [line.removeprefix("note: ") for line in lines if line.startswith("note: ")]
        print("".join(f"{line}\n" for line in lines if not line.startswith("note: ")), end="")
    for note in notes:
        print(f"note: {note}", file=sys.stderr)
    return done.code


def refs(found: Sequence[str]) -> tuple[ItemRef, ...]:
    return tuple(map(ItemRef.parse, found))


def row(ref: str, **given: Any) -> ChainRow:
    """A row as `show` reads it, from its fields as its JSON gives them, the rest an agent's ready issue"""
    known = {f.name for f in dataclasses.fields(ChainRow)}
    given = {key: value for key, value in given.items() if key in known}
    cycle, waits, kind, gate = (given.get(key) for key in ("cycle", "waiting_for", "kind", "gate"))
    return ChainRow(
        ref=ItemRef.parse(ref),
        kind=Kind(kind) if kind else None,
        trusted=given.get("trusted", True),
        title=given.get("title"),
        executor=given.get("executor"),
        state=ChainState(given.get("state", "READY")),
        holds=refs(given.get("holds", ())),
        waits_on=refs(given.get("waits_on", ())),
        waited_on_by=refs(given.get("waited_on_by", ())),
        gate=Gate(gate) if gate else None,
        cycle=refs(cycle) if cycle else None,
        held=given.get("held", 0),
        held_direct=given.get("held_direct", 0),
        milestones=tuple(given.get("milestones", ())),
        waiting_for=WaitingFor(waits) if waits else None,
        idle_days=given.get("idle_days"),
    )


def show_line(shown: dict[str, Any]) -> str:
    return show_view.row_text(row(**shown))
