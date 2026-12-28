"""What a tick tells of tier 6's kept readings: who holds each issue, and those a walk can't take (#2486)"""

from collections.abc import Mapping
from typing import Any

from shipmill.domain.gate.gate_records import Waits
from shipmill.domain.items import item_rules
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.triage_states import states


def holder_of(row: Mapping[str, Any], roles: item_rules.Roles | None) -> Holder:
    """The holder of a kept reading, by the roles it was read with: #2485's one rule"""
    return Holder(item_rules.held_by(row, roles))


def untaken(readings: Mapping[str, object], roles: item_rules.Roles | None) -> tuple[Waits, ...] | None:
    """Each reading whose state has no tier, by number: its state, its holder by the roles it was read with,
    and its state's step. None when a reading isn't as the triage read writes it"""
    found = []
    for key, row in readings.items():
        if not isinstance(row, dict) or not isinstance(row.get("state"), str) or str(row.get("number")) != key:
            return None
        number = row["number"]  # a whole number, as tick.json's Waits.of reads it back
        if isinstance(number, bool) or not isinstance(number, int) or number < 1:
            return None
        if any(not isinstance(row.get(k, []), list) for k in ("assignees", "teams")):
            return None
        state = states().get(row["state"])
        if state is None:
            return None
        if state.tier is None:
            found.append(Waits(number, state.name, holder_of(row, roles), state.step))
    return tuple(sorted(found, key=lambda w: w.number))
