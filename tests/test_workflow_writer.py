"""`forge.workflow_writer`: the writer that takes a workflow's own token (spec 174 section 6), who may use it, and
that no session's write goes this way"""

import subprocess
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.hub import Unsettled
from shipmill.forge.workflow_writer import WorkflowWriter

from .test_app import key_file
from .test_downstream_start import JOB, LIBRARY, TOKEN, DownstreamApi, FakeLibrary, LibraryGh, console
from .test_downstream_start import checkout as library_checkout
from .test_v2_imports import SRC, imports, module_name

USERS = {
    "shipmill.commands.downstream_start",
    "shipmill.commands.downstream_collect",
    "shipmill.forge.downstream_library",
    "shipmill.commands.upgrade",
    "shipmill.commands.propose",
    "shipmill.commands.close__proposal",
    "shipmill.commands.close__milestone",
    "shipmill.forge.release_writes",
    "shipmill.forge.upgrade_issues",
    "shipmill.commands.operate",
    "shipmill.commands.land",
    "shipmill.forge.land_gh",
}
"""Every module that may import the writer: a release command of spec 174, `upgrade --propose` in the land job
(S-174-3), or the adapter of one"""

WRITE = ["api", "-X", "POST", f"repos/{LIBRARY}/check-runs", "--input", "-"]
SESSIONS: list[tuple[dict[str, str], str]] = [
    ({}, "only in a GitHub Actions job"),
    ({"GH_TOKEN": "ghp_a-persons"}, "only in a GitHub Actions job"),
    ({"GITHUB_REPOSITORY": LIBRARY, "GH_TOKEN": "ghp_a-persons"}, "only in a GitHub Actions job"),
    ({**JOB, "SHIPMILL_GATE": "1"}, "an agent's session"),
    ({**JOB, "SHIPMILL_SESSION": "f6af1455"}, "an agent's session"),
    ({**JOB, "CLAUDECODE": "1"}, "an agent's session"),
]


@dataclass
class Gh:
    """gh answering every call alike, and what it was asked"""

    code: int = 0
    stderr: str = ""
    calls: list[tuple[list[str], str | None, str | None]] = field(default_factory=list)

    def __call__(self, args: list[str], env: Mapping[str, str], stdin: str | None) -> subprocess.CompletedProcess[str]:
        self.calls.append((args, env.get("GH_TOKEN"), stdin))
        return subprocess.CompletedProcess(args, self.code, "{}", self.stderr)


# proves: S-174-3
@pytest.mark.parametrize(("environ", "why"), SESSIONS)
def test_s174_3_a_session_cant_write_with_a_workflows_token(tmp_path: Path, environ: dict[str, str], why: str) -> None:
    """Outside a workflow's job, and in an agent's session that runs inside one, the writer isn't made, and the
    commands that use it are refused before any call"""
    with pytest.raises(ShipmillError, match=why):
        WorkflowWriter(tmp_path, "downstream start", environ=environ, gh=Gh())
    root, key = library_checkout(tmp_path), str(key_file(tmp_path))
    for words in (("start",), ("collect", "--head", "0" * 40)):
        gh, api = LibraryGh(FakeLibrary()), DownstreamApi()
        argv = ["--repo", str(root), "downstream", *words, "--pr", "12", "--app-key", key]
        code, out, err = console(argv, gh, api, environ)
        assert (code, out) == (2, "") and why in err
        assert gh.calls == [] and api.minted == []


def test_s174_3_a_job_that_passes_no_token_never_falls_back_to_the_hosts_login(tmp_path: Path) -> None:
    for environ in ({**JOB, "GH_TOKEN": ""}, {name: value for name, value in JOB.items() if name != "GH_TOKEN"}):
        with pytest.raises(ShipmillError, match="GH_TOKEN is not set"):
            WorkflowWriter(tmp_path, "downstream start", environ=environ, gh=Gh())


def test_s174_3_only_the_release_commands_import_the_writer() -> None:
    """A module that isn't listed fails here, so a session's command can't take this writer unseen"""
    found = {
        module_name(SRC, path)
        for path in SRC.rglob("*.py")
        for imp in imports(SRC, path)
        if imp.target == "shipmill.forge.workflow_writer"
        or (imp.target == "shipmill.forge" and "workflow_writer" in imp.names)
    }
    assert found == USERS


def test_the_token_goes_out_as_it_is_and_the_body_on_stdin(tmp_path: Path) -> None:
    gh = Gh()
    writer = WorkflowWriter(tmp_path, "downstream start", environ=JOB, gh=gh)
    assert writer.repo == LIBRARY
    assert writer.write(WRITE, '{"name": "x"}') == "{}"
    assert writer.read("api", f"repos/{LIBRARY}") == "{}"
    assert gh.calls == [(WRITE, TOKEN, '{"name": "x"}'), (["api", f"repos/{LIBRARY}"], TOKEN, None)]
    with pytest.raises(ValueError, match="is a write"):
        writer.read(*WRITE)


def test_a_refused_write_is_told_from_one_that_may_have_landed(tmp_path: Path) -> None:
    refused = Gh(1, "gh: Resource not accessible by integration (HTTP 403)")
    with pytest.raises(ShipmillError, match="HTTP 403") as plain:
        WorkflowWriter(tmp_path, "downstream start", environ=JOB, gh=refused).write(WRITE, "{}")
    assert not isinstance(plain.value, Unsettled)
    for unread in (Gh(1, "gh: Bad Gateway (HTTP 502)"), Gh(-9)):
        with pytest.raises(Unsettled, match="may have gone through"):
            WorkflowWriter(tmp_path, "downstream start", environ=JOB, gh=unread).write(WRITE, "{}")
