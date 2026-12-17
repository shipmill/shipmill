"""The wheel's build hook: bundles the files shipmill runs beside its package into the published
wheel only. An editable install reads them from the checkout instead (bundle.skills_dir,
land_job.packaged, the plugin version's read), and every worktree's `uv run` keeps its editable
build in the shared uv cache for good, so that build carries no copy of them (#3075)"""

from typing import Any

from hatchling.builders.hooks.plugin.interface import BuildHookInterface

BUNDLED = {
    "skills": "shipmill/skills",  # the gate runs the skills' state scripts
    ".claude-plugin/plugin.json": "shipmill/.claude-plugin/plugin.json",  # the scripts read its version (spec 031)
    ".github/workflows/land.yml": "shipmill/workflows/land.yml",  # init writes the local land job from it (spec 121)
}


class BundleHook(BuildHookInterface):
    def initialize(self, version: str, build_data: dict[str, Any]) -> None:
        if version == "standard":
            build_data["force_include"].update(BUNDLED)
