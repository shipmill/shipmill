"""`state setup`'s rows of the repository's config: its releases, its [agents] section, whom agents write as,
the product it may belong to, and what in the checkout doesn't fit the config"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from shipmill import policy
from shipmill.commands._state_setup.row import Row, State
from shipmill.commands._state_setup.texts import bare_calls, job_runner, jobs, release_runners, unreleased_lines
from shipmill.domain.errors import ShipmillError
from shipmill.policy.agents import WriteAs
from shipmill.policy.release import Mode
from shipmill.policy.settings import Settings
from shipmill.policy.table import CONFIG_PATH

CALLER = "release.yml"
SHIPMILL_REPOS = ("shipmill/shipmill/", "romamo/shipmill/")  # the second: its path before it moved to the org
LOCAL_COPY = "./.github/workflows/prepare.yml"  # what shipmill itself and its forks call
UNCHOSEN = (
    'the App (app_id = <id>, from `shipmill app-create`), your own login (identity = "host"),'
    ' or nobody (identity = "none")'
)
NO_APP = (
    "no app connected: sessions write as the host's gh login, so you can't approve their PRs"
    " and GitHub won't notify you of their mentions; run shipmill-setup's step 3 (app-create)"
)
NO_WRITE = (
    "identity = \"none\": the gate's sessions stop at their first write, since agents don't write to GitHub"
    ' here; remove the [agents] prompt, or choose an App (shipmill-setup\'s step 3, app-create) or identity = "host"'
)
NO_MODE = (
    'no mode in [agents]: the gate runs interactive by default, which nobody chose; set mode = "interactive"'
    ' or mode = "headless" (shipmill-setup\'s step 4)'
)
IMPLICIT = (
    "[autonomy] sets none of triage, fix, and land: how far a gate session goes was never chosen, so it"
    " comes from the defaults; run shipmill-setup's Autonomy step, which writes all three"
)
STEP = "shipmill-setup's Product step"

type Workflow = Callable[[str], str | None]
"""A workflow file's text by its name, None without the file"""


@dataclass(frozen=True, slots=True)
class Config:
    """The checkout's config: its settings, and what they don't say, whether the file sets the release keys,
    [agents] mode and [product]"""

    settings: Settings
    releases: bool
    agents_mode: bool
    product: bool

    @classmethod
    def of(cls, text: str, repo: str) -> Config:
        """The config read strictly. One with no `mode` has no release keys yet, as a repository that runs
        agents alone, and reads as one whose releases are off"""
        found = policy.raw(text)
        releases = "mode" in found
        if not releases:
            name = "" if "name" in found else f"name = '{repo.partition('/')[2]}'\n"
            text = f"mode = 'off'\n{name}{text}"
        settings = policy.load(text)
        agents = found.get("agents", {})
        return cls(settings, releases, "mode" in agents, "product" in found)


# -- releases --------------------------------------------------------------------------------------


def calls_shipmill(workflow: Workflow) -> bool:
    """Whether the release workflow calls shipmill's, from its repo or from a local copy"""
    text = workflow(CALLER) or ""
    copied = LOCAL_COPY in text and (workflow("prepare.yml") or "").startswith("name: shipmill prepare")
    return copied or any(path in text for path in SHIPMILL_REPOS)


def release_row(config: Config | None, workflow: Workflow) -> Row:
    if config is None or not config.releases:
        return Row(State.RELEASE_MISSING, f"no release keys in {CONFIG_PATH}: shipmill-setup steps 1 to 5")
    if not calls_shipmill(workflow):
        return Row(State.RELEASE_FOREIGN, f".github/workflows/{CALLER} doesn't call shipmill's workflows")
    match config.settings.mode:
        case Mode.RELEASE:
            return Row(State.RELEASE_READY, "mode = release")
        case Mode.DRY_RUN:
            return Row(State.RELEASE_DRY_RUN, "run the Release workflow by hand, then set mode = release")
        case Mode.OFF:
            return Row(State.RELEASE_OFF, "mode = off: shipmill never releases")


# -- agents ----------------------------------------------------------------------------------------


