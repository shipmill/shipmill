# S-125: A push deploy is watched and rolled back like a tagged one

status: built
serves: G-13, G-2

## Problem

`shipmill operate` reads what runs where from GitHub's deployments, and takes a deployment's
release from its ref only when that ref is a release tag, or a sha a release tag points at
(`tag_of` in `src/shipmill/operate.py`). A service whose deploy workflow runs `on: push` to
the default branch records every deployment on the branch (`main`), never on a tag. For such
an environment operate reports `deployment ref 'main' names no release tag` and stops there:
no health check, no deployment status, no rollback after `[operate] rollback_after` failed
checks, no incident (#2274). `shipmill doctor` FAILs its `environment` row too, since the
workflow takes no `tag` input.

That leaves the services that ship on every merge, the ones that move fastest, with no
automatic recovery: a bad push stays in production until a person notices. G-13 asks that a
release with a known defect be rolled back by itself with one incident, and G-2 that the
maintainer can trust what ships without reading every diff. The maintainer answered #2274
"spec it now under G-13". Related: #2198, #2232, #1917, and #2276 (operate dispatching as
the App).

This spec keeps D-31: shipmill decides when to roll back and verifies it; the repo's own
deploy workflow redeploys. The one thing shipmill writes besides statuses and issues is a
branch of its own that points the workflow at the commit to redeploy, a reference of
shipmill's own as D-31 allows.

## Behaviour

### A push environment

An environment in `[environments]` of `.github/shipmill.toml` (D-4, parsed in
`src/shipmill/environments.py`) declares that its deploy runs on a push with one new key:

```toml
[environments.production]
deploy = "push"                       # its workflow deploys each push to the default branch
workflow = "deploy.yml"
health = "https://example.com/health"
```

`deploy` is `"tag"` (the default, today's behaviour) or `"push"`. A push environment sets
neither `lane` nor `from`, and no `bake_minutes` or `[[environments.<name>.probes]]`; any of
them, another value of `deploy`, or a `from` that names a push environment exits 2 naming the
table and the key, as the other keys of `[environments]` do. A config without `deploy` loads
and behaves exactly as today (D-63). `Environment` gains `push`, true for a push environment.

Why a key, not the deployment's ref alone: a branch ref already shows a push deploy, but
today `lane` or `from` is required and means nothing for such an environment; the rollback
dispatch takes other inputs than a tag deploy's, and GitHub refuses an input the workflow
doesn't declare, so shipmill must know which contract the workflow follows; and a tag
environment whose newest deployment is a branch (a hand run on `main`) keeps today's report
rather than silently turning into commit watching. One key is the least new contract that
says all three.

### What a push environment runs

For a push environment, a deployment's identity is its `sha` (`Deployment.sha` in
`src/shipmill/github.py`), whatever its ref. `observe()` finds the current deployment as
today (the newest that reached `success`) and checks its health whenever `health` is set,
with no release tag needed. The health check is `probe()`'s, unchanged but for one point: a
JSON body's `version` is not compared, since a push deploy has no release version to name.

The health history is the same deployment statuses as a tagged environment's, written by
`_status`: `success` `shipmill health: healthy` once healthy (nothing is promoted from a push
environment, so it never bakes), and one `failure` `shipmill health: <detail>` per failed
check until `rollback_after` stand in a row.

The run summary's Tag column names a push environment's current deployment as
`<ref>@<first 7 of sha>` (`main@1a2b3c4`), and its Health column as for a tagged one. The
report no longer says `names no release tag` for a push environment. For a tag environment
with a `lane` whose current deployment's ref is a branch, the report keeps that text and adds
`; set deploy = "push" in [environments.<name>] if its workflow deploys on push`. A tag
environment with `from` reports and promotes as today.

### Promotion, bake, and the missed-deploy catch-up stay tag-only

