"""Spec 087, Per item (#1650): a sandboxed launch reads its item's `sandbox:<kind>` labels and
the newest `labeled` or `unlabeled` event of each, and opens a kind [agents.sandbox.grant] declares only for a
label a user with write access or above added (S-087-22); a bot's, an untrusted user's, or an
unread event's label opens nothing (S-087-23), nor does an undeclared kind's (S-087-24); the
grant is read anew at each launch and kept nowhere (S-087-25)"""

import json
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from shipmill.agents import AgentsConfig
from shipmill.autonomy import Hold
from shipmill.domain.gate.gate_records import Action
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.domain.items.credit import Actor
from shipmill.errors import ReleaseError
from shipmill.host.claude_session import ClaudeCli
from shipmill.host.git import Git, state_dir
from shipmill.host.sandbox_grant import Deferred, Grant, LabelEvent, granted
from shipmill.host.session_sandbox import item_granting
from shipmill.policy.sandbox import MACOS, Domain, GrantKind, SandboxConfig, SandboxPath
from shipmill.store.gate_records import TICK

from .old_tick import Decision, load_tick, tick_lines
from .test_app import APP_ID, BOT, REPO
from .test_gate import NO_PRUNE, NOW
from .test_gate_app import Prepared, gh_path
from .test_gate_headless import (
    SESSION,
    STARTED,
    Reads,
    Spawned,
    app_check_for,
    headless,
    interactive,
    login,
    same,
)
from .test_sandbox_launch import checkout, home, sandboxer
from .tick_cases import gate

__all__ = ["checkout", "home"]  # pytest's fixtures, imported for this module's tests

GRANTED_DOMAIN = "api.staging.example.com"
DECLARED = SandboxConfig(
    domains=(Domain("registry.npmjs.org"),),
    grant=SandboxConfig(
        domains=(Domain(GRANTED_DOMAIN),),
        write=(SandboxPath("~/data"),),
        local_ports=True,
    ),
)
ITEM = Finding("ISSUES", REPO, "NEEDS_PR #7", True, (), "triage")
OTHER = Finding("ISSUES", REPO, "NEEDS_PR #9", True, (), "triage")
AMY = Actor("amy", False)
BOB = Actor("bob", False)
APP_BOT = Actor("shipmill-demo[bot]", True)
DEPENDABOT = Actor("dependabot[bot]", True)


@dataclass
class FakeGrantReads:
    """GitHub as the grant reads it: each item's labels and labeled events, each login's
    permission; a missing entry, or one set to an error, fails as gh does"""

    labels: dict[int, tuple[str, ...]] = field(default_factory=dict)
    events: dict[int, tuple[LabelEvent, ...] | ReleaseError] = field(default_factory=dict)
    permissions: dict[str, str | ReleaseError] = field(default_factory=dict)
    asked: list[str] = field(default_factory=list)

    def item_labels(self, number: int) -> tuple[str, ...]:
        self.asked.append(f"labels #{number}")
        return self.labels.get(number, ())

    def label_events(self, number: int) -> tuple[LabelEvent, ...]:
        self.asked.append(f"events #{number}")
        found = self.events.get(number, ())
        if isinstance(found, ReleaseError):
            raise found
        return found

    def credit_permission(self, login: str) -> str:
        self.asked.append(f"permission {login}")
        found = self.permissions.get(login, ReleaseError(f"gh api collaborators/{login}/permission failed: HTTP 404"))
        if isinstance(found, ReleaseError):
            raise found
        return found


def labelled(*pairs: tuple[str, Actor | None], number: int = 7, **permissions: str) -> FakeGrantReads:
    """Item number carrying each label, added by its actor; each login's permission"""
    return FakeGrantReads(
        labels={number: tuple(label for label, _ in pairs)},
        events={number: tuple((label, actor, True) for label, actor in pairs)},
        permissions=dict(permissions),
    )


def launch_tick(
    git: Git, home: Path, reads: FakeGrantReads | None, item: Finding = ITEM, agents: AgentsConfig | None = None
) -> tuple[Decision, dict[str, Any]]:
    """One real tick handing item, sandboxed with DECLARED: its decision and its --settings"""
    spawned = Spawned()
    decision, launched, _, _ = gate(
        git,
        REPO,
        lambda: agents or headless(),
        ClaudeCli([], run=spawned.runner, spawn=spawned),
        Reads(rows=[item]),
        NOW,
        Hold,
        NO_PRUNE,
        login=login,
        started=same(STARTED),
        new_session=lambda: SESSION,
        sandbox=sandboxer(git, home, DECLARED),
        grants=reads,
    )
    assert decision.action is Action.LAUNCH and launched is not None
    if not spawned.commands:
        return decision, {}
    [(cmd, _, _)] = spawned.commands
    settings: dict[str, Any] = json.loads(cmd[cmd.index("--settings") + 1])
    return decision, settings


