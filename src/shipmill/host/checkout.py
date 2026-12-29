"""What a read takes from a checkout: its settings, from the working tree or at a ref, its GitHub
repo, and the direction's files in the working tree. It runs git and reads files, never GitHub"""

import subprocess
from collections.abc import Callable
from pathlib import Path

from shipmill import cli_command, policy
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import GITHUB_ORIGIN
from shipmill.host.origin_head import OriginHead, fetched_head
from shipmill.policy import direction
from shipmill.policy.agents import AgentsConfig, ProductConfig
from shipmill.policy.direction import DIRECTION, Direction, OutsideRepo, Text
from shipmill.policy.gh_identity import GhIdentity
from shipmill.policy.table import CONFIG_PATH


def git(root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    """git run on the checkout at root"""
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False)


def _utf8(data: bytes, where: str) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ShipmillError(f"{where} is not UTF-8 text: {exc}") from None


def top(root: Path) -> Path:
    """The top folder of the checkout root is in, which a command finds before it reads anything of it
    (#3489): a subfolder has no settings of its own, and one read there says nothing is configured. A
    folder that doesn't exist, or that is in no checkout, is refused"""
    if not root.is_dir():
        raise ShipmillError(f"--repo {root} is not a folder", "pass --repo PATH, the repo's checkout")
    asked = git(root, "rev-parse", "--show-toplevel")
    if asked.returncode != 0:
        why = asked.stderr.decode(errors="replace").strip()
        raise ShipmillError(
            f"{root} is not a git checkout: {why}", "run it in the repo's checkout, or pass --repo PATH"
        )
    return Path(asked.stdout.decode().rstrip("\n"))


def settings(root: Path) -> policy.Settings | None:
    """The working tree's settings; None when it has no config file"""
    path = root / CONFIG_PATH
    return policy.load(_utf8(path.read_bytes(), str(path))) if path.is_file() else None


def gh_identity(root: Path) -> GhIdentity:
    """Whom the working tree's config lets agents write as"""
    return GhIdentity.of(config_text(root), CONFIG_PATH.name)


def gate_agents(root: Path, repo: str) -> AgentsConfig:
    """The [agents] section as the gate of repo reads it: refused without one, and where [product] names repo
    itself (S-038-3)"""
    found = settings(root)
    if found is None:
        raise ShipmillError(f"no {CONFIG_PATH} in {root}; add an [agents] section with a prompt to use the gate")
    if found.agents is None:
        raise ShipmillError(f"{root / CONFIG_PATH} has no [agents] section; add one with a prompt to use the gate")
    if found.product is not None:
        found.product.refuse_self(repo)
    return found.agents


def product(root: Path) -> ProductConfig | None:
    """The working tree's [product] section; None without one"""
    found = settings(root)
    return None if found is None else found.product


def config_text(root: Path) -> str | None:
    """The working tree's config as its file writes it, for a reader of its raw tables; None without one"""
    path = root / CONFIG_PATH
    return _utf8(path.read_bytes(), str(path)) if path.is_file() else None


def required(root: Path) -> policy.Settings:
    """The working tree's settings; refused when it has no config file"""
    found = settings(root)
    if found is None:
        raise ShipmillError(
            f"no settings at {root / CONFIG_PATH}", "run it in the repo's checkout, or pass --repo PATH"
        )
    return found


type Read = Callable[[str, str], policy.Settings]
"""How a config's text is read, the second argument saying where it is from: `policy.load` or `policy.judged`"""


def settings_at(root: Path, ref: str, read: Read = policy.load) -> policy.Settings:
    """The settings committed at ref, never the working tree's, so a change to a level is read by
    the level it would replace. A ref the checkout lacks, or one with no config, is refused. read is
    how the text is read, strictly unless given"""
    if git(root, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}").returncode != 0:
        raise ShipmillError(f"{ref} is not in {root}", f"run `git -C {root} fetch origin`, or pass --ref")
    shown = git(root, "show", "--end-of-options", f"{ref}:{CONFIG_PATH.as_posix()}")
    if shown.returncode != 0:
        raise ShipmillError(f"no {CONFIG_PATH} at {ref}, so no settings to read")
    return read(_utf8(shown.stdout, f"{CONFIG_PATH} at {ref}"), f"{CONFIG_PATH} at {ref}")


ORIGIN_HEAD = "origin/HEAD"


def text_at(root: Path, ref: str = ORIGIN_HEAD) -> str | None:
    """The config's text as committed at ref; None when ref has no config. A ref that names no commit is
    refused with the commands that set origin/HEAD, never read as a repo without a config"""
    found = git(root, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}")
    if found.returncode != 0:
        fix = f"run `git -C {root} fetch origin` and `git -C {root} remote set-head origin --auto`"
        raise ShipmillError(f"{ref} names no commit in {root}, so no settings to read", fix)
    path = CONFIG_PATH.as_posix()
    listed = git(root, "ls-tree", "--name-only", "--end-of-options", ref, "--", path)
    if listed.returncode != 0:
        raise ShipmillError(f"git ls-tree {ref} in {root}: {listed.stderr.decode(errors='replace').strip()}")
    if not listed.stdout.strip():
        return None
    shown = git(root, "show", "--end-of-options", f"{ref}:{path}")
    if shown.returncode != 0:
        raise ShipmillError(f"git show {ref}:{path} in {root}: {shown.stderr.decode(errors='replace').strip()}")
    return _utf8(shown.stdout, f"{path} at {ref}")


