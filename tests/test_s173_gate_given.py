"""Spec 173, slice 18: what the gate's command gives its tick before any port reads: the credential its flags
name, the releases a prompt pins, and whose budget the tick reads on. `holds` names the old whole-tick cases
each test holds"""

import os
import shlex
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

import pytest

from shipmill.domain.gate.credential import KEY_PREFIX, TOKEN_DEFAULT, TOKEN_PREFIX, Credential, CredentialKind
from shipmill.domain.gate.gate_records import Reader, ReadsAs
from shipmill.domain.gate.prompt import StateScripts, details_line, product_gh
from shipmill.domain.release.version import Version
from shipmill.forge.tick_read import TickReads
from shipmill.host.claude import inspect, named_source
from shipmill.store.gates import NEEDS_SANDBOX, gate_credential

from .old_cases import holds

REPO = "acme/widgets"
OWN = Version(0, 310, 0)


# -- the releases a prompt pins


@holds("test_gate_prompt_paths::test_2219_the_prompt_names", "test_gate_prompt_paths::test_2219_without_an")
@pytest.mark.parametrize(
    ("plugin", "pin", "product"),
    [
        (Version(0, 311, 0), "0.311.0", "0.311.0"),
        (OWN, "0.310.0", "0.310.0"),
        (Version(0, 300, 0), "0.310.0", "0.300.0"),  # a plugin older than the gate may have no `state`
        (None, "0.310.0", "0.310.0"),
    ],
)
def test_a_prompt_pins_the_plugins_release(plugin: Version | None, pin: str, product: str) -> None:
    scripts = StateScripts.of(plugin, OWN)
    snapshot = Path("/w/a folder/snapshot.json")
    told, sep, _ = details_line(REPO, snapshot, ["--trusted-only"], scripts).removeprefix("Run ").partition(" for the")
    watch = ["uvx", f"shipmill=={pin}", "state", "watch", REPO, "--snapshot", str(snapshot), "--trusted-only"]
    assert sep and shlex.split(told) == watch
    assert scripts.triage() == ["uvx", f"shipmill=={pin}", "state", "triage"]
    assert product_gh(plugin, OWN) == f"uvx shipmill=={product} gh --product"


# -- the credential


@dataclass
class Looked:
    """The host's files, with every path looked at or opened"""

    looked: list[Path] = field(default_factory=list)
    opened: list[Path] = field(default_factory=list)

    def stat(self, path: Path) -> os.stat_result:
        self.looked.append(path)
        return os.stat(path)

    def read(self, path: Path) -> bytes:
        self.opened.append(path)
        return path.read_bytes()


def kept(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o600)
    return path


@holds("test_gate_api_key::test_s100_2")
@pytest.mark.parametrize("sandboxed", [True, False])
def test_a_key_file_is_read_alone_and_only_in_the_sandbox(tmp_path: Path, sandboxed: bool) -> None:
    key = kept(tmp_path / "keys" / "console", KEY_PREFIX + "03-made-up")  # built, so no line holds its shape (D-94)
    kept(tmp_path / TOKEN_DEFAULT, TOKEN_PREFIX + "01-made-up")
    files = Looked()
    found: Credential = gate_credential(named_source(None, key, tmp_path), sandboxed, REPO, partial(inspect, fs=files))
    assert found.kind is CredentialKind.API_KEY
    if sandboxed:
        assert found.refused is None and found.token is not None
        assert (files.looked, files.opened) == ([key], [key])
    else:
        assert found.refused is not None and NEEDS_SANDBOX in str(found.refused) and found.token is None
        assert (files.looked, files.opened) == ([], [])


@pytest.mark.parametrize("named", [True, False])
def test_a_token_file_needs_no_sandbox_and_the_named_one_goes_first(tmp_path: Path, named: bool) -> None:
    default = kept(tmp_path / TOKEN_DEFAULT, TOKEN_PREFIX + "01-made-up")
    other = kept(tmp_path / "mine", TOKEN_PREFIX + "01-other")
    files = Looked()
    source = named_source(other if named else None, None, tmp_path)
    found = gate_credential(source, False, REPO, partial(inspect, fs=files))
    assert found.kind is CredentialKind.TOKEN_FILE and files.opened == [other if named else default]


# -- whose budget the tick reads on


@holds("test_gate_real_ticks::test_with")
def test_with_the_app_out_of_reach_a_tick_reads_as_the_host_and_the_next_as_the_app() -> None:
    why = ReadsAs(Reader.HOST, "GET /app: no network")
    environ = {"PATH": "/bin"}
    ticks = [TickReads(lambda: (why, None), environ), TickReads(lambda: (ReadsAs(Reader.APP), "made-up"), environ)]
    assert [reads.reads_as for reads in ticks] == [None, None]  # asked at the first read
    assert ticks[0].env() is None
    app = ticks[1].env()
    assert app is not None and app["GH_TOKEN"] == "made-up"
    assert [reads.reads_as for reads in ticks] == [why, ReadsAs(Reader.APP)]
    assert environ == {"PATH": "/bin"}
