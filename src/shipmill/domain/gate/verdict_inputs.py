"""What one judgment of the merge gate read beyond the pull request itself, which names the key its
verdict is kept under (spec 159). Each read says so here as it reads, wherever it stands; outside a
judgment nothing is recorded"""

import contextvars
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Inputs:
    """S-159-1, S-159-3: what one pull request's judgment read beyond its own read, gathered as it
    reads: each issue or pull request whose thread or state it read, with its updatedAt as read
    (None when the read gave none, or two reads gave two), and why it read an input a key can't
    name. One per pull request across --wait's passes, since a pass reuses an earlier one's reads"""

    threads: dict[int, str | None] = field(default_factory=dict)
    unkeyed: list[str] = field(default_factory=list)

    def thread(self, number: int, node: object) -> None:
        updated = node.get("updatedAt") if isinstance(node, dict) else None
        found = updated if isinstance(updated, str) else None
        if number in self.threads and self.threads[number] != found:
            found = None  # read twice, and it moved between: no one time names what was judged
        self.threads[number] = found
        comments = node.get("comments") if isinstance(node, dict) else None
        info = comments.get("pageInfo") if isinstance(comments, dict) else None
        if isinstance(info, dict) and info.get("hasPreviousPage") is True:
            self.unkeyed.append(f"#{number}'s thread is cut off at 100 comments")


INPUTS: contextvars.ContextVar[Inputs | None] = contextvars.ContextVar("pr_gate_inputs", default=None)


def unkeyed(why: str) -> None:
    """S-159-3: the judgment in progress read an input no key names, so it records nothing"""
    inputs = INPUTS.get()
    if inputs is not None:
        inputs.unkeyed.append(why)


def read_thread(number: int, node: object) -> None:
    """The judgment in progress read number's thread or state (S-159-1)"""
    inputs = INPUTS.get()
    if inputs is not None:
        inputs.thread(number, node)


def cut_off(number: int, thread: dict[str, Any]) -> None:
    """S-159-3: the pull request's own thread cut off at 100 comments is an input no key names"""
    comments = thread.get("comments")
    info = comments.get("pageInfo") if isinstance(comments, dict) else None
    if isinstance(info, dict) and info.get("hasPreviousPage") is True:
        unkeyed(f"#{number}'s thread is cut off at 100 comments")
