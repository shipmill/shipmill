### Changed

- With `SHIPMILL_OPERATE_KEY` and `[agents] app_id`, `operate.yml` mints the App's token with `actions: write` beside `issues: write`, still limited to the repository, and operate starts every deploy and rollback with it (a promotion, a missed deploy, a rollback, `--approve`, `--approve-rollback`), so the deploy run's triggering actor is `<app-slug>[bot]` and a production guard can admit the App and no other workflow; the App needs Actions: write on the repository; without the secret every dispatch stays on `github.token` (#2276)
