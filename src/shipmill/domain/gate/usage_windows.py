"""What `claude -p "/usage"` prints (specs 089 and 157): a line per usage window, `Current session: 24% used
· resets ...`, whether any is full, and whether a session may dispatch several agents at once. `host.claude`
runs it"""

from dataclasses import dataclass

from shipmill.domain.grammar import USAGE_WINDOW


@dataclass(frozen=True, slots=True)
class UsageWindow:
    """One usage window `/usage` names, such as `session` or `week (all models)`, and its
    percent used"""

    name: str
    used: int | float  # a whole percent as an int, as `/usage` prints it

    def record(self) -> dict[str, str | int | float]:
        return {"name": self.name, "used": self.used}


def usage_windows(text: str) -> tuple[UsageWindow, ...]:
    """Each window `/usage`'s output names, in its order; none when it names none, as with an
    API key or text it can't read"""
    found: list[UsageWindow] = []
    for name, used in USAGE_WINDOW.findall(text):
        value = float(used)
        found.append(UsageWindow(name.strip(), int(value) if value.is_integer() else value))
    return tuple(found)


def usage_room(text: str) -> bool | None:
    """Whether `/usage`'s output shows no window full: True when every window it names is
    under 100% used, False when one is at 100% or past it, None when it names none, so its
    output can't be read (S-089-7, S-089-8)"""
    windows = usage_windows(text)
    if not windows:
        return None
    return all(w.used < 100 for w in windows)


@dataclass(frozen=True, slots=True)
class Fanout:
    """Spec 157: whether a session may dispatch several agents at once, from the windows
    `/usage` named and `[agents] fanout_usage`. No threshold (the key unset), or no window
    read, is a fan-out (S-157-8, S-157-9)"""

    windows: tuple[UsageWindow, ...]
    threshold: int | None

    @property
    def fanout(self) -> bool:
        if self.threshold is None:
            return True
        return all(w.used < self.threshold for w in self.windows)
