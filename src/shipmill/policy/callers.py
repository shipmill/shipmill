"""The workflows `init` writes, which call shipmill's reusable ones (specs 001, 015, 032, 125): their text
from what the config says, each call pinned to the major version of the shipmill that writes it"""

import json
import re
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.land_job import LOCAL_LAND
from shipmill.domain.release.version import Version
from shipmill.domain.release.workflow_pin import pinned_major
from shipmill.policy import requires
from shipmill.policy.release import Style, VersionFiles
from shipmill.policy.ticks import HOURLY_TICKS, Ticks

BOT_REPO = "shipmill/shipmill"


def major_tag(running: Version | None = None) -> str:
    """The tag a written workflow pins (S-175-20): `v0` for any 0.x, `v1` for 1.x; running is the shipmill
    that writes it, by default the one that runs"""
    return f"v{pinned_major(requires.running() if running is None else running)}"


@dataclass(frozen=True, slots=True)
class RunsOn:
    """The runner the release workflows' jobs run on (spec 015): one label, or a list of
    labels that a runner must all carry, as prepare.yml's, land.yml's, and operate.yml's
    `runs-on` input takes"""

    labels: tuple[str, ...]
    listed: bool

    # a bare YAML scalar can't start with an indicator; a runner label never does
    _INDICATOR = re.compile(r"[-?:,\[\]{}#&*!|>'\"%@`]")
    # a label YAML reads as the string it is when bare; any other (true, null, ~, 123, foo:)
    # would reach the `string` input as a bool, a null, a number, or not parse at all
    _PLAIN = re.compile(r"[A-Za-z][A-Za-z0-9_./-]*")
    _NOT_STRINGS = frozenset({"true", "false", "null", "yes", "no", "on", "off", "y", "n"})

    @classmethod
    def parse(cls, text: str) -> RunsOn:
        """A label, or a JSON list of labels when it starts with `[`"""
        if text.startswith("["):
            try:
                value = json.loads(text)
            except json.JSONDecodeError as exc:
                raise ShipmillError(f"--runs-on {text!r} starts with '[' but isn't JSON: {exc.msg}") from exc
            if not (isinstance(value, list) and value and all(isinstance(v, str) and v for v in value)):
                raise ShipmillError(f"--runs-on {text!r} is not a non-empty JSON list of non-empty strings")
            return cls(tuple(value), listed=True)
        if not text:
            raise ShipmillError("--runs-on '' is empty; name a runner label, or a JSON list of labels")
        if re.search(r"[\s'\",]", text):
            raise ShipmillError(
                f"--runs-on {text!r} is not a runner label: it holds whitespace, a quote, or a comma;"
                ' for several labels pass a JSON list, such as \'["self-hosted", "linux"]\''
            )
        if cls._INDICATOR.match(text):
            raise ShipmillError(f"--runs-on {text!r} is not a runner label: it starts with {text[0]!r}")
        return cls((text,), listed=False)

    def yaml(self) -> str:
        """The input's value in release.yml: a label bare, a list as compact JSON in single quotes,
        since an unquoted list would reach the workflow as a YAML sequence, not a string; a label
        YAML would read as something else is single-quoted too"""
        if not self.listed:
            label = self.labels[0]
            if self._PLAIN.fullmatch(label) and label.lower() not in self._NOT_STRINGS:
                return label
            return "'" + label.replace("'", "''") + "'"
        return "'" + json.dumps(list(self.labels), separators=(",", ":")).replace("'", "''") + "'"


@dataclass(frozen=True, slots=True)
class Detected:
    name: str
    branch: str
    style: Style
    version_files: VersionFiles


def caller_text(
    d: Detected,
    ci: str,
    runs_on: RunsOn | None = None,
    ticks: Ticks = HOURLY_TICKS,
    land_environment: str | None = None,
    local_land: bool = False,
    running: Version | None = None,
) -> str:
    """The Release workflow; runs_on: the runner prepare.yml's and land.yml's jobs run on,
    which without it stay on their default, ubuntu-latest; ticks: the schedule the policy
    needs, the hourly tick by default (spec 015); land_environment: the environment whose
    SHIPMILL_LAND_KEY the land job pushes the protected branches with, as the App (spec 054);
    local_land: the land job calls the local land job, .github/workflows/shipmill-land.yml,
    in place of shipmill's land.yml (spec 121); running: the shipmill that writes it, whose major
    version it pins"""
    ref = major_tag(running)
    uses = f"{BOT_REPO}/.github/workflows"
    land_uses = f"./{LOCAL_LAND.as_posix()}" if local_land else f"{uses}/land.yml@{ref}"
    runner = "" if runs_on is None else f"\n      runs-on: {runs_on.yaml()}"
    # a called workflow reads no secret, its environment's SHIPMILL_LAND_KEY included, unless
    # the caller passes it (#1180)
    land = (
        ""
        if land_environment is None
        else f"\n      land-environment: {land_environment}"
        "\n    secrets: inherit # the land job reads SHIPMILL_LAND_KEY"
    )
    return f"""name: Release

# shipmill: https://github.com/{BOT_REPO}. The policy in
# .github/shipmill.toml decides what releases and when; this file only wires
# shipmill's workflows to this repository's CI.

on:
  push:
    branches: [{d.branch}]
{ticks.yaml()}  workflow_dispatch:
    inputs:
      lane:
        description: "policy: follow the policy; a lane: release it now, skipping triggers but not gates"
        type: choice
        options: [policy, dev, rc, stable, hotfix]
        default: policy
      dry-run:
        description: "Show the release commit, push nothing"
        type: boolean
        default: true
      hotfix-prs:
        description: "hotfix: merged pull requests to ship, such as 12,15"
        type: string
        default: ""
      hotfix-from:
        description: "hotfix: the stable tag to fix; empty takes the latest"
        type: string
        default: ""

permissions:
  contents: read

jobs:
  prepare:
    uses: {uses}/prepare.yml@{ref}
    with:
      lane: ${{{{ inputs.lane != 'policy' && inputs.lane || '' }}}}
      dry-run: ${{{{ inputs.dry-run || false }}}}
      hotfix-prs: ${{{{ inputs.hotfix-prs || '' }}}}
      hotfix-from: ${{{{ inputs.hotfix-from || '' }}}}{runner}
    permissions:
      contents: write # pushes the release commit's work branch
      issues: write # blockers and milestones; opens the issue a hold or release = "propose" leads to
      pull-requests: read # a hotfix's merge commits
      actions: read # replaces a work branch a cancelled run left, once no other run owns it

  ci:
    needs: prepare
    if: needs.prepare.outputs.sha != ''
    uses: ./.github/workflows/{ci}
    with:
      ref: ${{{{ needs.prepare.outputs.sha }}}}

  land:
    needs: [prepare, ci]
    if: always() && needs.prepare.outputs.sha != ''
    uses: {land_uses}
    with:
      ci-result: ${{{{ needs.ci.result }}}}
      lane: ${{{{ needs.prepare.outputs.lane }}}}
      version: ${{{{ needs.prepare.outputs.version }}}}
      sha: ${{{{ needs.prepare.outputs.sha }}}}
      base: ${{{{ needs.prepare.outputs.base }}}}{runner}{land}
    permissions:
      contents: write # main, release branches, tags, and releases
      actions: write # starts the lane's dispatch workflows
      issues: write # closes the issue release = "propose" opens, and proposes config upgrades
"""


