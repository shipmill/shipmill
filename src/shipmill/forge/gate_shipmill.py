"""The shipmill the merge gate runs beside itself, at the plugin's pin or as --tool names it: `zone
classify`, `window` and `roles` in the checkout, and the edit --park makes. A run that fails, or prints what
the gate can't read, stops the gate"""

import json
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.gate.zone_reads import WindowRead, ZoneFound
from shipmill.domain.items.window import WindowNow
from shipmill.forge.fleet_reads import why
from shipmill.forge.gate_gh import tool_run
from shipmill.policy.decide import ZONES, Level

NO_ZONE = "shipmill has no command 'zone'"
"""How a shipmill from before the group `zone` had its name refuses it (#3827)"""


@dataclass
class GateShipmill:
    """`cli --repo <checkout> ...`; each zone read is made once per head, the maintainer's users once a run. cli
    is asked for at the first run, so a plugin whose pin can't be read stops no gate that runs none"""

    cli: Callable[[], list[str]]
    checkout: str
    tool: str | None = None
    found: dict[tuple[int, str, str], tuple[ZoneFound, ...]] = field(default_factory=dict)
    users: tuple[str, ...] | None = None

    def ran(self, args: list[str], reads: str) -> tuple[str, subprocess.CompletedProcess[str]]:
        """The command as a message names it, and what it did. reads says what the gate runs it for"""
        cmd = [*self.cli(), "--repo", self.checkout, *args]
        try:
            return f"`{' '.join(cmd)}`", tool_run(cmd)
        except FileNotFoundError:
            said = f"{cmd[0]} is not on PATH: {reads}; install uv, https://docs.astral.sh/uv/"
            raise GateError(said) from None

    def zones(self, number: int, ref: str, head: str) -> tuple[ZoneFound, ...]:
        """The zones of a pull request by the policy at ref"""
        key = (number, ref, head)
        if key not in self.found:
            args = ["zone", "classify", "--pr", str(number), "--ref", ref, "--json"]
            cmd, proc = self.ran(args, "the gate reads the zones with `shipmill zone classify`")
            if proc.returncode != 0:
                fix = self._newer() if NO_ZONE in proc.stdout else self._fix()
                raise GateError(f"{cmd} failed for #{number}: {failure_of(proc)}; {fix}")
            self.found[key] = parse_zones(proc.stdout, number)
        return self.found[key]

    def _fix(self) -> str:
        if self.tool is not None:
            return f"check that --tool {self.tool} is a shipmill uvx can run"
        return (
            f"{self.cli()[1]} is the release the plugin pins: if PyPI doesn't serve it yet, wait for its publish, "
            "or pass --tool <path or URL> to run another shipmill"
        )

    def _newer(self) -> str:
        if self.tool is not None:
            return f"--tool {self.tool} is a shipmill older than this gate: name one that has `zone classify`"
        return (
            f"{self.cli()[1]} is older than this gate, as in a checkout newer than its last release: pass --tool "
            "<path or URL> naming a shipmill that has `zone classify`"
        )

    def window(self, ref: str) -> WindowRead | None:
        """The land window of the policy at ref (spec 056), None without one: a malformed one holds every
        merge rather than letting a held one through"""
        args = ["window", "--json", "--ref", ref]
        cmd, proc = self.ran(args, "the gate reads the land window with `shipmill window`")
        if proc.returncode != 0:
            raise GateError(f"{cmd} failed: {failure_of(proc)}; every PR into {ref} waits until it reads")
        return parse_window(proc.stdout, ref)

    def maintainers(self) -> tuple[str, ...]:
        """The maintainer role's users, as `shipmill roles --json` resolves them"""
        if self.users is None:
            self.users = parse_maintainers(self.park(["roles", "--json"], "reads the maintainer"))
        return self.users

    def park(self, args: list[str], what: str) -> str:
        """The output of a command --park runs"""
        cmd, proc = self.ran(args, f"--park {what} with `shipmill`")
        if proc.returncode != 0:
            raise GateError(f"{cmd} failed (exit {proc.returncode}): {failure_of(proc)}")
        return proc.stdout


def failure_of(proc: subprocess.CompletedProcess[str]) -> str:
    """A v2 command's refusals, which it prints on stdout, before stderr, where uvx writes its own lines"""
    return why(proc) or proc.stdout.strip()


def _json(text: str, what: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise GateError(f"{what} printed no JSON: {exc}") from None


def parse_zones(text: str, number: int) -> tuple[ZoneFound, ...]:
    """classify's zones, each a known zone at a known level"""
    what = f"`shipmill zone classify --pr {number} --json`"
    data = _json(text, what)
    listed = data.get("zones") if isinstance(data, dict) else None
    if not isinstance(listed, list):
        raise GateError(f"{what} printed no zones list")
    found = []
    for entry in listed:
        if not isinstance(entry, dict) or not all(isinstance(entry.get(k), str) for k in ("zone", "level", "reason")):
            raise GateError(f"{what} printed a zone that isn't {{zone, level, reason}}: {entry!r}")
        if entry["zone"] not in ZONES or entry["level"] not in Level:
            raise GateError(
                f"{what} printed zone {entry['zone']!r} at {entry['level']!r}, which this gate doesn't know"
            )
        found.append(ZoneFound(entry["zone"], entry["level"], entry["reason"]))
    return tuple(found)


def parse_window(text: str, ref: str) -> WindowRead | None:
    """window's object; None for `configured: false`"""
    what = f"`shipmill window --json --ref {ref}`"
    data = _json(text, what)
    if not isinstance(data, dict) or not isinstance(data.get("configured"), bool):
        raise GateError(f"{what} printed no configured flag")
    if not data["configured"]:
        return None

    def strings(key: str) -> tuple[str, ...]:
        found = data.get(key)
        if not isinstance(found, list) or not all(isinstance(s, str) for s in found):
            raise GateError(f"{what} printed {key} {found!r}, not a list of labels")
        return tuple(found)

    def when(key: str) -> datetime:
        found = data.get(key)
        if not isinstance(found, str):
            raise GateError(f"{what} printed {key} {found!r}, not a time")
        try:
            moment = datetime.fromisoformat(found)
        except ValueError:
            raise GateError(f"{what} printed {key} {found!r}, not a time") from None
        if moment.tzinfo is None:
            raise GateError(f"{what} printed {key} {found!r}, a time without a zone")
        return moment

    def maybe(key: str) -> datetime | None:
        return None if data.get(key) is None else when(key)

    if not isinstance(data.get("open"), bool) or not isinstance(data.get("timezone"), str):
        raise GateError(f"{what} printed no open flag or timezone")
    now = WindowNow(data["timezone"], data["open"], maybe("opens"), when("next_merge"))
    return WindowRead(now, strings("labels"), strings("bypass_labels"), maybe("last_held_merge"))


def parse_maintainers(text: str) -> tuple[str, ...]:
    """roles' maintainer users; a role naming none (teams alone, which can't be assigned) stops the gate"""
    what = "`shipmill roles --json`"
    data = _json(text, what)
    roles = data.get("roles") if isinstance(data, dict) else None
    role = roles.get("maintainer") if isinstance(roles, dict) else None
    users = role.get("users") if isinstance(role, dict) else None
    if not isinstance(users, list) or not all(isinstance(u, str) and u for u in users):
        raise GateError(f"{what} printed no maintainer users list")
    if not users:
        raise GateError(
            f"{what} names no maintainer user to assign (a team can't be assigned): list a login in "
            "[agents.roles] maintainer, then run the gate again"
        )
    return tuple(users)