def agents_rows(config: Config | None, skills: Sequence[str], login: Callable[[], str]) -> list[Row]:
    """The [agents] section's row, the first that applies, then what its prompt and [autonomy] leave open.
    login, the person's, is read only where sessions write as them"""
    agents = None if config is None else config.settings.agents
    if config is None or agents is None:
        missing = f"no [agents] prompt in {CONFIG_PATH}: needed only for `shipmill gate`"
        return [Row(State.AGENTS_MISSING, missing)]
    if agents.identity is WriteAs.NONE:
        rows = [Row(State.AGENTS_NO_WRITE, NO_WRITE)]
    elif agents.identity is not WriteAs.HOST and agents.app_id is None:
        rows = [Row(State.AGENTS_NO_APP, NO_APP)]
    elif not config.agents_mode:
        rows = [Row(State.AGENTS_NO_MODE, NO_MODE)]
    elif agents.identity is WriteAs.HOST:
        said = f'[agents] has a prompt and mode, and identity = "host": sessions write as {login()}'
        rows = [Row(State.AGENTS_OK, said)]
    else:
        rows = [Row(State.AGENTS_OK, "[agents] has a prompt, app_id, and mode")]
    if bare := bare_calls(agents.prompt, skills):
        calls = ", ".join(f"/{name}" for name in bare)
        fixed = ", ".join(f"/shipmill:{name}" for name in bare)
        said = (
            f"[agents] prompt calls {calls}: a skill of that name in ~/.claude/skills or ~/.agents/skills"
            f" runs in place of the plugin's; write {fixed}"
        )
        rows.append(Row(State.AGENTS_UNPREFIXED, said))
    if not config.settings.autonomy.sets_agent_stage():
        rows.append(Row(State.AUTONOMY_IMPLICIT, IMPLICIT))
    return rows


# -- the owner's other repositories ----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Sibling:
    """Another repository of the owner's: the App its config names and the product's repos it lists.
    `unread` is why GitHub didn't give its config, `broken` why that can't be read"""

    name: str
    app_id: int | None = None
    lists: tuple[str, ...] = ()
    unread: str | None = None
    broken: str | None = None

    @classmethod
    def of(cls, name: str, text: str | None) -> Sibling:
        """The sibling by its config's text, None without one. Only the two keys are read, since the rest
        may be written for another shipmill"""
        if text is None:
            return cls(name)
        where = f"{name}:{CONFIG_PATH}"
        try:
            found = policy.raw(text, where)
        except policy.Unparsed as exc:
            return cls(name, broken=str(exc))
        app_id = _table(found, "agents").get("app_id")
        lists = _table(found, "product").get("repos", [])
        if app_id is not None and (type(app_id) is not int or app_id < 1):
            return cls(name, broken=f"{where}: [agents] app_id must be a positive integer, got {app_id!r}")
        if not isinstance(lists, list) or not all(isinstance(repo, str) for repo in lists):
            return cls(name, broken=f"{where}: [product] repos must be a list of owner/name, got {lists!r}")
        return cls(name, app_id, tuple(lists))


