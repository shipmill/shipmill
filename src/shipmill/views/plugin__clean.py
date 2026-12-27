"""`plugin-clean`'s view: one line per install, its columns aligned, then the step a person takes"""

from shipmill.domain.gate.watch_release import PLUGIN
from shipmill.ops.plugin__clean import Outcome, PluginClean
from shipmill.views.base import Exits, View


def lines(found: PluginClean, _asked: tuple[str, ...]) -> list[str]:
    if not found.installs:
        said = [f"no project- or local-scope install of {PLUGIN} on this host"]
    else:
        said = []
        version = max(len(row.version) for row in found.installs)
        folder = max(len(row.folder) for row in found.installs)
        for row in found.installs:
            said.append(
                f"{row.action}  {row.scope:<7}  {row.version:<{version}}  {row.folder:<{folder}}  {row.note}".rstrip()
            )
            if row.left is not None:
                said.append(f"  left {row.left}: it holds more than the uninstall wrote; remove it by hand")
    return said if found.step is None else [*said, found.step]


VIEWS = (
    View(
        PluginClean,
        text=("outcome", "installs", "step"),
        exception=lines,
        exits=Exits("outcome", {Outcome.LISTED: 0, Outcome.CLEAN: 0, Outcome.LEFT: 1}),
    ),
)
