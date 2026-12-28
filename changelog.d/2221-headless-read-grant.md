### Changed

- A headless gate session may now read the installed shipmill plugin's files (`Read(~/.claude/plugins/cache/shipmill/**)` in `HEADLESS_TOOLS`), with the Read tool or a shell read, and a launch in the gate's checkout under `~/.local/share/shipmill/gates/<owner>/<repo>` adds a read of that one checkout, so a session in its own worktree can run `git -C` on it; neither grant writes anything, and no gate's session reads another gate's checkout (#2221)