def _table(found: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    table = found.get(key)
    return table if isinstance(table, dict) else {}


type Siblings = Callable[[], Sequence[Sibling]]
"""Reads the owner's other repositories, sorted by name"""


# -- whom agents write as --------------------------------------------------------------------------


def identity_row(config: Config | None, keys: Mapping[int, str], siblings: Siblings) -> Row:
    """Whom agents write to GitHub as (spec 082). Where nobody chose, the row names the Apps the person has:
    by a key on this host, keys mapping each to its file, and by a sibling's config"""
    agents = None if config is None else config.settings.agents
    if agents is not None and agents.app_id is not None:
        return Row(State.IDENTITY_APP, f"agents write to GitHub as the App {agents.app_id} ([agents] app_id)")
    if agents is not None and agents.identity is WriteAs.HOST:
        said = '[agents] identity = "host": agents write to GitHub as the host\'s gh login'
        return Row(State.IDENTITY_HOST, said)
    if agents is not None and agents.identity is WriteAs.NONE:
        said = '[agents] identity = "none": agents don\'t write to GitHub here; a person posts'
        return Row(State.IDENTITY_NONE, said)
    apps = {app_id: [f"key at {path}"] for app_id, path in keys.items()}
    unread = []
    for sibling in siblings():
        if sibling.unread is not None:
            unread.append(f"{sibling.name} (unread: {sibling.unread})")
        elif sibling.app_id is not None:
            apps.setdefault(sibling.app_id, []).append(sibling.name)
    named = ", ".join(f"{app_id} ({', '.join(where)})" for app_id, where in sorted(apps.items()))
    known = f"; the host's Apps: {named}" if apps else "; the host has no App yet"
    missed = f"; a sibling's app_id may be missing: {', '.join(unread)}" if unread else ""
    said = (
        f"whom agents write to GitHub as isn't chosen in [agents] of {CONFIG_PATH}: {UNCHOSEN};"
        f" shipmill-setup asks once and records it{known}{missed}"
    )
    return Row(State.IDENTITY_UNCHOSEN, said, warning=agents is None)


# -- the product -----------------------------------------------------------------------------------


def product_row(repo: str, config: Config | None, siblings: Siblings) -> Row:
    """Whether the repository is one of several that make up a product (spec 043). The siblings, the owner's
    repositories with the same App, are read only where the config leaves it open; one GitHub doesn't give
    is refused, since the row would say there is none"""
    agents = None if config is None else config.settings.agents
    if config is None or agents is None or agents.app_id is None:
        said = "no [agents] app_id: a product's repos meet through the App, siblings not read"
        return Row(State.PRODUCT_OK, said)
    if config.product:
        return Row(State.PRODUCT_OK, f"{CONFIG_PATH} sets [product]")
    found = siblings()
    for sibling in found:
        if sibling.unread is not None:
            raise ShipmillError(f"{sibling.name}'s {CONFIG_PATH} can't be read: {sibling.unread}")
    skipped = "".join(f"; skipped, its config can't be read: {one.broken}" for one in found if one.broken)
    same = [one for one in found if one.app_id == agents.app_id]
    homes = [one.name for one in same if repo.lower() in {listed.lower() for listed in one.lists}]
    names = ", ".join(one.name for one in same)
    if homes:
        lines = " or ".join(f'home = "{name}"' for name in homes)
        verb, pick = ("lists", "") if len(homes) == 1 else ("list", "; the maintainer picks one")
        said = f"{', '.join(homes)} {verb} {repo} in [product] repos: write [product] {lines} in {CONFIG_PATH}{pick}"
        return Row(State.PRODUCT_LISTED, f"{said} ({STEP}){skipped}")
    if same:
        said = (
            f"{names} {'sets' if len(same) == 1 else 'set'} app_id {agents.app_id} too and {CONFIG_PATH} has no"
            f" [product]: {STEP} asks whether they make up one product, and writes home, repos, or standalone = true"
        )
        return Row(State.PRODUCT_SIBLINGS, f"{said}{skipped}")
    owner = repo.partition("/")[0]
    return Row(State.PRODUCT_OK, f"no other repo of {owner} sets app_id {agents.app_id}{skipped}")


# -- the checkout against the config ---------------------------------------------------------------


def runner_rows(config: Config | None, workflow: Workflow) -> list[Row]:
    """A warning per deploy workflow with a job on shipmill's own runner, while a lane waits for main to
    settle: the wait holds that runner after each push (spec 015)"""
    text = workflow(CALLER)
    if config is None or text is None:
        return []
    settings = config.settings
    runners = release_runners(text, f".github/workflows/{CALLER}")
    if not runners or settings.quiet_minutes <= 0:
        return []
    deploys = [name for rule in settings.lanes.values() for name in rule.dispatch]
    deploys += [environment.workflow for environment in settings.environments.values()]
    rows = []
    for name in dict.fromkeys(deploys):
        for job, keys in jobs(workflow(name) or "").items():
            labels = job_runner(keys["runs-on"]) if "runs-on" in keys else None
            if labels is None:
                continue
            shared = next((runner for runner in runners if labels <= runner or runner <= labels), None)
            if shared is not None:
                said = (
                    f"{name}'s job {job} runs on {', '.join(sorted(labels))}, as shipmill's release jobs do"
                    f" ({', '.join(sorted(shared))}): a runner takes one job at a time, so the settle wait holds it"
                    f" for up to {settings.quiet_minutes} minutes after each push and a deploy queues behind it;"
                    " give shipmill a runner of its own (another label or instance), or drop quiet_minutes for a"
                    " schedule"
                )
                rows.append(Row(State.RUNNER_SHARED, said, warning=True))
                break
    return rows


def changelog_rows(config: Config | None, rules: Mapping[str, str]) -> list[Row]:
    """A warning per line of the contributor rules that mentions Unreleased, once pull requests add
    fragments; the files, by name in rules, are the maintainer's to change (D-42)"""
    changelog = None if config is None else config.settings.changelog_config
    if changelog is None or changelog.fragments is None:
        return []
    said = (
        f"mentions Unreleased: with fragments on, each pull request adds {changelog.fragments}/<issue>-<slug>.md"
        " and leaves CHANGELOG.md alone; the change is yours (D-42)"
    )
    return [
        Row(State.CHANGELOG_RULES, f"{name}:{number} {said}", warning=True)
        for name, text in rules.items()
        for number in unreleased_lines(text)
    ]