def plain(git: Git, home: Path) -> dict[str, Any]:
    """The sandbox and permissions the same launch passes with no grant"""
    return boxed(sandboxer(git, home, DECLARED)(None).settings)


def boxed(settings: Mapping[str, object]) -> dict[str, Any]:
    """The settings' sandbox and permissions, less denyWrite, which lists the state dir's
    entries as they stand, and the tick adds its own records there"""
    found: dict[str, Any] = json.loads(
        json.dumps({"sandbox": settings["sandbox"], "permissions": settings["permissions"]})
    )
    del found["sandbox"]["filesystem"]["denyWrite"]
    return found


def first_line(decision: Decision) -> str:
    return tick_lines(decision, str(SESSION), (), (), dry_run=False)[0]


def recorded(git: Git) -> tuple[str, ...]:
    found = load_tick(state_dir(git) / TICK)
    assert found is not None
    return found.sandbox_grant


# S-087-22


def test_s087_22_a_trusted_users_label_opens_exactly_its_kind(checkout: Git, home: Path) -> None:
    reads = labelled(("sandbox:domains", AMY), amy="write")
    decision, settings = launch_tick(checkout, home, reads)
    network = settings["sandbox"]["network"]
    assert network["allowedDomains"][-2:] == ["registry.npmjs.org", GRANTED_DOMAIN]
    assert "allowLocalBinding" not in network  # declared, but not granted
    assert str(home / "data") not in settings["sandbox"]["filesystem"]["allowWrite"]
    expected = boxed(settings)
    expected["sandbox"]["network"]["allowedDomains"].remove(GRANTED_DOMAIN)
    assert expected == plain(checkout, home)  # nothing else differs
    assert first_line(decision).endswith("; sandbox grant #7: domains by @amy")
    assert recorded(checkout) == ("sandbox grant #7: domains by @amy",)
    assert reads.asked == ["labels #7", "events #7", "permission amy"]


def test_s087_22_each_granted_kind_opens_and_one_line_names_them_by_their_labeler(checkout: Git, home: Path) -> None:
    reads = labelled(
        ("sandbox:write", AMY), ("sandbox:local-ports", AMY), ("Sandbox:Domains", BOB), amy="admin", bob="maintain"
    )
    decision, settings = launch_tick(checkout, home, reads)
    assert str(home / "data") in settings["sandbox"]["filesystem"]["allowWrite"]
    # S-087-26: a granted local-ports opens only on a macOS gate; the launch reads the host's platform
    assert settings["sandbox"]["network"].get("allowLocalBinding") is (True if sys.platform == MACOS else None)
    assert GRANTED_DOMAIN in settings["sandbox"]["network"]["allowedDomains"]
    assert decision.sandbox_grant == (
        "sandbox grant #7: write, local-ports by @amy",
        "sandbox grant #7: domains by @bob",
    )
    assert reads.asked == ["labels #7", "events #7", "permission amy", "permission bob"]  # one access read per login


def test_s087_22_the_newest_labeled_event_decides() -> None:
    """Re-added by a trusted user after a bot added it: the newest event is the user's"""
    reads = labelled(("sandbox:domains", DEPENDABOT), ("sandbox:domains", AMY), amy="write")
    reads.labels[7] = ("sandbox:domains",)
    assert granted(7, DECLARED.grant, reads).kinds == (GrantKind.DOMAINS,)
    reads.events[7] = (("sandbox:domains", AMY, True), ("sandbox:domains", DEPENDABOT, True))
    assert granted(7, DECLARED.grant, reads).kinds == ()


# S-087-23


@pytest.mark.parametrize(
    ("reads", "actor"),
    [
        (labelled(("sandbox:domains", APP_BOT)), "@shipmill-demo[bot]"),
        (labelled(("sandbox:domains", DEPENDABOT)), "@dependabot[bot]"),
        (labelled(("sandbox:domains", BOB), bob="read"), "@bob"),
        (labelled(("sandbox:domains", BOB), bob="triage"), "@bob"),
        (labelled(("sandbox:domains", BOB)), "@bob"),  # an access read that fails is no access
        (labelled(("sandbox:domains", None)), "unknown"),  # a deleted account
        (
            FakeGrantReads(labels={7: ("sandbox:domains",)}, events={7: ReleaseError("gh api failed: HTTP 502")}),
            "unknown",
        ),
        (FakeGrantReads(labels={7: ("sandbox:domains",)}), "unknown"),  # no labeled event found
    ],
    ids=[
        "the gate's app",
        "another bot",
        "read access",
        "triage access",
        "unread access",
        "no actor",
        "unread events",
        "no event",
    ],
)
def test_s087_23_an_untrusted_or_unread_label_opens_nothing_and_the_session_starts(
    checkout: Git, home: Path, reads: FakeGrantReads, actor: str
) -> None:
    decision, settings = launch_tick(checkout, home, reads)
    assert boxed(settings) == plain(checkout, home)
    assert first_line(decision).endswith(f"; sandbox grant refused: sandbox:domains by {actor}")
    assert recorded(checkout) == (f"sandbox grant refused: sandbox:domains by {actor}",)


