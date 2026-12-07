### Changed

- A headless gate session may now read, never write, the installed shipmill plugin's files and its own gate's checkout and worktrees without a prompt: `HEADLESS_TOOLS` gains `Read(~/.claude/plugins/cache/shipmill/**)`, and each launch adds `Read(~/.local/share/shipmill/gates/<owner>/<repo>/**)` for the gate's own repo alone, never another repo's gate, which let the Read tool and the shell's reads (`ls`, `sed -n`, `grep`, `git -C <worktree>`) through, as a real `claude -p` probe showed (#2221)
