### Breaking

- `@v1` is the major tag now: the `tool` defaults of `prepare.yml`, `land.yml`, `operate.yml` and `downstream.yml` name it, and `shipmill init` writes it. `@v0` stays on the last 0.x release for good and gets no more fixes, so a repository whose workflows pin `@v0` keeps releasing with that one until its owner changes `@v0` to `@v1` in each `uses:` line, with `shipmill upgrade --apply workflows-major` or by hand. Its own release run stays on 0.x and can't tell it: a gate proposes the move as an upgrade issue and `shipmill doctor` names it, and a repository with neither has these notes alone. A repository with a local land job, `.github/workflows/shipmill-land.yml`, refreshes that copy together with the pins, since its `tool` default names `@v0` too: `workflows-major` does both, and after an edit by hand run `shipmill init --caller --land-as-app --force`. With the pins alone, `prepare` would run 1.x and `land` 0.x. A workflow that sets `tool:` to a version raises it together with the pins. A gate's launchd job installed long ago to run from `@v0` starts from the last 0.x for good, though each tick still runs the plugin's version: `shipmill launchd` writes it anew. The plugin updates itself, or by hand where `autoUpdate` is off (S-176-9, #3731)
- The config keys removed in 0.x stop a command that reads `.github/shipmill.toml` with exit 2, the release's own included: `[lanes.stable] min_soak_days`, `[agents] prs`, `[agents] plugin_update`, `[agents] credit`, `[agents] notify`, `[agents] remind_hours`, `[agents] state_labels`, and the tables `[roadmap]` and `[notices]`. `shipmill upgrade` lists the edit that takes each out, and `shipmill upgrade --apply <id>` makes it. From 1.0.0 on, removing a key needs a new major version (D-249, S-176-10, #3731)
- Every command and option removed in 0.x, by the release that dropped it. Each is refused with exit 2, so a script that still uses one has to change (S-176-10, #3731):
  - 0.292.0: `shipmill labels`
  - 0.337.0: `shipmill link --migrate` and its `--dry-run`
  - 0.343.0: `shipmill queue` (`shipmill gate owner/name --dry-run --walk` prints the gate's listing), `shipmill status --item` (now `shipmill items show N`), `shipmill status --summary` and `shipmill status --full` (`shipmill status` alone), `shipmill items show --compare`, and `shipmill state watch --item`, `--open-items` and `--triage-out`
  - 0.352.0: `shipmill items show -v`
  - 0.402.0: `shipmill state intake --tool` and `--stale-report`
  - 0.410.0: `shipmill progress --product`, which its `--help` never showed
  - 0.412.0: `shipmill wait --linked` and `shipmill script chains link --by-wait`
  - 0.413.0: `shipmill evals check`, `shipmill evals compare` and `shipmill evals explain`
  - 0.440.0: `shipmill launchd --every`; `shipmill gate --every` still takes the option
  - 0.448.0: `shipmill deprecations` and `shipmill script gh-call`
