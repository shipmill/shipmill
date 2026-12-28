"""A deploy a pass wants, under the environment's deploy autonomy and the hold: started, or kept in one issue that
`shipmill operate --approve <env>` acts on, which closes once the environment runs its tag or a later one"""

import datetime as dt
from dataclasses import dataclass

from shipmill.domain.release import release_marks
from shipmill.domain.release.caller import OPERATE_CALLER
from shipmill.domain.release.deployment import OPERATE_NAME
from shipmill.domain.release.version import Version
from shipmill.ops.observed import Observed
from shipmill.ops.operate_hub import OperateHub, Starts
from shipmill.ops.release_proposal import ProposalHub, app_ids, find_proposal, upsert
from shipmill.ops.rollback import start_workflow
from shipmill.policy.autonomy import HOLD_LABEL, Autonomy, EnvironmentName, Hold, Stage
from shipmill.policy.environments import Environment
from shipmill.policy.settings import Settings


@dataclass(frozen=True, slots=True)
class Wanted:
    """A deploy this run would make: the tag, and why"""

    tag: Version
    why: str
    promote: bool  # from a source environment, rather than a missed lane deploy
    since: dt.datetime  # a run of the environment's workflow on the tag since then deployed it already


def deploy_marker(env: str) -> str:
    """The marker line that finds an environment's deploy proposal again: its `propose` pair's,
    byte for byte the line it was before spec 160 (`release_marks.deploy_mark`)"""
    return release_marks.deploy_mark(env)


def proposal_title(env: Environment, wanted: Wanted) -> str:
    return f"Ready to {'promote' if wanted.promote else 'deploy'} {wanted.tag.tag} to {env.name}"


def proposal_body(env: Environment, wanted: Wanted, cause: str) -> str:
    approve = f"gh workflow run {OPERATE_NAME} -f approve={env.name} -f dry-run=false"
    if cause.startswith(f"held by {HOLD_LABEL}"):
        how = f"Close the open `{HOLD_LABEL}` issues first; then approve it:"
    else:
        how = "To deploy it, approve it:"
    return "\n".join(
        [
            release_marks.deploy_pairs(env.name, wanted.tag),
            f"shipmill would deploy **{wanted.tag.tag}** to {env.name} now ({wanted.why}), but {cause}.",
            "",
            how,
            "",
            "```",
            approve,
            "```",
            "",
            f"Approving starts `{env.workflow}` with this tag once and closes this issue. Each operate run"
            " updates this issue while the deploy waits.",
        ]
    )


def close_deployed(policy: Settings, github: OperateHub, seen: Observed, dry_run: bool) -> str | None:
    """Close the environment's open deploy proposal once the environment runs its tag or a
    later one, whoever deployed it; what it did"""
    if seen.current is None or seen.tag is None:
        return None
    issue = find_proposal(github, app_ids(policy), deploy_marker(seen.env.name))
    if issue is None:
        return None
    proposed = release_marks.proposed_tag(issue.body)
    if proposed is not None and proposed > seen.tag:
        return None
    if dry_run:
        return f"would close proposal #{issue.number}: {seen.tag.tag} deployed"
    text = f"{seen.env.name} runs {seen.tag.tag} now (deployment {seen.current.id})."
    if proposed != seen.tag:
        text += f" This issue proposed {proposed.tag if proposed else 'another tag'}, so it is closed too."
    github.close_issue(issue.number, text)
    return f"closed proposal #{issue.number}: {seen.tag.tag} deployed"


def act(
    policy: Settings,
    github: OperateHub,
    proposer: ProposalHub,
    dispatcher: Starts,
    env: Environment,
    wanted: Wanted,
    hold: Hold,
    dry_run: bool,
) -> str:
    stage = Stage.deploy(EnvironmentName(env.name))
    level = policy.autonomy.effective(stage, hold)
    would = "would " if dry_run else ""
    if level is Autonomy.ACT:
        if not dry_run:
            start_workflow(github, dispatcher, env, wanted.tag.tag, wanted.tag.tag)
        return f"{would}dispatch {env.workflow} with {wanted.tag.tag} ({wanted.why})"
    cause = policy.autonomy.cause(stage, hold)
    if level is Autonomy.OBSERVE:
        return f"would deploy {wanted.tag.tag} ({wanted.why}), but {cause}"
    if dry_run:
        return f"would propose {wanted.tag.tag} ({wanted.why}): {cause}"
    if proposer is github:
        fix = f"grant `issues: write` to the job that calls operate.yml in {OPERATE_CALLER}"
    else:
        fix = "give the App in [agents] app_id Issues: write on this repository"
    title, body = proposal_title(env, wanted), proposal_body(env, wanted, cause)
    number, outcome = upsert(proposer, app_ids(policy), deploy_marker(env.name), title, body, fix)
    return f"proposal #{number} {outcome}: {wanted.tag.tag} ({cause})"