A push deploy has no release to promote or catch up. `_wanted` returns, for a push
environment, the reason `deploys on push: no release to promote or catch up`, and dispatches
nothing; no deploy proposal opens for it, and `--approve <env>` on it exits 2 with that
reason. A tagged environment's promotion, bake, and catch-up are unchanged.

### The rollback target and how it is started

At `rollback_after` failed checks in a row, the rollback target is the newest deployment
before the current one, on another sha, that reached `success` there and whose last
shipmill health status (if any) isn't `failure`: `_previous`'s rule, comparing shas instead
of tags. With none, the incident says `no rollback: no earlier commit reached success here`.

The rollback follows `[autonomy] rollback` under the hold, as today (D-7, D-8): `act`
starts it; `propose`, or `act` while a `shipmill-hold` issue is open, has the incident say
which commit it would deploy, and `--approve-rollback <env>` starts it once; `observe` only
says so. Starting it is two writes, with the token operate dispatches with (D-141: the App's
when the caller passes `SHIPMILL_OPERATE_KEY`, which `operate.yml` then mints with
`contents=write` as well when the config declares a push environment that sets `health`, and
`github.token` otherwise):

1. **Move the rollback branch**: `shipmill/rollback/<env>` is set to the target sha (`PATCH
   repos/{owner}/{repo}/git/refs/heads/shipmill/rollback/<env>` with `force`, or `POST
   repos/{owner}/{repo}/git/refs` when it doesn't exist yet), through a new `GitHub` method
   `move_branch`
2. **Dispatch the workflow on it**: `gh workflow run <workflow> --ref
   shipmill/rollback/<env> -f environment=<env>`, with no `tag` input; `dispatch` accepts
   no tag for this case

GitHub records the rollback's deployment on that branch at the target sha, so the next
operate run reads what runs there from the deployment alone. The workflow file that runs is
the target commit's, so it must declare `workflow_dispatch` with an `environment` input at
that commit.

A rollback is started once: a deployment newer than the bad one whose sha is the target's,
or a run of the workflow on `shipmill/rollback/<env>` created since the checks began
failing, means it was (`_rolled_back`, and `approve_rollback`'s checks). shipmill starts none
again by itself, whatever came of it. One that failed (no run of it is unfinished, its
deployment never reached success, and the newest run or deployment ended otherwise, or the run
deployed nothing there) is said once on the incident with the run's link, and the incident
goes back to `proposed`: a person may start it again with `--approve-rollback`, which refuses
only while a run is unfinished or a deployment of the target didn't fail (#3835). When GitHub refuses
the branch move or the dispatch (the target commit's workflow lacks `workflow_dispatch`, a
protection rule refuses the branch), the incident still opens, in state `failing`, saying
`rollback not started: <GitHub's message>`, and the run exits 2 after reporting every
environment, naming the refusal on stderr as any `ReleaseError` does.

### The incident

One incident per push environment and bad commit, labelled `[operate] incident_label`, as
for a bad tag. Its hidden line names commits instead of tags:

`<!-- shipmill:incident env=<env> commit=<sha> to=<sha or -> state=<state> -->`

`Incident.read` reads both forms; a line with `tag=` parses as today. The production record
of an area (`src/shipmill/area_record.py`, spec 083) reads a commit incident's line without
failing and raises no area from it, since it names no release: `decide record`, `decide
classify`, and `pr_gate.py` read the record as if that incident weren't there. The title is
`Incident: <env> fails its health checks on <first 7 of sha>`, and the body says
`**<env>** failed <n> health checks in a row on commit <sha> (deployed from <ref>)`, then
the health check, the last check, the body excerpt, and the rollback, as a tag incident's
body does. Later runs comment on it instead of opening another: when the environment is
healthy again on the bad commit or the rollback's, and, when the rollback's commit fails its
checks too, once, stopping (`stopped`) rather than rolling back a second time. It holds the
blocker lanes like any incident.

### Doctor

`shipmill doctor` (`src/shipmill/doctor.py`) reads a push environment's workflow by its own
contract: its `environment` row FAILs without a job that sets `environment:` (as today), and
WARNs, naming that rollback can't start, without a `push` trigger or without
`workflow_dispatch` with an `environment` input; it asks for no `tag` input and no ref guard.
The `operate` row asks for `contents: write` on the job that calls operate.yml only when a
push environment sets `health` (D-9), since moving the rollback branch needs it.

### Docs

`docs/release-lanes.md` (Environments; Operate) documents `deploy = "push"`, the workflow it
expects (`on: push` to the default branch plus `workflow_dispatch` with an `environment`
input, a job with `environment:`), the rollback branch, the deployment branch rule a
protected GitHub environment needs for `shipmill/rollback/*`, that an unfiltered `on: push`
deploys the rollback branch's push as well, and the `contents: write` grant.

Touched areas: `src/shipmill/environments.py`, `src/shipmill/operate.py` (`tag_of`,
`observe`, `_previous`, `_rollback`, `_rolled_back`, `_incident`, `incident_body`,
`incident_title`, `Incident`, `_wanted`, `approve`, `approve_rollback`, `summary`),
`src/shipmill/github.py` (`dispatch`, `move_branch`), `src/shipmill/area_record.py`
(`counted`), `src/shipmill/doctor.py`, `.github/workflows/operate.yml`,
`docs/release-lanes.md`, `shipmill operate`, `shipmill doctor`, and `tests/test_operate.py`,
`tests/test_environments.py`.

Adds: `deploy`, `Environment.push`, `move_branch`, `shipmill/rollback/<env>`, `commit=`

## Acceptance criteria

- S-125-1: `[environments.<name>] deploy = "push"` with `workflow` and `health` loads as a push environment; `deploy` with any value but `"tag"` or `"push"`, a push environment with `lane`, `from`, `bake_minutes`, or probes, and a `from` naming a push environment each exit 2 naming the table and the key; a config without `deploy` loads as before, every environment a tag one
- S-125-2: `shipmill operate` on a push environment whose current deployment's ref is `main` checks its `health` URL, reports `main@<7 of sha>` and `healthy (HTTP 200)`, and its report holds no `names no release tag`; a health body whose `version` names any other value still reads healthy
- S-125-3: a failed check on a push environment writes one `failure` status `shipmill health: <detail>` on the current deployment per run until `rollback_after` stand in a row, and a passing check after a failure writes `success` `shipmill health: healthy`, exactly as for a tagged environment
- S-125-4: at `rollback_after` failed checks under `act`, operate moves `shipmill/rollback/<env>` to the sha of the newest earlier deployment on another sha that reached `success` with no failed last health status, then dispatches the environment's workflow on that branch with the input `environment=<env>` alone; a deployment on the bad sha, one that never reached `success`, and one whose last health status failed are skipped
- S-125-5: the rollback is started once: a later run that finds a deployment newer than the bad one on the target sha, or a run of the workflow on `shipmill/rollback/<env>` since the checks began failing, moves no branch and dispatches nothing, saying `started already`
- S-125-6: under `propose`, or `act` with an open `shipmill-hold` issue, the incident names the target commit and `--approve-rollback <env>` moves the branch and dispatches once; under `observe` nothing is moved or dispatched; with no earlier successful commit the incident says `no rollback: no earlier commit reached success here`
- S-125-7: one incident opens per push environment and bad commit, titled `Incident: <env> fails its health checks on <7 of sha>`, its hidden line `env=<env> commit=<sha> to=<sha or -> state=<state>`, its body naming the full bad sha and the deployment's ref; later failing runs comment on it rather than opening another, and an incident line with `tag=` still parses as a tag incident; the area record (spec 083) reads a commit incident without failing and raises no area from it
- S-125-8: once the environment passes its check on the rollback's commit, operate comments that it is healthy again and marks the incident `healthy`; when the rollback's commit fails `rollback_after` checks too, it comments once, marks it `stopped`, and starts no second rollback
- S-125-9: when GitHub refuses the branch move or the dispatch, the incident opens in state `failing` saying `rollback not started: <GitHub's message>`, every environment is still reported, and `shipmill operate` exits 2 naming the refusal
- S-125-10: a push environment's report says `deploys on push: no release to promote or catch up`, operate dispatches no tag to it and opens no deploy proposal, and `shipmill operate --approve <env>` on it exits 2 with that reason
- S-125-11: a tag environment is unchanged: the existing operate tests pass as they are, and one with a `lane` whose current deployment's ref is a branch reports `deployment ref '<branch>' names no release tag; set deploy = "push" in [environments.<name>] if its workflow deploys on push` and checks no health
- S-125-12: `shipmill operate --dry-run` on a failing push environment reports `would open an incident` and the rollback it would start, naming the target commit, and moves no branch, writes no status or issue, and dispatches nothing
- S-125-13: `shipmill doctor` FAILs a push environment's `environment` row without a job setting `environment:`, WARNs it without a `push` trigger or without `workflow_dispatch` with an `environment` input, asks for no `tag` input or ref guard, and its `operate` row asks for `contents: write` only when a push environment sets `health`
- S-125-14: `docs/release-lanes.md` documents `deploy = "push"`, the workflow's `push` and `workflow_dispatch` triggers with the `environment` input, the `shipmill/rollback/<env>` branch and the deployment branch rule `shipmill/rollback/*`, and the `contents: write` grant

## Out of scope

- Judging a deploy by its error rate rather than a health URL: #2273
- Health without an HTTP endpoint (a worker, a queue consumer): #2232
- A canary or traffic shift before a full push deploy: the platform's (D-31)
- A rollback workflow of its own named in the environment's table: the same workflow on the rollback branch covers the push deploys seen so far; a `rollback_workflow` key can be its own request once a workflow can't redeploy an older commit
- Probes and the answer compare (spec 084) on a push environment: it compares releases between two tags; a compare between commits can be its own request
- Promoting a push environment's commit to another environment: promotion moves releases, and a push deploy has none
- A stale-instance check for a push deploy (a health body naming the commit it runs): the body's `version` is not read; naming a commit there can be its own request
- Deleting `shipmill/rollback/<env>` after the rollback: the next rollback moves it again
- Deployment notices (D-69) and the change failure rate in `metrics.py` for push deploys
- Raising an area's production record (spec 083) from a push incident: the record counts releases, and a push deploy has none

## Decisions relied on

- D-4: the push environment is declared in `[environments]` of `.github/shipmill.toml`
- D-6: operate reads only the health URL and GitHub's deployments
- D-7: the rollback acts by default
- D-8: a hold turns the rollback from act into propose
- D-9: `contents: write` is asked for only where a push environment sets `health`
- D-31: the deploy workflow redeploys; shipmill moves only its own reference, the rollback branch
- D-249 (supersedes D-63): a config without `deploy` loads and behaves as before
- D-141: the rollback's branch move and dispatch go with the token operate dispatches with, the App's when the caller passes `SHIPMILL_OPERATE_KEY`
- D-143: a push environment is rolled back through shipmill's own rollback branch (added by this spec's pull request)

## Issues

- shipmill/shipmill#2316: S-125-1, S-125-2, S-125-3, S-125-10, S-125-11
- shipmill/shipmill#2317: S-125-4, S-125-5, S-125-6, S-125-7, S-125-8, S-125-9, S-125-12
- shipmill/shipmill#2318: S-125-13, S-125-14

## Verification

Checked on main at df314fe4, after its build issues closed (#2316 by #2320, #2317 by #2322,
#2318 by #2321, with #2392's follow-up to doctor's push trigger reading). The tests naming
each criterion pass there (`pytest -k s125`, 53 passed), as do `tests/test_operate.py`,
`tests/test_operate_push.py`, `tests/test_environments.py`, and `tests/test_push_doctor.py`
whole (194 passed). Nothing ran against GitHub or a live service.

- S-125-1: read `environments.py`'s `_environment`, `_push`, and `_chain`; `shipmill decide levels` on a scratch config loaded a `deploy = "push"` environment beside a `lane` one, and exited 2 with `[environments] [production]: lane does not apply to deploy = "push"` and with `deploy must be "tag" or "push", got 'branch'`; `test_s125_1_*` in `tests/test_environments.py`, passing; holds
- S-125-2: read `operate.py`'s `observe`, which checks a push environment's health with no tag, `probe`, which compares no `version` without a release, and `running`, which names `<ref>@<sha7>`; `test_s125_2_*` in `tests/test_operate_push.py`, passing; holds
- S-125-3: read `operate.py`'s `_status`, shared with tagged environments, writing a `failure` per run until `rollback_after` and `success` `shipmill health: healthy` after; `test_s125_3_*` in `tests/test_operate_push.py`, passing; holds
- S-125-4: read `operate.py`'s `_push_previous`, `_start_push_rollback`, and `_dispatch`, `Environment.inputs` (`environment` alone), and `GhCli.move_branch` (PATCH with `force`, POST on 422 `Reference does not exist`) and `dispatch` with no tag; `test_s125_4_*` in `tests/test_operate.py`, passing; holds
- S-125-5: read `operate.py`'s `_push_rolled_back`, a newer deployment on the target sha or a run on `shipmill/rollback/<env>` since the checks began failing; `test_s125_5_*` in `tests/test_operate.py`, passing; holds
- S-125-6: read `operate.py`'s `_push_rollback` under the rollback autonomy and the hold, and `_approve_push_rollback`, which refuses a second start; `test_s125_6_*` in `tests/test_operate.py`, passing; holds
- S-125-7: read `operate.py`'s `commit_incident_title`, `commit_incident_line`, `commit_incident_body`, `CommitIncident`, `read_incident`, and `_push_incident`, and `area_record.py`'s `counted`, which skips a `CommitIncident`; `test_s125_7_*` in `tests/test_operate.py`, passing; holds
- S-125-8: read `operate.py`'s `_push_incident`: `_healthy_again` on the rollback's commit, and one `stopped` comment with no second rollback when that commit fails `rollback_after` checks; `test_s125_8_*` in `tests/test_operate.py`, passing; holds
- S-125-9: read `operate.py`'s `_push_rollback`, which catches the refusal into a `failing` incident, `operate`, which raises `RollbackNotStarted` after every report, and `cli.py`, which prints the reports and then raises it (exit 2); `test_s125_9_*` in `tests/test_operate.py`, for the branch move and the dispatch, passing; holds
- S-125-10: read `operate.py`'s `_wanted`, which returns `PUSH_RELEASE` before any promotion, catch-up, or proposal, and `approve`, which raises it; `test_s125_10_*` in `tests/test_operate_push.py`, passing; holds
- S-125-11: read `operate.py`'s `_wanted` and `_branch` (the hint only for a branch ref) and `observe` (no tag, no check); the tag environments' tests in `tests/test_operate.py` changed only the type of the fake `dispatch`'s tag, and pass; `test_s125_11_*` in `tests/test_operate_push.py`, passing; holds
- S-125-12: read `operate.py`'s `_push_incident` and `_push_rollback` under `dry_run`, which return `would open an incident; would roll back to <sha>: move ...` with no write, and `operate`'s `would mark`; `test_s125_12_*` in `tests/test_operate.py`, passing; holds
- S-125-13: read `doctor.py`'s `_push_deploy`, `_on_push`, and `_operate`, and `operate.yml`'s mint of `contents=write` only for a push environment with `health`; `test_s125_13_*` in `tests/test_push_doctor.py`, passing; holds
- S-125-14: read `docs/release-lanes.md`'s Push environments paragraph under Environments and the Operate section's `contents: write`; `test_s125_14_*` in `tests/test_push_doctor.py`, passing; holds
