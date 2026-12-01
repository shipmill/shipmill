### Changed

- With `[agents] app_id`, the read commands you run yourself (`shipmill status` in every form, `shipmill queue` without `--fleet`, `shipmill goals report`, and `shipmill product plans`) read GitHub as the App with spec 093's read-only token, passed to their own reads alone and cached with the gate's in `app-token-tick.json`, and say so on stderr: `reads as app <app_id>`, or `reads as host: <why>` when the token can't be minted, with the same report on stdout (#1936)
