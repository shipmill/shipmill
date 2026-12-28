"""The rows of shipmill itself on this host: the plugin's installs, the gate's own CLI and what PyPI serves"""

from collections.abc import Callable
from dataclasses import dataclass

from shipmill.commands._doctor.row import Row, Status
from shipmill.commands._doctor.texts import LATEST, SESSION_LOADS
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.plugin_install import GateCli, PyPI, publish_fix
from shipmill.domain.gate.watch_plugin import USER_UPDATE
from shipmill.domain.gate.watch_release import PLUGIN
from shipmill.domain.release.version import Version
from shipmill.policy.requires import FILE as CONFIG_FILE
from shipmill.policy.requires import Requires


@dataclass(frozen=True, slots=True)
class PluginRow:
    """One of github-ship-watch's SHIPMILL_VERSION or SHIPMILL_OUTDATED rows"""

    state: str
    subject: str
    detail: str


type PluginRows = Callable[[], list[PluginRow]]  # the rows, or ShipmillError when they can't be read


def plugin_rows(
    read: PluginRows, gate_cli: GateCli | None, bound: Requires | None, pypi: Callable[[Version], PyPI] | None
) -> list[Row]:
    """The shipmill@shipmill installs on this host that apply to the repo, as `status` reads
    them (spec 031): the user install behind the latest release, and the project- and
    local-scope installs on the host as one PLUGIN_SHADOWING row, are each a WARN with its fix
    (spec 039); the versions row, which names the install a session loads, passes. The gate's own CLI behind the latest
    release is a WARN with its fix (S-031-17), and so is a config whose requires the version
    sessions load doesn't meet (S-031-19). None of them holds the gate, nor does PyPI (D-164):
    pypi asks PyPI for the version sessions load, and a 404 is a WARN with the publish fix
    (#569), as the gate can't re-execute on that version then; None asks nothing. A failed read
    is a WARN, never a crash"""
    try:
        installs = read()
    except ShipmillError as exc:
        return [Row(Status.WARN, "plugin", f"can't read the shipmill plugin's installs: {exc}")]
    rows = []
    latest, loads = None, None
    for row in installs:
        if row.state == "SHIPMILL_VERSION":
            rows.append(Row(Status.PASS, "plugin", row.detail))
            found = LATEST.match(row.detail)
            latest = None if found is None else Version.of_tag(found.group(1))
            loads = SESSION_LOADS.search(row.detail)
        elif row.state in ("SHIPMILL_OUTDATED", "PLUGIN_SHADOWING"):  # S-039-6: a person's fix, a WARN
            rows.append(Row(Status.WARN, "plugin", f"{row.subject} {row.detail}"))
        else:
            raise ShipmillError(f"watch_state.py's shipmill_rows returned a {row.state} row")
    if gate_cli is not None and latest is not None and gate_cli.owes(latest):
        rows.append(Row(Status.WARN, "gate cli", gate_cli.line(latest)))
    if bound is not None and loads is not None and not bound.met(Version.parse(loads.group(2))):
        scope, version = loads.group(1), loads.group(2)
        lower = f"or lower requires in {CONFIG_FILE}"
        if latest is not None and bound.met(latest):
            fix = f"{USER_UPDATE}; {lower}"  # S-039-2: the user install, whatever scope sessions load
        else:
            fix = f"release shipmill {bound.floor[0]}.{bound.floor[1]}.{bound.floor[2]} or later, {lower}"
        detail = (
            f"{CONFIG_FILE} requires shipmill {bound}, but sessions in the gate's folder load {PLUGIN} {version}"
            f" ({scope} scope), whose shipmill commands refuse the config; fix: {fix}"
        )
        rows.append(Row(Status.WARN, "requires", detail))
    if pypi is not None and loads is not None:
        rows.append(pypi_row(pypi(Version.parse(loads.group(2)))))
    return rows


def pypi_row(answer: PyPI) -> Row:
    """#569, spec 031's "Report, don't pause": a 404 is a WARN with the publish fix, as the gate
    can't re-execute on the version sessions load until PyPI serves it and runs on its own
    (D-164); no answer, or another, is a WARN, as the tick starts the session then"""
    if answer.waits:
        detail = (
            f"plugin {answer.version} isn't on PyPI: {answer.url} answers 404, so the gate can't re-execute on it"
            f" and runs on its own version until PyPI serves it; fix: {publish_fix(answer.version)}"
        )
        return Row(Status.WARN, "pypi", detail)
    if answer.status == 200:
        return Row(Status.PASS, "pypi", f"PyPI serves shipmill {answer.version}, the version sessions load")
    return Row(Status.WARN, "pypi", answer.lines()[0])
