"""Config and setup issues as shipmill writes them, for tests (spec 160 part 3d): a config
upgrade's issue opening with its `upgrade` pair, the direction question with its `direction`
pair, and the permission notice's item with its `permission` pair, each the pair `config_marks`
renders, and each text marked as shipmill posts it, so a reader counts it (D-62). The legacy
texts are the spellings shipmill wrote before spec 160, which no reader reads (D-199)"""

from shipmill.domain.marks import config_marks
from shipmill.domain.marks.agent_marker import marked

from . import pairs

__all__ = ["marked"]  # a test marks a text of its own as shipmill posts it


def _text(pair: str, text: str) -> str:
    return marked(f"{pair}\n{text}" if text else pair)


def upgrade_pair(upgrade_id: str, version: str) -> str:
    return config_marks.upgrade_pair(config_marks.UpgradeMark(upgrade_id, version))


def upgrade(upgrade_id: str, version: str, text: str = "") -> str:
    """An upgrade issue's body opening with its pair"""
    return _text(upgrade_pair(upgrade_id, version), text)


def legacy_upgrade(upgrade_id: str, version: str, text: str = "") -> str:
    """An upgrade issue's body in the legacy spelling, as shipmill 0.336.0 wrote it"""
    return _text(f"<!-- shipmill-upgrade: {upgrade_id} {version} -->", text)


def asked_again(body: str, upgrade_id: str, was: str, now: str) -> str:
    """body with its upgrade pair recording the version now in place of was"""
    old, new = upgrade_pair(upgrade_id, was), upgrade_pair(upgrade_id, now)
    if body.count(old) != 1:
        raise AssertionError(f"the body holds no one {upgrade_id} {was} pair")
    return body.replace(old, new)


def direction(text: str = "") -> str:
    """The direction issue's body opening with its pair"""
    return _text(pairs.direction_pair(), text)


def legacy_direction(text: str = "") -> str:
    """The direction issue's body in the legacy spelling"""
    return _text("<!-- shipmill-direction -->", text)


def permission_pair(key: str, access: str) -> str:
    return config_marks.permission_pair(config_marks.PermissionMark(key, access))
