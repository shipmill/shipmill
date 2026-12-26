"""What `state setup` reads and writes on GitHub. Every read, and the repository's own setting, goes out as the
person who runs it; a label is created through `Writer`, as the identity the repository's config names"""

import json
from collections.abc import Sequence

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.label import Labels
from shipmill.forge.repo_gh import RepoGh
from shipmill.forge.writer import Writer
from shipmill.policy.table import CONFIG_PATH
from shipmill.policy.wanted_labels import WantedLabel

LISTED = ".[] | [.archived, .full_name] | @json"
SETTING = "delete_branch_on_merge"
RAW = "Accept: application/vnd.github.raw"


class PersonGh:
    """The calls the person's own gh makes"""

    def __init__(self, repo: str, gh: RepoGh) -> None:
        self.repo = repo
        self._gh = gh

    def login(self) -> str:
        return self._gh.login()

    def labels(self) -> Labels:
        """The repository's labels as GitHub spells them, which compares them without regard to case"""
        read = self._gh.read("api", "--paginate", f"repos/{self.repo}/labels?per_page=100", "--jq", ".[].name")
        return Labels.of(line for line in read.splitlines() if line)

    def deletes_branches(self) -> bool:
        """Whether GitHub deletes a pull request's branch when it merges"""
        return self._flag(self._gh.read("api", f"repos/{self.repo}", "--jq", f".{SETTING}"))

    def delete_branches(self) -> None:
        """Turn the setting on, and check that GitHub took it"""
        patch = ("api", "-X", "PATCH", f"repos/{self.repo}", "-F", f"{SETTING}=true", "--jq", f".{SETTING}")
        if not self._flag(self._gh.read(*patch)):
            raise ShipmillError(f"{self.repo}: GitHub didn't turn {SETTING} on")

    def _flag(self, read: str) -> bool:
        """The setting's value; an answer without it, as a login that can't see it gets, is never off"""
        said = read.strip()
        if said not in ("true", "false"):
            raise ShipmillError(f"{self.repo}'s {SETTING}: expected true or false, got {said!r}")
        return said == "true"

    def owned(self) -> tuple[str, ...]:
        """The owner's other repositories, sorted, but the archived ones. The login's own account lists its
        private ones too; the login is read for a person's account alone, since `gh api user` refuses an
        App's token"""
        owner = self.repo.partition("/")[0]
        kind = self._gh.read("api", f"users/{owner}", "--jq", ".type").strip()
        if kind not in ("Organization", "User"):
            raise ShipmillError(f"users/{owner}: expected the type Organization or User, got {kind!r}")
        if kind == "Organization":
            route = f"orgs/{owner}/repos?per_page=100"
        elif self.login().lower() == owner.lower():
            route = "user/repos?affiliation=owner&per_page=100"
        else:
            route = f"users/{owner}/repos?per_page=100"
        found = {}
        for line in self._gh.read("api", "--paginate", route, "--jq", LISTED).splitlines():
            archived, name = json.loads(line)
            if not archived and name.lower() != self.repo.lower() and name.lower().startswith(f"{owner.lower()}/"):
                found[name.lower()] = name
        return tuple(found[key] for key in sorted(found))

    def config_of(self, repo: str) -> str | None:
        """The text of another repository's config on its default branch, None without one"""
        try:
            return self._gh.read("api", "-H", RAW, f"repos/{repo}/contents/{CONFIG_PATH.as_posix()}")
        except ShipmillError as exc:
            if "(HTTP 404)" in str(exc):
                return None
            raise


class SetupHub:
    """`ops.setup.Hub`: the labels through writer, the setting as the person"""

    def __init__(self, person: PersonGh, writer: Writer) -> None:
        self._person = person
        self._writer = writer

    def ready(self, labels: Sequence[WantedLabel]) -> None:
        self._writer.ready()
        for label in labels:
            self._writer.vetted("the label", f"{label.name}: {label.description}")

    def create_label(self, label: WantedLabel) -> None:
        look = ("--color", label.color, "--description", label.description)
        try:
            self._writer.write(None, ["label", "create", str(label.name), "-R", self._person.repo, *look])
        except ShipmillError:
            if label.name not in self._person.labels():  # else a concurrent run made it, or this one did
                raise

    def delete_merged_branches(self) -> None:
        self._person.delete_branches()
