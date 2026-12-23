"""Spec 166 section 4 (O-4): the base protocol of a write's hub, what an operation reaches GitHub
through. Each family's narrower hub (`answer.Hub`, `asking.Hub`, `progress.ProgressHub`,
`readings.ReadingsHub`, `wait.WaitHub` and the rest) stays in its module and moves onto this base
with its operation in 4.2.
"""

from typing import Protocol


class Hub(Protocol):
    """O-4: what every write's hub declares: the repo it writes to, owner/name, which an
    operation names in what it touched. A family's hub adds its own reads and writes"""

    @property
    def repo(self) -> str:
        """The repo the hub writes to, owner/name"""
        ...
