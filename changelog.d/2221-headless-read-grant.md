### Changed

- A headless gate session may now read, never write, the installed shipmill plugin's files and the gates' checkouts and their worktrees without a prompt: `HEADLESS_TOOLS` gains `Read(~/.claude/plugins/cache/shipmill/**)` and `Read(~/.local/share/shipmill/gates/**)`, which let the Read tool and the shell's reads (`ls`, `sed -n`, `grep`, `git -C <worktree>`) through, as a real `claude -p` probe showed (#2221)
