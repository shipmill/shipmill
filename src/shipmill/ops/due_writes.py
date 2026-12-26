"""When a tick runs its two writes, the upgrade issues and the permission issue (D-171)"""

from collections.abc import Callable
from dataclasses import dataclass, field, replace

from shipmill.domain.gate.proposed import ConfigDigest, WriteRun, WriteRuns
from shipmill.domain.release.version import Version
from shipmill.ops.permission_issue import SweptPermissions
from shipmill.ops.upgrade_issue import SweptUpgrades


@dataclass(slots=True)
class Proposing:
    """#2503 (D-171): a tick's upgrade proposal and permission notice, each run on the first
    tick after what it last ran at changed, and on a sweep after a failure, never just because
    the tick sweeps. The proposal follows the gate's version and the config at the default
    branch's head (config gives its digest, None without one); the notice the version alone.
    Without an App each runs on the same trigger, reads nothing, and says so. ran is
    proposed.json as the tick leaves it, saved once the tick stands"""

    last: WriteRuns
    version: Version
    upgrade: Callable[[], SweptUpgrades] | None
    config: Callable[[], ConfigDigest | None]
    notice: Callable[[], SweptPermissions] | None
    ran: WriteRuns = field(init=False)

    def __post_init__(self) -> None:
        self.ran = self.last

    def upgrades(self, sweeping: bool) -> SweptUpgrades | None:
        if self.upgrade is None:
            return None
        now = WriteRun(self.version, self.config(), False)
        if self.last.upgrades is not None and not self.last.upgrades.due(now, sweeping):
            return None
        found = self.upgrade()
        failed = found.stored is not None and found.stored.error is not None
        self.ran = replace(self.ran, upgrades=replace(now, failed=failed))
        return found

    def permissions(self, sweeping: bool) -> SweptPermissions | None:
        if self.notice is None:
            return None
        now = WriteRun(self.version, None, False)
        if self.last.permissions is not None and not self.last.permissions.due(now, sweeping):
            return None
        found = self.notice()
        failed = found.stored is not None and found.stored.error is not None
        self.ran = replace(self.ran, permissions=replace(now, failed=failed))
        return found
