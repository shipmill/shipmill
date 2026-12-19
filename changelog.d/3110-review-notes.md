### Fixed

- `shipmill link` and `shipmill unlink` pass chains.py the App's `--bot-login` where the checkout sets `[agents] app_id`, so only the App's own records of a wait count (D-62); `chains.py link --json` prints its `FAILED` object again when a comment page cursor doesn't advance; the gate's waits-on read stops at the newest comments when they hold the pair; and the pool reads 10 comments per issue up front again, paging only a longer thread back (#3110)