def test_s087_23_the_gates_own_app_is_refused_even_typed_as_a_user() -> None:
    reads = labelled(("sandbox:domains", Actor("shipmill-demo[bot]", False)))
    reads.permissions["shipmill-demo[bot]"] = "write"
    found = granted(7, DECLARED.grant, reads, app_login="shipmill-demo[bot]")
    assert found == Grant(7, (), ("sandbox grant refused: sandbox:domains by @shipmill-demo[bot]",))


def test_s087_23_a_launch_refuses_a_label_its_own_app_set_though_typed_as_a_user(
    checkout: Git, home: Path, tmp_path: Path
) -> None:
    """proves: S-173-23. The login the tick reads as reaches the grant"""
    spawned = Spawned()

    decision, launched, _, _ = gate(
        checkout,
        REPO,
        lambda: headless(APP_ID),
        ClaudeCli([], run=spawned.runner, spawn=spawned),
        Reads(rows=[ITEM]),
        NOW,
        Hold,
        NO_PRUNE,
        login=login,
        started=same(STARTED),
        new_session=lambda: SESSION,
        app=app_check_for(tmp_path),
        app_env=Prepared(checkout, gh_path(tmp_path)),
        sandbox=sandboxer(checkout, home, DECLARED),
        grants=FakeGrantReads(
            labels={7: ("sandbox:domains",)},
            events={7: (("sandbox:domains", Actor(BOT, False), True),)},
            permissions={BOT: "write"},
        ),
    )

    assert (decision.action, launched) == (Action.LAUNCH, str(SESSION))
    assert decision.sandbox_grant == (f"sandbox grant refused: sandbox:domains by @{BOT}",)
    [(cmd, _, _)] = spawned.commands
    assert GRANTED_DOMAIN not in cmd[cmd.index("--settings") + 1]


def test_s087_23_a_label_renamed_onto_the_item_after_a_trusted_removal_grants_nothing() -> None:
    """A trusted person added the label and took it off; a bot later renamed another label on the
    item to its name. The newest event of the name is the removal, so nothing opens"""
    reads = FakeGrantReads(
        labels={7: ("sandbox:domains",)},
        events={
            7: (
                ("sandbox:domains", AMY, True),
                ("sandbox:domains", AMY, False),
                ("bug", APP_BOT, True),
            )
        },
        permissions={"amy": "write"},
    )
    found = granted(7, DECLARED.grant, reads)
    assert found == Grant(7, (), ("sandbox grant refused: sandbox:domains by unknown",))


def test_s087_23_a_refused_label_beside_a_granted_one_takes_nothing_from_it(checkout: Git, home: Path) -> None:
    reads = labelled(("sandbox:domains", AMY), ("sandbox:write", DEPENDABOT), amy="write")
    decision, settings = launch_tick(checkout, home, reads)
    assert str(home / "data") not in settings["sandbox"]["filesystem"]["allowWrite"]
    assert decision.sandbox_grant == (
        "sandbox grant #7: domains by @amy",
        "sandbox grant refused: sandbox:write by @dependabot[bot]",
    )


# S-087-24


@pytest.mark.parametrize("label", ["sandbox:read", "sandbox:tunnels", "sandbox:docker"])
def test_s087_24_a_label_whose_kind_the_grant_doesnt_declare_opens_nothing(
    checkout: Git, home: Path, label: str
) -> None:
    reads = labelled((label, AMY), amy="admin")
    decision, settings = launch_tick(checkout, home, reads)
    assert boxed(settings) == plain(checkout, home)
    assert first_line(decision).endswith(f"; sandbox grant: {label} declares nothing")
    assert recorded(checkout) == (f"sandbox grant: {label} declares nothing",)
    assert reads.asked == ["labels #7"]  # no event read for a kind nothing declares


