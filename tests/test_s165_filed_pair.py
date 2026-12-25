"""Spec 165 build 1: the `[agents] self_found_held_since` key (S-165-1), and the `filed
origin=gate|steered` pair `shipmill gh issue create` writes into every body it files, under any
`item` pair the body opens with, refusing one written by hand (S-165-2). GitHub is a fake and
nothing reaches the network"""

import datetime as dt
import io
import tomllib
from pathlib import Path

import pytest

from shipmill import item_marks, marker_text
from shipmill.agent_marker import carries, marked
from shipmill.agents import AgentsConfig, gh_identity_of
from shipmill.app_gh import NO_PAIRS, filed_body, hold_writer_by_operation, marked_args
from shipmill.cli import main
from shipmill.config import Table
from shipmill.domain.items.origin import GATE_ENV, Origin
from shipmill.errors import ReleaseError
from shipmill.model import FILED_KIND, Marker
from shipmill.operations import Code, Refused
from shipmill.policy.refused_key import KeyCode

from .test_app import APP_ID, FakeSigner, key_file
from .test_app_gh import WITH_APP, Host, ItemReads, Runner, checkout, host
from .test_app_token import MintApi

__all__ = ["host"]  # the fixture, used here by name

GATE = {GATE_ENV: "1"}
ITEM = item_marks.pair("o/r", builds="docs/specs/165-self-found-hold.md")


def agents(text: str) -> AgentsConfig:
    return AgentsConfig.parse(Table(tomllib.loads('[agents]\nprompt = "/t"\n' + text), "shipmill.toml").table("agents"))


def no_read(flag: str, path: str) -> str:
    raise AssertionError(f"no body file is read here: {flag} {path}")


