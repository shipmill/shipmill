"""The rows of [environments]: each one's deploy workflow, and the workflow that runs `shipmill operate`"""

from pathlib import Path

from shipmill.commands._doctor.row import Row, Status
from shipmill.commands._doctor.texts import (
    LOCAL_OPERATE,
    REF_GUARD,
    job_grants,
    on_push,
    sets_environment,
    starts,
    takes_input,
)
from shipmill.domain.release.caller import OPERATE_CALLER
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.workflow_file import WORKFLOWS_DIR
from shipmill.policy.autonomy import Autonomy, Hold
from shipmill.policy.settings import Settings


def deploy_row(path: Path, environment: str, caller: Path, operated: bool) -> Row:
    """An environment's workflow takes the tag and the environment, and a job names the
    environment, without which GitHub records no deployment. A WARN when no step fails a run
    off the tag it deploys (#80), and when an environment operate watches (D-9) has a workflow
    that doesn't start the operate caller after the deploy, for a first check right away (#84)"""
    name = f"{path.name} ({environment})"
    if not path.is_file():
        return Row(Status.FAIL, "environment", f"{name}: no .github/workflows/{path.name}")
    text = path.read_text(encoding="utf-8")
    missing = [f"the '{i}' input" for i in ("tag", "environment") if not takes_input(text, "workflow_dispatch", i)]
    if not sets_environment(path, set()):
        missing.append("a job with environment: (GitHub records a deployment only then)")
    if missing:
        return Row(Status.FAIL, "environment", f"{name} lacks {', '.join(missing)}")
    passed = [f"{name} runs on workflow_dispatch with 'tag' and 'environment' inputs"]
    warned = []
    if REF_GUARD.search(text):
        passed.append("fails a run that isn't on the tag")
    else:
        warned.append(
            "no step fails a run whose github.ref isn't refs/tags/<tag>: a run started without --ref <tag>"
            " deploys the tag under the branch's ref, which names no release tag (the README's deploy workflow"
            " shows the guard)"
        )
    return watched_row(text, caller, operated, passed, warned)


def push_deploy_row(path: Path, environment: str, caller: Path, operated: bool) -> Row:
    """A push environment's workflow (spec 125): a job names the environment, without which
    GitHub records no deployment (a FAIL); a WARN without a `push` trigger, which deploys each
    push to the default branch, or without `workflow_dispatch` taking the `environment` input,
    on which operate starts a rollback on shipmill/rollback/<env>. It takes no tag, so neither
    the 'tag' input nor the ref guard is asked for"""
    name = f"{path.name} ({environment})"
    if not path.is_file():
        return Row(Status.FAIL, "environment", f"{name}: no .github/workflows/{path.name}")
    text = path.read_text(encoding="utf-8")
    if not sets_environment(path, set()):
        return Row(
            Status.FAIL, "environment", f"{name} lacks a job with environment: (GitHub records a deployment only then)"
        )
    warned = []
    if on_push(text):
        passed = [f"{name} deploys on push"]
    else:
        passed = [f"{name} has a job with environment:"]
        warned.append('it has no push trigger, so a push to the default branch doesn\'t deploy it (deploy = "push")')
    branch = f"shipmill/rollback/{environment}"  # D-143: the branch a push environment's rollback runs on
    if takes_input(text, "workflow_dispatch", "environment"):
        passed.append(f"runs on workflow_dispatch with an 'environment' input for a rollback on {branch}")
    else:
        warned.append(
            "it doesn't run on workflow_dispatch with an 'environment' input, so a rollback can't start: operate"
            f" moves {branch} to the commit to redeploy and runs the workflow there with -f environment={environment}"
        )
    return watched_row(text, caller, operated, passed, warned)


def watched_row(text: str, caller: Path, operated: bool, passed: list[str], warned: list[str]) -> Row:
    """The environment row, once its contract holds: a WARN when an environment operate
    watches (D-9) has a workflow that doesn't start the operate caller after the deploy, for a
    first check right away (#84)"""
    begun = starts(text, caller.name)
    if begun is True:
        passed.append(f"starts {caller.name} after the deploy")
    elif operated and begun is False:
        warned.append(f"it starts {caller.name} as a dry run: add -f dry-run=false")
    elif operated:
        warned.append(
            f"it doesn't start {caller.name} after the deploy, so the first health check waits for the"
            f" schedule: add a job that needs the deploy job and runs `gh workflow run {caller.name}"
            " -f dry-run=false` with actions: write"
        )
    detail = "; ".join(passed)
    if warned:
        return Row(Status.WARN, "environment", f"{detail}, but {'; and '.join(warned)}")
    return Row(Status.PASS, "environment", detail)


