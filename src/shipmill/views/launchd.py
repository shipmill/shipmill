"""`launchd`'s views: what was installed or removed, and with `--print` the bare plist, to write to a file"""

from shipmill.commands.launchd import JobInstalled, JobPrinted, JobRemoved
from shipmill.views.base import View


def installed(found: JobInstalled, asked: tuple[str, ...]) -> list[str]:
    return [
        f"installed {found.plist}: a pre-check every {found.interval} min, the change check on the tick that"
        f" sees a move, log {found.log}",
        f"prompt: {found.prompt}",
    ]


def removed(found: JobRemoved, asked: tuple[str, ...]) -> list[str]:
    return [f"no launchd job for {found.repo}" if found.plist is None else f"removed {found.plist}"]


VIEWS = (
    View(JobInstalled, ("plist", "interval", "log", "prompt"), exception=installed),
    View(JobPrinted, bare="document"),
    View(JobRemoved, ("repo", "plist"), exception=removed),
)