def read_file(flag: str, path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def filed_of(body: str) -> list[Marker]:
    """The `filed` markers among the pairs that open body"""
    return [m for m in marker_text.opening(body, "o/r") if isinstance(m, Marker) and m.kind == FILED_KIND]


def sent_body(args: list[str]) -> str:
    """The --body marked_args handed gh: the last one"""
    return [value for name, value in zip(args, args[1:], strict=False) if name == "--body"][-1]


# -- S-165-1: the key --------------------------------------------------------------------------


def test_s165_1_the_key_loads_as_a_date_with_app_id() -> None:
    found = agents(f"app_id = {APP_ID}\nself_found_held_since = 2026-12-12\n")
    assert found.self_found_held_since == dt.date(2026, 12, 12)
    assert found.refused == ()


def test_s165_1_a_config_without_the_key_loads_as_before() -> None:
    assert agents(f"app_id = {APP_ID}\n").self_found_held_since is None
    assert agents("").self_found_held_since is None
    assert agents("").refused == ()


def test_s165_1_without_app_id_the_key_is_refused_naming_it_and_why_and_the_rest_loads() -> None:
    found = agents("self_found_held_since = 2026-12-12\nparked_days = 3\n")
    assert found.self_found_held_since is None  # only the hold stops
    assert found.parked_days == 3  # the rest of the config loads
    (refusal,) = found.refused
    assert refusal.code is KeyCode.MALFORMED
    assert refusal.named == "[agents] self_found_held_since (spec 165)"
    assert "needs [agents] app_id" in refusal.message
    assert "an issue the App filed" in refusal.message
    assert refusal.message.endswith("the self-found hold is off")


@pytest.mark.parametrize(
    "value",
    ['"2026-12-12"', "2026-12-12T09:00:00Z", "2026-12-12T09:00:00", "20261212", "true"],
)
def test_s165_1_a_value_that_is_no_date_is_refused_naming_the_key(value: str) -> None:
    with pytest.raises(ReleaseError, match=r"\[agents\]: self_found_held_since must be a date"):
        agents(f"app_id = {APP_ID}\nself_found_held_since = {value}\n")


def test_s165_1_shipmill_gh_still_reads_its_identity_from_a_config_whose_key_is_refused(tmp_path: Path) -> None:
    root = checkout(tmp_path, '[agents]\nprompt = "/t"\nidentity = "host"\nself_found_held_since = 2026-12-12\n')
    assert gh_identity_of(root).identity.value == "host"


# -- S-165-2: the pair, where it goes ----------------------------------------------------------


def test_s165_2_the_pair_goes_under_the_item_pair_the_body_opens_with() -> None:
    body = f"{ITEM}\nBuilds part of spec S-165.\n\nWritten by shipmill."
    found = filed_body(body, Origin.GATE)
    lines = found.split("\n")
    assert lines[:2] == ITEM.split("\n")  # the item pair stays first
    assert lines[2] == "Filed from a gate session."
    assert lines[3] == "<!-- shipmill:filed origin=gate -->"
    assert "\n".join(lines[4:]) == "Builds part of spec S-165.\n\nWritten by shipmill."
    signed = marked(found)
    assert item_marks.read(signed, "o/r") == item_marks.read(marked(body), "o/r")
    assert [m.values["origin"].text for m in filed_of(signed)] == ["gate"]  # type: ignore[union-attr]


def test_s165_2_a_body_no_pair_opens_gets_the_pair_above_it() -> None:
    found = filed_body("Some prose.\n\nMore.", Origin.STEERED)
    assert found == "Filed from a steered session.\n<!-- shipmill:filed origin=steered -->\n\nSome prose.\n\nMore."
    assert len(filed_of(marked(found))) == 1
    assert filed_body("", Origin.STEERED) == "Filed from a steered session.\n<!-- shipmill:filed origin=steered -->"


def test_s165_2_the_pair_keeps_the_body_s_crlf_line_ends_and_a_body_that_is_the_pair_alone() -> None:
    crlf = ITEM.replace("\n", "\r\n") + "\r\nText.\r\n"
    found = filed_body(crlf, Origin.GATE)
    assert found == ITEM.replace("\n", "\r\n") + (
        "\r\nFiled from a gate session.\r\n<!-- shipmill:filed origin=gate -->\r\nText.\r\n"
    )
    alone = filed_body(ITEM, Origin.GATE)
    assert alone == f"{ITEM}\nFiled from a gate session.\n<!-- shipmill:filed origin=gate -->"


# -- S-165-2: shipmill gh issue create writes it -----------------------------------------------


@pytest.mark.parametrize(("environ", "origin"), [(GATE, "gate"), ({}, "steered"), ({GATE_ENV: "0"}, "steered")])
def test_s165_2_issue_create_opens_the_body_file_with_the_pair_by_the_environment(
    tmp_path: Path, environ: dict[str, str], origin: str
) -> None:
    path = tmp_path / "body.md"
    path.write_text(f"{ITEM}\nBuilds part of spec S-165.\n", encoding="utf-8")
    for create in ("create", "new"):
        args = marked_args(["issue", create, "-t", "t", "--body-file", str(path)], read_file, environ)
        body = sent_body(args)
        assert carries(body)
        assert body.split("\n")[:2] == ITEM.split("\n")
        assert body.split("\n")[3] == f"<!-- shipmill:filed origin={origin} -->"
        hold_writer_by_operation(args, NO_PAIRS, no_read)  # its own pair passes the writer check


def test_s165_2_an_inline_body_and_one_from_stdin_get_the_pair_too() -> None:
    inline = sent_body(marked_args(["issue", "create", "-t", "t", "-b", "Prose."], no_read, GATE))
    assert inline.startswith("Filed from a gate session.\n<!-- shipmill:filed origin=gate -->\n\nProse.")

    def stdin(flag: str, path: str) -> str:
        assert (flag, path) == ("-F", "-")
        return "From stdin."

    piped = sent_body(marked_args(["issue", "create", "-t", "t", "-F", "-"], stdin, {}))
    assert piped.startswith("Filed from a steered session.\n<!-- shipmill:filed origin=steered -->\n\nFrom stdin.")


def test_s165_2_only_issue_create_writes_it() -> None:
    for args in (
        ["issue", "comment", "1", "-b", "Prose."],
        ["pr", "comment", "1", "-b", "Prose."],
        ["pr", "review", "1", "--comment", "-b", "Prose."],
    ):
        assert "shipmill:filed" not in sent_body(marked_args(args, no_read, GATE))


def test_s165_2_a_body_file_that_holds_a_filed_pair_is_refused(tmp_path: Path) -> None:
    pair = "Filed from a gate session.\n<!-- shipmill:filed origin=gate -->"
    for body in (f"{ITEM}\n{pair}\nText.", f"Prose first.\n\n{pair}\n\nAnd after.", pair):
        path = tmp_path / "body.md"
        path.write_text(body, encoding="utf-8")
        with pytest.raises(Refused) as raised:
            marked_args(["issue", "create", "-t", "t", "--body-file", str(path)], read_file, GATE)
        refusal = raised.value.refusals[0]
        assert refusal.code is Code.WRITER_BY_OPERATION
        assert "a `filed` pair, which `" in refusal.message


def test_s165_2_an_operation_s_own_record_route_writes_no_pair_and_still_refuses_a_hand_one() -> None:
    # the pool review's issue and a question's go through `shipmill gh issue create` as their operation's record
    args = ["issue", "create", "-t", "t", "-b", "Pool review.\n<!-- shipmill:pool-review -->"]
    assert "shipmill:filed" not in sent_body(marked_args(args, no_read, GATE, operation=True))
    pair = "Filed from a gate session.\n<!-- shipmill:filed origin=gate -->"
    with pytest.raises(Refused) as raised:
        marked_args(["issue", "create", "-t", "t", "-b", pair], no_read, GATE, operation=True)
    assert raised.value.refusals[0].code is Code.WRITER_BY_OPERATION


def test_s165_2_a_filed_pair_in_a_comment_is_refused_by_the_writer_check() -> None:
    pair = "Filed from a gate session.\n<!-- shipmill:filed origin=gate -->"
    with pytest.raises(Refused) as raised:
        hold_writer_by_operation(["issue", "comment", "1", "--body", marked(pair)], NO_PAIRS, no_read)
    assert raised.value.refusals[0].code is Code.WRITER_BY_OPERATION


def _create(tmp_path: Path, host: Host, body: str, environ: dict[str, str], runner: Runner) -> None:
    """`shipmill gh issue create --body-file` as the App, gh being runner"""
    root = checkout(tmp_path, WITH_APP)
    path = tmp_path / "body.md"
    path.write_text(body, encoding="utf-8")
    main(
        ["--repo", str(root), "gh", "--app-key", str(key_file(tmp_path)), "issue", "create", "-t", "t"]
        + ["--body-file", str(path)],
        api=MintApi(),
        signer=FakeSigner(),
        environ=host.env(**environ),
        home=host.home,
        gh_runner=runner,
        gh_feed=lambda argv, env, fed: runner(argv, env),
        gh_capture=ItemReads([]),
        stdin=io.StringIO(""),
    )


@pytest.mark.parametrize(("environ", "origin"), [(GATE, "gate"), ({}, "steered")])
def test_s165_2_shipmill_gh_issue_create_hands_gh_the_body_with_the_pair(
    tmp_path: Path, host: Host, environ: dict[str, str], origin: str
) -> None:
    runner = Runner(code=0)
    _create(tmp_path, host, f"{ITEM}\nText.\n", environ, runner)
    (argv, _), *_ = runner.calls
    pair = [f"Filed from a {origin} session.", f"<!-- shipmill:filed origin={origin} -->"]
    assert sent_body(argv).split("\n")[:4] == [*ITEM.split("\n"), *pair]


def test_s165_2_shipmill_gh_refuses_a_hand_filed_pair_and_runs_no_gh(tmp_path: Path, host: Host) -> None:
    runner = Runner(code=0)
    with pytest.raises(Refused) as raised:
        _create(tmp_path, host, "Filed from a gate session.\n<!-- shipmill:filed origin=gate -->\n", GATE, runner)
    assert raised.value.refusals[0].code is Code.WRITER_BY_OPERATION
    assert runner.calls == []
