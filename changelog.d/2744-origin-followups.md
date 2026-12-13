### Fixed

- A pull request's body edited through `gh api -X PATCH repos/<owner>/<repo>/issues/<n>` keeps its origin lines as an edit on the pulls path does; the remaining skill steps that open a pull request name the origin lines or `--session`; `shipmill verify`'s headless env carries `SHIPMILL_SESSION` as a gate session's does (spec 119) (#2744)
