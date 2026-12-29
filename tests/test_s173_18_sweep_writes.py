"""S-173-18: the upgrade issue and the permission issue, written, updated and closed by their operations as
release 0.415.1 wrote them, call for call"""

import json
from pathlib import Path

import pytest

from shipmill import UVX
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import AppRecord, Installation
from shipmill.domain.gate.app_permissions import Access
from shipmill.domain.items.label import Labels
from shipmill.domain.items.labelled_issue import LabelledIssue
from shipmill.domain.items.permission_item import InstalledRepo, PermissionItem
from shipmill.domain.marks.config_marks import PermissionMark
from shipmill.ops.permission_issue import notice
from shipmill.ops.upgrade_issue import propose
from shipmill.policy.autonomy import Autonomy

from .sweep_write_cases import Parts, record

RECORDED = (Path(__file__).parent / "fixtures/sweep_writes/release.json").read_text(encoding="utf-8")
# An issue's commands pin the version that wrote it, so the release's pin reads as the running one's
RELEASE = json.loads(RECORDED.replace("uvx shipmill==0.415.1", UVX))
NOW = record(
    Parts(
        propose,
        notice,
        LabelledIssue,
        Labels.of,
        PermissionItem,
        InstalledRepo,
        AppRecord,
        Installation,
        Autonomy,
        Access,
        PermissionMark,
        ShipmillError,
    )
)


def test_s173_18_the_cases_are_the_releases() -> None:
    assert {kind: set(cases) for kind, cases in NOW.items()} == {kind: set(cases) for kind, cases in RELEASE.items()}


def test_s173_18_the_record_holds_each_kind_of_write() -> None:
    """A case whose config doesn't parse would write nothing in both, and prove nothing"""
    made = {kind: {call[0] for case in cases.values() for call in case["calls"]} for kind, cases in RELEASE.items()}
    assert made == {"upgrades": {"read", "create", "update", "unlabel", "close"}, "permissions": {"create", "close"}}
    filing = [name for name, case in RELEASE["permissions"].items() if name.startswith("files one") and case["calls"]]
    assert len(filing) == 3 and "error" in RELEASE["permissions"]["gives up on a refused write"]


@pytest.mark.parametrize(("kind", "case"), [(kind, case) for kind, cases in RELEASE.items() for case in cases])
def test_s173_18_an_operation_makes_the_releases_calls(kind: str, case: str) -> None:
    assert NOW[kind][case] == RELEASE[kind][case]
