"""Spec 087, Per item (#1650): a sandboxed launch reads its item's `sandbox:<kind>` labels and
the newest `labeled` or `unlabeled` event of each, and opens a kind [agents.sandbox.grant] declares only for a
label a user with write access or above added (S-087-22); a bot's, an untrusted user's, or an
unread event's label opens nothing (S-087-23), nor does an undeclared kind's (S-087-24); the
grant is read anew at each launch and kept nowhere (S-087-25)"""

from dataclasses import dataclass, field

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.credit import Actor
from shipmill.host.sandbox_grant import Deferred, Grant, LabelEvent, granted
from shipmill.policy.sandbox import Domain, GrantKind, SandboxConfig, SandboxPath

GRANTED_DOMAIN = "api.staging.example.com"
DECLARED = SandboxConfig(
    domains=(Domain("registry.npmjs.org"),),
    grant=SandboxConfig(
        domains=(Domain(GRANTED_DOMAIN),),
        write=(SandboxPath("~/data"),),
        local_ports=True,
    ),
)
AMY = Actor("amy", False)
APP_BOT = Actor("shipmill-demo[bot]", True)
DEPENDABOT = Actor("dependabot[bot]", True)


@dataclass
class FakeGrantReads:
    """GitHub as the grant reads it: each item's labels and labeled events, each login's
    permission; a missing entry, or one set to an error, fails as gh does"""

    labels: dict[int, tuple[str, ...]] = field(default_factory=dict)
    events: dict[int, tuple[LabelEvent, ...] | ShipmillError] = field(default_factory=dict)
    permissions: dict[str, str | ShipmillError] = field(default_factory=dict)
    asked: list[str] = field(default_factory=list)

    def item_labels(self, number: int) -> tuple[str, ...]:
        self.asked.append(f"labels #{number}")
        return self.labels.get(number, ())

    def label_events(self, number: int) -> tuple[LabelEvent, ...]:
        self.asked.append(f"events #{number}")
        found = self.events.get(number, ())
        if isinstance(found, ShipmillError):
            raise found
        return found

    def credit_permission(self, login: str) -> str:
        self.asked.append(f"permission {login}")
        found = self.permissions.get(login, ShipmillError(f"gh api collaborators/{login}/permission failed: HTTP 404"))
        if isinstance(found, ShipmillError):
            raise found
        return found


def labelled(*pairs: tuple[str, Actor | None], number: int = 7, **permissions: str) -> FakeGrantReads:
    """Item number carrying each label, added by its actor; each login's permission"""
    return FakeGrantReads(
        labels={number: tuple(label for label, _ in pairs)},
        events={number: tuple((label, actor, True) for label, actor in pairs)},
        permissions=dict(permissions),
    )


# S-087-22


def test_s087_22_the_newest_labeled_event_decides() -> None:
    """Re-added by a trusted user after a bot added it: the newest event is the user's"""
    reads = labelled(("sandbox:domains", DEPENDABOT), ("sandbox:domains", AMY), amy="write")
    reads.labels[7] = ("sandbox:domains",)
    assert granted(7, DECLARED.grant, reads).kinds == (GrantKind.DOMAINS,)
    reads.events[7] = (("sandbox:domains", AMY, True), ("sandbox:domains", DEPENDABOT, True))
    assert granted(7, DECLARED.grant, reads).kinds == ()


def test_s087_22_a_labels_read_that_fails_fails_the_tick() -> None:
    class Failing(FakeGrantReads):
        def item_labels(self, number: int) -> tuple[str, ...]:
            raise ShipmillError("gh api failed: HTTP 502")

    with pytest.raises(ShipmillError, match="HTTP 502"):
        granted(7, DECLARED.grant, Failing())


# S-087-23


def test_s087_23_the_gates_own_app_is_refused_even_typed_as_a_user() -> None:
    reads = labelled(("sandbox:domains", Actor("shipmill-demo[bot]", False)))
    reads.permissions["shipmill-demo[bot]"] = "write"
    found = granted(7, DECLARED.grant, reads, app_login="shipmill-demo[bot]")
    assert found == Grant(7, (), ("sandbox grant refused: sandbox:domains by @shipmill-demo[bot]",))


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


# S-087-24


def test_s087_24_without_the_grant_table_every_label_declares_nothing() -> None:
    reads = labelled(("sandbox:domains", AMY), amy="admin")
    assert granted(7, None, reads) == Grant(7, (), ("sandbox grant: sandbox:domains declares nothing",))
    assert granted(7, SandboxConfig(), reads).kinds == ()


# S-087-25


def test_deferred_makes_its_reads_at_the_first_read_only() -> None:
    made: list[FakeGrantReads] = []

    def make() -> FakeGrantReads:
        made.append(labelled(("sandbox:domains", AMY), amy="write"))
        return made[-1]

    reads = Deferred(make)
    assert made == []
    assert granted(7, DECLARED.grant, reads).kinds == (GrantKind.DOMAINS,)
    assert len(made) == 1
