### Changed

- In a repo whose `.github/shipmill.toml` has `[agents]`, `shipmill gh` refuses with exit 2, before gh runs, a comment, issue, pull request, or review body whose first line is the needs-decision marker and whose marker lines at the top carry no `<!-- shipmill:zone <id> -->` line naming a known zone id (`zone unknown` passes, D-130); every needs-decision template in the skills now carries its zone line (#1922)
