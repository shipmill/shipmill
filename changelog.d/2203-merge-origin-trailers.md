### Changed

- With `[agents] app_id` set, `shipmill gh pr merge --squash` or `--merge` writes the pull request's `Shipmill-Session` and `Shipmill-Origin` into the merge commit's trailer block, after any `Co-authored-by` credit, with or without `[agents] author` or `credit`: the pair its body carries, else `hand` for a person's pull request with no agent marker and `unknown` for any other, said on stderr and never refused; the merge API's `PUT` through shipmill gh is refused whenever `app_id` is set, naming `shipmill gh pr merge <n> --<method>` (spec 119) (#2203)
