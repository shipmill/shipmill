### Changed

- The merge gate reads `docs/product.md` by the rule of `shipmill product check`: a direction it refuses on the default branch, a missing section among them, stops the gate with each break named by its file and line, and the maintainer merges the fix by hand (#3513)
- The merge gate and `shipmill decide classify` read the sections of `REVIEW.md` as CommonMark (#3513)

### Fixed

- The merge gate says why a `shipmill` command it runs refused, not what uvx wrote on stderr (#3513)
- A fork's approved pull request that the land window holds no longer holds every other pull request into its base, a fork named beside another pull request is judged once, and the fix for a fork's head missing from the checkout fetches that head (#3260)
- `shipmill gh pr merge` adds the queued label only for a land window hold, and refuses `GATE_NO_VERDICT` for a QUEUED it can't explain (#3260)
