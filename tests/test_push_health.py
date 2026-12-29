"""#2410: Policy.push_health, the one place that says a push environment sets health, which
doctor's operate row and init --operate read for operate's contents: write (spec 125, D-9,
D-143)"""

from pathlib import Path

import pytest

from .conftest import POLICY
from .settings_files import settings_at

PUSH = """
[environments.production]
deploy = "push"
workflow = "deploy.yml"
health = "https://example.com/health"
"""


@pytest.mark.parametrize(
    ("environments", "expected"),
    [
        (PUSH, True),
        (PUSH.replace('health = "https://example.com/health"\n', ""), False),  # push without health
        (PUSH.replace('deploy = "push"', 'lane = "rc"'), False),  # a tag environment with health
        ("", False),  # no [environments]
    ],
)
def test_push_health_is_true_only_where_a_push_environment_sets_health(
    tmp_path: Path, environments: str, expected: bool
) -> None:
    config = tmp_path / "shipmill.toml"
    config.write_text(POLICY + environments, encoding="utf-8")
    assert settings_at(config).push_health is expected
