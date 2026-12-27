"""`upgrade`'s views. What `--propose` did is lines off a terminal too, since `land.yml` puts them in the
run's summary, and with `--json` the bare list of proposals"""

from collections.abc import Mapping
from typing import Any

from shipmill.commands.upgrade import UpgradeApplied, Upgrades, UpgradesProposed
from shipmill.views.base import View, refused_lines

NONE = "no pending upgrades"
NEXT = "next: review the diff, commit it on a branch, and open a pull request"


def _offer(upgrade: Mapping[str, Any]) -> list[str]:
    said = [f"{upgrade['id']} (shipmill {upgrade['version']}): {upgrade['changes']}"]
    if upgrade["drops"] is not None:
        said.append(f"  removes: [{upgrade['drops']}], the whole table")
    elif upgrade["removes"] is not None:
        said.append(f"  removes: [{upgrade['table']}] {upgrade['removes']}")
    if upgrade["table"] is None:
        said += [f"  edits: {path}" for path in upgrade["files"]]
    elif upgrade["adds"]:
        said += [f"  adds: [{upgrade['into']}] {line}" for line in upgrade["lines"]]
    elif upgrade["drops"] is not None or not upgrade["lines"]:
        said.append("  adds: nothing")
    said.append(f"  off: {upgrade['off']}")
    if upgrade["issue"] is not None:
        said.append(f"  proposed: #{upgrade['issue']}")
    said.append(f"  apply: `{upgrade['apply']}`")
    return said


def lines(answer: Upgrades, asked: tuple[str, ...]) -> list[str]:
    return [line for upgrade in answer.upgrades for line in _offer(upgrade)] or [NONE]


def applied_lines(answer: UpgradeApplied, asked: tuple[str, ...]) -> list[str]:
    said: list[str] = []
    if answer.dropped is not None:
        said.append(f"removed [{answer.dropped}] from {answer.config}, these lines:")
        said += [f"  {line}" for line in answer.removed_lines]
    elif answer.removed is not None:
        said.append(f"removed {answer.removed} from [{answer.table}] in {answer.config}")
    said += [f"added {line} to [{answer.into}] in {answer.config}" for line in answer.lines]
    if answer.config is not None and not answer.lines:
        said.append(f"added no line to {answer.config}")
    said += [f"wrote {path}" for path in (*answer.workflows, *answer.created)]
    said += [f"kept {path}: it already exists" for path in answer.kept]
    return [*said, *refused_lines(answer.refused), NEXT]


def proposed_lines(answer: UpgradesProposed, asked: tuple[str, ...]) -> list[str]:
    said = [f"{one.outcome} #{one.issue}: {one.id}" for one in answer.proposed]
    if str(answer.level) == "observe":
        return [*said, "upgrade autonomy is observe: no upgrade issue opened or updated"]
    return said or [NONE]


VIEWS = (
    View(Upgrades, ("upgrades",), lines),
    View(
        UpgradeApplied,
        (
            "config",
            "lines",
            "into",
            "table",
            "removed",
            "dropped",
            "removed_lines",
            "created",
            "kept",
            "workflows",
            "refused",
        ),
        applied_lines,
    ),
    View(UpgradesProposed, ("level", "proposed"), proposed_lines, record="proposed"),
)
