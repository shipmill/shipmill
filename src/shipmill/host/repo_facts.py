"""What `init` writes a starting config from: the repository's name, its CHANGELOG style, its version file
and its default branch"""

from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.host.git import Git
from shipmill.policy.callers import Detected
from shipmill.policy.release import Style, VersionFiles
from shipmill.policy.table import raw


def detect(root: Path) -> Detected:
    name = root.resolve().name
    version_files = VersionFiles.NONE
    pyproject = root / "pyproject.toml"
    git = Git(root)
    if pyproject.is_file():
        project = raw(pyproject.read_text(encoding="utf-8"), pyproject.name).get("project", {})
        name = str(project.get("name", name))
        # a version the tags never carried (a 0.0.0 placeholder) is not where releases live
        tagged = {str(t.version) for t in git.tags()}
        if "version" in project and (not tagged or str(project["version"]) in tagged):
            version_files = VersionFiles.PYPROJECT
    changelog = root / "CHANGELOG.md"
    if not changelog.is_file():
        raise ShipmillError("no CHANGELOG.md, whose Unreleased section shipmill releases; add one first")
    text = changelog.read_text(encoding="utf-8")
    if "## [Unreleased]" in text:
        style = Style.KEEP_A_CHANGELOG
    elif "## Unreleased" in text:
        style = Style.DASH
    else:
        raise ShipmillError("CHANGELOG.md has no '## [Unreleased]' or '## Unreleased' heading")
    if git.ok("symbolic-ref", "--quiet", "refs/remotes/origin/HEAD"):
        branch = git.run("symbolic-ref", "--short", "refs/remotes/origin/HEAD").strip().removeprefix("origin/")
    elif git.ok("symbolic-ref", "--quiet", "HEAD"):
        branch = git.run("symbolic-ref", "--short", "HEAD").strip()
    else:
        branch = "main"
    return Detected(name, branch, style, version_files)
