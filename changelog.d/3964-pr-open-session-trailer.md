### Changed

- `shipmill pr open`, where D-132's session-trailer rule is on (`[agents] app_id` set and the App available to the session), reads the commits the branch carries over its base before any write and refuses with COMMIT_WITHOUT_SESSION a commit of fewer than two parents that names no session on a `Shipmill-Session:` line, listing each one and the `git rebase --exec` command that adds the trailer; merge commits, a branch whose commits all name a session, a person's pull request (`--session none`), and a repo or session where the rule is off open as before (#3964)