def operate_caller(root: Path) -> Path:
    """The workflow that runs shipmill operate, relative to root: OPERATE_CALLER, except in the
    repository hosting shipmill, whose .github/workflows/operate.yml is the reusable workflow
    itself; there, the first workflow calling it locally (uses: ./.github/workflows/operate.yml),
    as its Release workflow calls prepare.yml and land.yml"""
    hosted = root / OPERATE_CALLER
    if not (hosted.is_file() and takes_input(hosted.read_text(encoding="utf-8"), "workflow_call", "tool")):
        return OPERATE_CALLER
    for path in sorted(hosted.parent.iterdir()):
        if path != hosted and path.suffix in (".yml", ".yaml") and LOCAL_OPERATE.search(path.read_text("utf-8")):
            return path.relative_to(root)
    return OPERATE_CALLER


def operate_row(settings: Settings, hold: Hold, root: Path, caller: Path, cli: str) -> Row | None:
    """The operate caller (relative to root), only when an environment is promoted, has a
    health URL, or declares probes (D-9): it runs on a schedule, writes deployment statuses,
    and starts deploy workflows; contents: write only where a push environment sets health,
    whose rollback moves a branch (spec 125)"""
    used = [e.name for e in settings.environments.values() if e.source is not None or e.health or e.probes]
    if not used:
        return None
    probed = any(e.probes for e in settings.environments.values())
    keys = "from, health, or probes" if probed else "from or health"
    why = f"{', '.join(used)} {'uses' if len(used) == 1 else 'use'} {keys}"
    if not (root / caller).is_file():
        detail = f"{why}, but no {caller} runs shipmill operate: `{cli} init --operate` writes it"
        return Row(Status.WARN, "operate", detail)
    text = (root / caller).read_text(encoding="utf-8")
    if job_grants(text, "operate.yml", "deployments") is None:
        return Row(Status.WARN, "operate", f"{why}, but no job in {caller} calls shipmill's operate.yml")
    needed = ["deployments", "actions"]
    proposes = any(settings.autonomy.configured(s) is Autonomy.PROPOSE for s in settings.autonomy.stages())
    if proposes or hold.on or settings.incident_label:
        # the proposal issue a deploy under propose or the hold opens, and the incident a
        # failing environment with a health URL, or one whose probes answer differently, opens
        needed.append("issues")
    if settings.push_health:
        # spec 125, D-9: a push environment's rollback moves shipmill/rollback/<env>, a branch
        needed.append("contents")
    missing = [f"{name}: write" for name in needed if not job_grants(text, "operate.yml", name)]
    if missing:
        return Row(Status.WARN, "operate", f"the job in {caller} that calls operate.yml lacks {', '.join(missing)}")
    detail = f"{caller} runs shipmill operate with {', '.join(needed)}: write"
    if settings.incident_label:
        held = ", ".join(lane for lane in Lane if lane in settings.blocker_lanes)
        if any(e.health for e in settings.environments.values()):
            detail += (
                f"; rolls back after {settings.operate.rollback_after} failed checks in a row and opens an"
                f" incident labelled {settings.incident_label!r}, which holds {held}"
            )
        else:  # probes and no health URL: only a compare opens one (spec 084)
            detail += (
                f"; rolls back and opens an incident labelled {settings.incident_label!r} when an environment"
                f" answers differently than the previous release, which holds {held}"
            )
    return Row(Status.PASS, "operate", detail)


def environment_rows(root: Path, settings: Settings) -> list[Row]:
    """Each environment's deploy workflow; spec 125: one that deploys each push takes no tag"""
    caller, found = operate_caller(root), []
    for env in settings.environments.values():
        watched = env.source is not None or bool(env.health) or bool(env.probes)  # D-9: only these need operate
        row = push_deploy_row if env.push else deploy_row
        found.append(row(root / WORKFLOWS_DIR / env.workflow, env.name, caller, watched))
    return found
