"""What a sweep's two writes did, as sweep.json keeps it: the config upgrades' issues (spec 047) and
the permission issue (spec 060)"""

from dataclasses import dataclass
from enum import StrEnum

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import UPGRADE_ID


class Outcome(StrEnum):
    OPENED = "opened"
    UPDATED = "updated"
    UNCHANGED = "unchanged"
    RENEWED = "renewed"  # updated, and shipmill-upgrade-later taken off: the question is asked again
    CLOSED = "closed"  # the config holds the key: closed as completed
    WITHDRAWN = "withdrawn"  # shipmill no longer offers the upgrade: closed, naming why


@dataclass(frozen=True, slots=True)
class ProposedUpgrade:
    id: str
    issue: int
    outcome: Outcome

    def __post_init__(self) -> None:
        if UPGRADE_ID.fullmatch(self.id) is None:
            raise ShipmillError(
                f"an upgrade id is lowercase words joined by '-', such as changelog-fragments; got {self.id!r}"
            )

    def record(self) -> dict[str, str | int]:
        return {"id": self.id, "issue": self.issue, "outcome": str(self.outcome)}


@dataclass(frozen=True, slots=True)
class Proposals:
    """What the gate's sweep's proposal did (spec 047), as sweep.json's upgrades holds it: each
    issue it wrote or left, or the first line of the error that stopped it"""

    done: tuple[ProposedUpgrade, ...] = ()
    error: str | None = None

    def record(self) -> dict[str, str | list[dict[str, str | int]]]:
        if self.error is not None:
            return {"error": self.error}
        return {"proposed": [d.record() for d in self.done]}

    @classmethod
    def of(cls, data: object) -> Proposals:
        """sweep.json's upgrades; anything but one of the two shapes raises ValueError"""
        if not isinstance(data, dict) or set(data) not in ({"error"}, {"proposed"}):
            raise ValueError(f"upgrades needs exactly error or proposed, got {data!r}")
        if "error" in data:
            if not isinstance(data["error"], str) or not data["error"]:
                raise ValueError(f"upgrades' error must be a non-empty string: {data!r}")
            return cls(error=data["error"])
        if not isinstance(data["proposed"], list):
            raise ValueError(f"upgrades' proposed must be a list: {data!r}")
        done = []
        for entry in data["proposed"]:
            if not isinstance(entry, dict) or set(entry) != {"id", "issue", "outcome"}:
                raise ValueError(f"a proposal needs exactly id, issue, and outcome, got {entry!r}")
            number, outcome = entry["issue"], entry["outcome"]
            if not isinstance(number, int) or isinstance(number, bool) or number < 1:
                raise ValueError(f"a proposal's issue must be a positive number: {entry!r}")
            if not isinstance(entry["id"], str) or outcome not in {o.value for o in Outcome}:
                raise ValueError(f"a proposal needs a string id and a known outcome: {entry!r}")
            try:
                done.append(ProposedUpgrade(entry["id"], number, Outcome(outcome)))
            except ShipmillError as exc:
                raise ValueError(str(exc)) from None
        return cls(tuple(done))

    def line(self) -> str:
        """The swept tick's decision line's part: `upgrades: 1 opened`, `upgrades: none`, or
        `upgrades failed: <first line>`"""
        if self.error is not None:
            return f"upgrades failed: {self.error}"
        counts = {o: sum(1 for d in self.done if d.outcome is o) for o in Outcome}
        shown = ", ".join(f"{n} {o}" for o, n in counts.items() if n)
        return f"upgrades: {shown or 'none'}"


@dataclass(frozen=True, slots=True)
class Notice:
    """What a sweep's notice did (spec 060), as sweep.json's permissions keeps it: each part of
    its line, or the first line of the error that stopped it"""

    parts: tuple[str, ...] = ()
    error: str | None = None

    def line(self) -> str:
        """The swept tick's decision line's part"""
        if self.error is not None:
            return f"permissions failed: {self.error}"
        return f"permissions: {', '.join(self.parts) or 'none missing'}"

    def record(self) -> dict[str, str | list[str]]:
        return {"error": self.error} if self.error is not None else {"parts": list(self.parts)}

    @classmethod
    def of(cls, data: object) -> Notice:
        """sweep.json's permissions; anything but one of the two shapes raises ValueError"""
        if not isinstance(data, dict) or set(data) not in ({"error"}, {"parts"}):
            raise ValueError(f"permissions needs exactly error or parts, got {data!r}")
        if "error" in data:
            if not isinstance(data["error"], str) or not data["error"]:
                raise ValueError(f"permissions' error must be a non-empty string: {data!r}")
            return cls(error=data["error"])
        parts = data["parts"]
        if not isinstance(parts, list) or not all(isinstance(p, str) and p for p in parts):
            raise ValueError(f"permissions' parts must be a list of non-empty strings: {data!r}")
        return cls(tuple(parts))
