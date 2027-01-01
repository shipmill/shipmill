"""#3818, step 1: `state setup` reads the install a gate session loads, and whether it is behind the latest release,
from the SHIPMILL_VERSION row's fields (`loads`, `session`, `behind`, `latest`), never from its detail's words.
What it prints is what reading the detail gave before"""

from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.commands._state_setup.host_rows import outdated_rows
from shipmill.commands._state_setup.row import Row, State
from shipmill.domain.gate.watch_plugin import plugin_rows
from shipmill.domain.gate.watch_row import SHIPMILL_VERSION, WatchRow, made

REPO = Path("/work/r")
GATE = REPO / "tmp" / "shipmill-gate"
BEHIND = "gate: a session loads user 0.80.1 (/w/r), older than v0.81.0"


def install(scope: str, version: str, where: Path | None = None) -> dict[str, object]:
    found: dict[str, object] = {"id": "shipmill@shipmill", "scope": scope, "version": version}
    return found if where is None else {**found, "projectPath": str(where)}


def watched(plugins: object, session: Path | None = REPO) -> list[WatchRow]:
    return plugin_rows(
        plugins,
        None,
        "v0.32.1",
        [REPO],
        [GATE],
        session,
        None,
        None,
        is_dir=lambda _: True,
        resolve=lambda path: path,
        pinned_cli=lambda: ("uvx", "shipmill==0.32.1"),
    )


def version_row(detail: str, behind: bool) -> WatchRow:
    return made(
        SHIPMILL_VERSION,
        "shipmill",
        detail,
        latest="v0.81.0",
        loads=("user", "0.80.1"),
        session=Path("/w/r"),
        behind=behind,
    )


def test_3818_the_session_row_comes_from_the_version_rows_fields_whatever_its_detail_says() -> None:
    assert outdated_rows([version_row("worded another way", behind=True)]) == [Row(State.PLUGIN_OUTDATED, BEHIND)]
    said = "latest v0.81.0; plugin: user 0.80.1; a session loads user 0.80.1 (/w/r), older than v0.81.0"
    assert outdated_rows([version_row(said, behind=False)]) == []  # its words say behind, its field doesn't


@pytest.mark.parametrize(
    "plugins",
    [
        pytest.param([install("user", "0.32.1"), install("local", "0.31.0", REPO)], id="a local install behind"),
        pytest.param([install("user", "0.31.0")], id="the user install behind"),
        pytest.param([install("user", "0.32.1")], id="up to date"),
        pytest.param([install("local", "0.31.0", Path("/elsewhere"))], id="a session loads none"),
    ],
)
def test_3818_state_setups_rows_are_what_the_detail_read_back_gave(plugins: object) -> None:
    rows = watched(plugins)
    version = rows[0]
    assert version.state == SHIPMILL_VERSION and version.session == REPO
    loads = f"{version.subject}: {version.detail}".partition("; a session loads ")[2].partition(";")[0]
    before = [f"gate: a session loads {loads}"] if ", older than v" in loads else []
    found = [row.detail for row in outdated_rows([version]) if row.detail.startswith("gate:")]
    assert found == before
    assert outdated_rows([replace(version, detail="worded another way")]) == outdated_rows([version])


def test_3818_a_version_row_without_a_session_names_none() -> None:
    (version,) = [row for row in watched([install("user", "0.31.0")], session=None) if row.state == SHIPMILL_VERSION]
    assert (version.loads, version.session, version.behind) == (None, None, False)
    assert [row.detail for row in outdated_rows([version])] == []


def test_3818_only_a_version_row_carries_a_session_or_a_lag() -> None:
    with pytest.raises(ValueError, match="what its detail says"):
        made("LOOP", "x", "y", session=REPO)
    with pytest.raises(ValueError, match="what its detail says"):
        made("LOOP", "x", "y", behind=True)