def has_folder(root: Path, path: str) -> bool:
    """Whether the default branch, at origin/HEAD, has a folder at the path"""
    asked = git(root, "cat-file", "-t", f"{ORIGIN_HEAD}:{path}")
    return asked.returncode == 0 and asked.stdout.strip() == b"tree"


def landed_settings(root: Path, given: Path | None = None, read: Read = policy.load) -> policy.Settings | None:
    """The settings a read or an operation goes by: those the default branch has, at origin/HEAD, whatever
    the working tree says, so a branch can't set the rules it is read by (#3536); given, --config's file, in
    their place. None when origin/HEAD has no config. read is how the committed text is read, strictly unless
    given; --config's file is always read strictly"""
    if given is not None:
        return given_settings(given)
    text = text_at(root)
    return None if text is None else read(text, f"{CONFIG_PATH} at {ORIGIN_HEAD}")


def origin(root: Path) -> str | None:
    """The checkout's GitHub origin as owner/name; None without an origin, or with one elsewhere"""
    asked = git(root, "remote", "get-url", "origin")
    found = GITHUB_ORIGIN.search(asked.stdout.decode().strip()) if asked.returncode == 0 else None
    return None if found is None else found[1]


class TagDiffs:
    """#3167: the files changed between two tags as the checkout at root has them, every one of them, where
    GitHub's compare lists at most 300; a renamed file under both names. None when the checkout can't say:
    its origin isn't the repo asked for, or it lacks one of the tags or their files. A tag is the one the
    last fetch brought: one moved on GitHub since reads as it was. Each pair of tags is read once"""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._found: dict[tuple[str, str, str], tuple[str, ...] | None] = {}

    def __call__(self, repo: str, base: str, head: str) -> tuple[str, ...] | None:
        key = (repo.casefold(), base, head)
        if key not in self._found:
            self._found[key] = self._read(*key)
        return self._found[key]

    def _read(self, repo: str, base: str, head: str) -> tuple[str, ...] | None:
        own = origin(self._root)
        if own is None or own.casefold() != repo:
            return None
        tags = [f"refs/tags/{name}" for name in (base, head)]
        if any(git(self._root, "rev-parse", "--verify", "--quiet", f"{t}^{{commit}}").returncode for t in tags):
            return None
        # diff-tree, not diff: a user's diff.* settings (relative, renames) change nothing it lists
        listing = ("diff-tree", "-r", "-z", "--name-only", "--no-renames", "--ignore-submodules=none")
        listed = git(self._root, *listing, *tags, "--")
        if listed.returncode != 0:  # a partial clone may hold a tag and not its files, and origin be out of reach
            return None
        return tuple(name.decode(errors="replace") for name in listed.stdout.split(b"\0") if name)


def given_settings(path: Path) -> policy.Settings:
    """The settings of the config file a caller read in the checkout's place, such as the copy a gate's
    tick read at its landing branch (#2502); refused when there is no such file"""
    if not path.is_file():
        raise ShipmillError(f"--config {path}: no such file")
    return policy.load(_utf8(path.read_bytes(), str(path)), str(path))


def working_tree(root: Path) -> Text:
    """The direction's files as the working tree has them. A file whose links lead out of its
    folder, or a folder out of the repo, is `OutsideRepo` and is never read"""

    def text(relative: str) -> str | None:
        path = root / relative
        if not path.is_file():
            return None
        folder = path.parent.resolve()
        if not path.resolve().is_relative_to(folder) or not folder.is_relative_to(root.resolve()):
            raise OutsideRepo(f"{relative} is a link out of its folder")
        return _utf8(path.read_bytes(), str(path))

    return text


def own_direction(root: Path, product: Callable[[], ProductConfig | None], head: OriginHead | None = None) -> Direction:
    """The working tree's direction, or head's, moved sections followed; refused with every rule it
    breaks when it isn't well formed. product, the config's [product] section, is read only when a goal
    carries a serves line"""
    text, at = (working_tree(root), None) if head is None else (head.text, "origin/HEAD")
    reading = direction.read_own(text, product, at)
    if reading.direction is None:
        listed = "\n".join(f"  {problem}" for problem in reading.problems)
        where = "" if head is None else " at origin/HEAD"
        raise ShipmillError(
            f"{DIRECTION}{where} is not well formed:\n{listed}", f"fix it, then run `{cli_command()} product check`"
        )
    return reading.direction


def newest_direction(root: Path, product: Callable[[], ProductConfig | None]) -> Direction:
    """The direction as the default branch has it (#2270), so a checkout whose working tree lags a fetch
    never reads an older one; the working tree's where origin/HEAD names no commit or has no direction"""
    head = fetched_head(root, (DIRECTION.as_posix(), DIRECTION.with_suffix("").as_posix()))
    return own_direction(root, product, head if head is not None and DIRECTION.as_posix() in head.files else None)
