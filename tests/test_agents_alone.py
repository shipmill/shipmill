"""S-175-27: `shipmill gh` and the writes read the config's [agents] alone. A key shipmill doesn't know is read
past; a value it can't read refuses, so no write falls back to the person's login"""

from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.forge.writer import AppReach, Writer
from shipmill.host.checkout import gh_identity
from shipmill.policy.agents import WriteAs
from shipmill.store.token_files import TokenFiles

from .gh_main import main
from .test_app import REPO, FakeSigner
from .test_app_gh import Host, Runner, checkout, host
from .test_app_token import MintApi

__all__ = ["host"]  # the fixture

AGENTS = '[agents]\nprompt = "/t"\n'
MALFORMED = [
    pytest.param('app_id = "seven"\n', "app_id", id="app_id"),
    pytest.param('identity = "person"\n', "identity", id="identity"),
    pytest.param('app_id = 7\nauthor = "me"\n', "author", id="author"),
    pytest.param("app_idd = 7\n", "app_idd is no key shipmill reads; did you mean app_id", id="app_id mistyped"),
    pytest.param('app_id = 7\nidentiy = "none"\n', "did you mean identity", id="identity mistyped"),
    pytest.param('app_id = 7\nAutor = "app"\n', "did you mean author", id="author mistyped"),
    pytest.param("app_id = \n", "TOML|Invalid value", id="not TOML"),
]
WRITE = ["issue", "comment", "250", "--body", "x"]


def sent(root: Path, host: Host, runner: Runner, *flags: str) -> int:
    return main(
        ["--repo", str(root), "gh", *flags, *WRITE],
        api=MintApi(),
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_runner=runner,
    )


@pytest.mark.parametrize("flags", [(), ("--as-host",)], ids=["plain", "as-host"])
@pytest.mark.parametrize(("line", "said"), MALFORMED)
def test_s175_27_a_value_that_cant_be_read_refuses_the_write_before_any_gh(
    tmp_path: Path, host: Host, line: str, said: str, flags: tuple[str, ...]
) -> None:
    root, runner = checkout(tmp_path, AGENTS + line), Runner()
    with pytest.raises(ShipmillError, match=said):  # exit 2
        sent(root, host, runner, *flags)
    assert runner.calls == []


@pytest.mark.parametrize(("line", "said"), MALFORMED)
def test_s175_27_an_operations_writer_refuses_it_too(tmp_path: Path, host: Host, line: str, said: str) -> None:
    root = checkout(tmp_path, AGENTS + line)
    with pytest.raises(ShipmillError, match=said):
        gh_identity(root)
    with pytest.raises(ShipmillError, match=said):
        _ = Writer(root, REPO, "claim", environ=host.env(), home=host.home, reach=AppReach.real(TokenFiles())).app


@pytest.mark.parametrize("flags", [(), ("--as-host",)], ids=["plain", "as-host"])
def test_s175_27_identity_none_beside_an_unknown_key_still_writes_as_nobody(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str], flags: tuple[str, ...]
) -> None:
    root, runner = checkout(tmp_path, AGENTS + 'identity = "none"\nzzz = 1\n[lanes]\nbad = 1\n'), Runner()
    assert gh_identity(root).identity is WriteAs.NONE
    with pytest.raises(ShipmillError, match="owner chose that agents don't write"):
        sent(root, host, runner, *flags)
    assert runner.calls == []
    assert "refused: [agents] zzz " in capsys.readouterr().err


def test_s175_27_a_broken_table_elsewhere_stops_no_write(tmp_path: Path, host: Host) -> None:
    root, runner = checkout(tmp_path, AGENTS + 'identity = "host"\n[lanes]\nbad = 1\n'), Runner(code=0)
    assert sent(root, host, runner) == 0
    assert len(runner.calls) == 1


def test_s175_27_an_unmet_requires_stops_no_write(tmp_path: Path, host: Host) -> None:
    root, runner = checkout(tmp_path, 'requires = ">=99.0"\n' + AGENTS + 'identity = "host"\n'), Runner(code=0)
    assert sent(root, host, runner) == 0
    assert len(runner.calls) == 1