_CONTENTS_READ = "contents: read # the config and the release tags"
_CONTENTS_WRITE = "contents: write # moves shipmill/rollback/<env> for a push environment's rollback"


def operate_caller_text(
    rollback_branch: bool = False, runs_on: RunsOn | None = None, running: Version | None = None
) -> str:
    """The operate caller; rollback_branch: a push environment sets health, so its rollback
    moves shipmill/rollback/<env> and the job needs contents: write (spec 125, D-9, D-143);
    runs_on: the runner operate.yml's job runs on, which without it stays on its default,
    ubuntu-latest (#2275); running: as `caller_text`'s"""
    ref = major_tag(running)
    uses = f"{BOT_REPO}/.github/workflows"
    contents = _CONTENTS_WRITE if rollback_branch else _CONTENTS_READ
    runner = "" if runs_on is None else f"\n      runs-on: {runs_on.yaml()}"
    return f"""name: Operate

# shipmill: https://github.com/{BOT_REPO}. Every 10 minutes shipmill operate checks the
# health of each environment in .github/shipmill.toml, records it as GitHub deployment
# statuses, promotes a release once its source environment baked it, and rolls back an
# environment that fails its checks, opening an incident issue. Approve a deploy that waits
# on a proposal issue with: gh workflow run operate.yml -f approve=<environment> -f
# dry-run=false; a proposed rollback with -f approve-rollback=<environment> instead

on:
  schedule:
    - cron: "*/10 * * * *"
  workflow_dispatch:
    inputs:
      approve:
        description: "Deploy the tag proposed for this environment, once"
        type: string
        default: ""
      approve-rollback:
        description: "Start the rollback an incident proposes for this environment, once"
        type: string
        default: ""
      dry-run:
        description: "Show what it would do, change nothing"
        type: boolean
        default: true

permissions:
  contents: read

jobs:
  operate:
    uses: {uses}/operate.yml@{ref}
    with:
      approve: ${{{{ inputs.approve || '' }}}}
      approve-rollback: ${{{{ inputs.approve-rollback || '' }}}}
      dry-run: ${{{{ inputs.dry-run || false }}}}{runner}
    permissions:
      {contents}
      deployments: write # reads deployments and records health as their statuses
      actions: write # starts the deploy workflows
      issues: write # the hold, the issue a deploy under propose or the hold opens, and incidents
"""


def downstream_caller_text(running: Version | None = None) -> str:
    """The Downstream tests workflow, which runs each [downstream] repository's tests on a
    pull request through shipmill's downstream.yml (spec 032); running: as `caller_text`'s"""
    ref = major_tag(running)
    uses = f"{BOT_REPO}/.github/workflows"
    return f"""name: Downstream tests

# shipmill: https://github.com/{BOT_REPO}. On each pull request shipmill starts the test
# workflow of every repository in .github/shipmill.toml's [downstream] and writes its result
# as a check named "downstream: <name>". A fork's pull request waits for a person, who starts
# it for the head SHA they read: gh workflow run downstream.yml -f pr=<N> -f sha=<head SHA>

on:
  pull_request_target:
    types: [opened, synchronize, reopened]
  workflow_dispatch:
    inputs:
      pr: {{description: "pull request to test", required: true, type: number}}
      sha: {{description: "the head SHA you read; the run refuses any other", required: true, type: string}}
      collect: {{description: "set by shipmill: the head SHA to collect results for", type: string, default: ""}}
permissions:
  actions: write          # start this workflow's collect run
  checks: write           # write one check per downstream on the pull request's head
  contents: read
  pull-requests: read
jobs:
  downstream:
    uses: {uses}/downstream.yml@{ref}
    with:
      pr: ${{{{ github.event.pull_request.number || inputs.pr }}}}
      sha: ${{{{ inputs.sha }}}}
      collect: ${{{{ inputs.collect }}}}
    secrets:
      downstream-key: ${{{{ secrets.SHIPMILL_DOWNSTREAM_KEY }}}}
"""
