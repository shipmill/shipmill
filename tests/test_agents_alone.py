"""S-175-27: `shipmill gh` and the writes read the config's [agents] alone. A key shipmill doesn't know is read
past; a value it can't read refuses, so no write falls back to the person's login"""

from pathlib import Path

import pytest

from shipmill import refused
from shipmill.domain.errors import ShipmillError
from shipmill.forge.person_reads import settled
from shipmill.forge.writer import AppReach, Writer, say_refused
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
def test_s175_27_identity_none_beside_a_removed_key_still_writes_as_nobody(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str], flags: tuple[str, ...]
) -> None:
    root, runner = checkout(tmp_path, AGENTS + 'identity = "none"\ncredit = "off"\n[lanes]\nbad = 1\n'), Runner()
    assert gh_identity(root).identity is WriteAs.NONE
    with pytest.raises(ShipmillError, match="owner chose that agents don't write"):
        sent(root, host, runner, *flags)
    assert runner.calls == []
    assert "refused: [agents] credit was removed" in capsys.readouterr().err


def test_s175_27_a_broken_table_elsewhere_stops_no_write(tmp_path: Path, host: Host) -> None:
    root, runner = checkout(tmp_path, AGENTS + 'identity = "host"\n[lanes]\nbad = 1\n'), Runner(code=0)
    assert sent(root, host, runner) == 0
    assert len(runner.calls) == 1


def test_s175_27_an_unmet_requires_stops_no_write(tmp_path: Path, host: Host) -> None:
    root, runner = checkout(tmp_path, 'requires = ">=99.0"\n' + AGENTS + 'identity = "host"\n'), Runner(code=0)
    assert sent(root, host, runner) == 0
    assert len(runner.calls) == 1


REMOVED = (refused.PLUGIN_UPDATE.key, *refused.DEPRECATED_AGENTS)


@pytest.mark.parametrize("key", REMOVED)
def test_s175_27_a_key_shipmill_removed_stops_no_write_and_is_named_with_its_fix(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str], key: str
) -> None:
    root, runner = checkout(tmp_path, AGENTS + f'identity = "host"\n{key} = true\n'), Runner(code=0)
    say_refused.cache_clear()
    assert sent(root, host, runner) == 0
    assert len(runner.calls) == 1
    said = capsys.readouterr().err
    assert f"refused: [agents] {key} was removed" in said and "delete it" in said
    Writer(root, REPO, "claim", environ=host.env(), home=host.home, reach=AppReach.real(TokenFiles()))


@pytest.mark.parametrize(
    ("lines", "key", "flags"),
    [
        ("app_idd = 7\n", "app_idd", ()),
        ("app_idd = 7\n", "app_idd", ("--as-host",)),
        ('app_id = 7\nidentiy = "none"\n', "identiy", ()),
        ('identiy = "none"\n', "identiy", ("--as-host",)),
        ('identity = "host"\nzzz = 1\n', "zzz", ()),
    ],
)
def test_s175_27_a_key_no_release_knew_stops_every_write(
    tmp_path: Path, host: Host, lines: str, key: str, flags: tuple[str, ...]
) -> None:
    root, runner = checkout(tmp_path, AGENTS + lines), Runner(code=0)
    with pytest.raises(ShipmillError, match=rf"\[agents\] {key}: no key shipmill reads") as stopped:  # exit 2
        sent(root, host, runner, *flags)
    assert stopped.value.fix == "correct the name or delete it in .github/shipmill.toml"
    with pytest.raises(ShipmillError, match=key):
        Writer(root, REPO, "claim", environ=host.env(), home=host.home, reach=AppReach.real(TokenFiles()))
    assert runner.calls == []


def test_s175_27_a_read_goes_on_past_a_key_no_release_knew_and_says_so(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root, runner = checkout(tmp_path, AGENTS + "app_idd = 7\n"), Runner(code=0)
    say_refused.cache_clear()
    code = main(
        ["--repo", str(root), "gh", "issue", "view", "250"],
        api=MintApi(),
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_runner=runner,
    )
    assert code == 0 and len(runner.calls) == 1
    assert "refused: [agents] app_idd is no key shipmill reads" in capsys.readouterr().err
    say_refused.cache_clear()
    assert settled(root, REPO, None, host.env(), host.home, TokenFiles()).env is None
    assert "refused: [agents] app_idd is no key shipmill reads" in capsys.readouterr().err