def test_s087_24_without_the_grant_table_every_label_declares_nothing() -> None:
    reads = labelled(("sandbox:domains", AMY), amy="admin")
    assert granted(7, None, reads) == Grant(7, (), ("sandbox grant: sandbox:domains declares nothing",))
    assert granted(7, SandboxConfig(), reads).kinds == ()


# S-087-25


def test_s087_25_a_grant_is_read_at_each_launch_and_kept_nowhere(checkout: Git, home: Path) -> None:
    reads = labelled(("sandbox:domains", AMY), amy="write")
    decision, settings = launch_tick(checkout, home, reads)
    assert decision.sandbox_grant and GRANTED_DOMAIN in settings["sandbox"]["network"]["allowedDomains"]
    state = state_dir(checkout)
    kept = [p for p in state.rglob("*") if p.is_file() and p.name != TICK and GRANTED_DOMAIN in p.read_text("utf-8")]
    assert kept == []
    assert not any("sandbox grant" in p.read_text("utf-8") for p in state.rglob("*.json") if p.name != TICK)
    sandbox = sandboxer(checkout, home, DECLARED)

    def next_launch(number: int) -> tuple[Grant | None, list[str]]:
        found: list[Grant] = []
        built = sandbox(None, item_granting((number,), reads, None, found))
        return (found[0] if found else None), boxed(built.settings)["sandbox"]["network"]["allowedDomains"]

    reads.labels[7] = ()  # the label was removed
    grant, domains = next_launch(7)
    assert grant == Grant(7) and GRANTED_DOMAIN not in domains
    reads.labels[7] = ("sandbox:domains",)
    grant, domains = next_launch(9)  # another item: its own labels, none
    assert grant == Grant(9) and GRANTED_DOMAIN not in domains
    grant, domains = next_launch(7)  # the label is back: read again
    assert grant is not None and grant.kinds == (GrantKind.DOMAINS,) and GRANTED_DOMAIN in domains


def test_s087_25_a_launch_handed_another_item_gets_no_grant(checkout: Git, home: Path) -> None:
    reads = labelled(("sandbox:domains", AMY), amy="write")
    decision, settings = launch_tick(checkout, home, reads, item=OTHER)
    assert boxed(settings) == plain(checkout, home) and decision.sandbox_grant == ()
    assert reads.asked == ["labels #9"]
    assert recorded(checkout) == ()
    assert "sandbox_grant" not in json.loads((state_dir(checkout) / TICK).read_text("utf-8"))


def test_an_item_of_several_subjects_reads_no_label_and_grants_nothing(checkout: Git, home: Path) -> None:
    reads = labelled(("sandbox:domains", AMY), amy="write")
    several = Finding("ISSUES", REPO, "NEW #7 #9", True, (), "triage")
    decision, settings = launch_tick(checkout, home, reads, item=several)
    assert boxed(settings) == plain(checkout, home) and decision.sandbox_grant == ()
    assert reads.asked == []


def test_an_interactive_launch_reads_no_label(checkout: Git, home: Path) -> None:
    reads = labelled(("sandbox:domains", AMY), amy="write")
    decision, _ = launch_tick(checkout, home, reads, agents=interactive())
    assert decision.sandbox_grant == () and reads.asked == []


def test_a_labels_read_that_fails_fails_the_tick(checkout: Git, home: Path) -> None:
    class Down(FakeGrantReads):
        def item_labels(self, number: int) -> tuple[str, ...]:
            raise ReleaseError("gh api repos/{owner}/{repo}/issues/7 failed: HTTP 502")

    with pytest.raises(ReleaseError, match="HTTP 502"):
        launch_tick(checkout, home, Down())
    found = load_tick(state_dir(checkout) / TICK)
    assert found is not None and found.action == "ERROR"


def test_deferred_makes_its_reads_at_the_first_read_only() -> None:
    made: list[FakeGrantReads] = []

    def make() -> FakeGrantReads:
        made.append(labelled(("sandbox:domains", AMY), amy="write"))
        return made[-1]

    reads = Deferred(make)
    assert made == []
    assert granted(7, DECLARED.grant, reads).kinds == (GrantKind.DOMAINS,)
    assert len(made) == 1


def test_tick_json_reads_back_its_grant_and_refuses_a_malformed_one(checkout: Git, home: Path) -> None:
    launch_tick(checkout, home, labelled(("sandbox:domains", AMY), amy="write"))
    path = state_dir(checkout) / TICK
    data = json.loads(path.read_text("utf-8"))
    assert data["sandbox_grant"] == ["sandbox grant #7: domains by @amy"]
    data["sandbox_grant"] = []
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ReleaseError, match="sandbox_grant must be a non-empty list"):
        load_tick(path)
