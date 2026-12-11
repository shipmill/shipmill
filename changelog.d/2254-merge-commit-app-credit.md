### Fixed

- Assisted mode's `shipmill gh pr merge` names the App's bot in a `Co-authored-by` trailer whenever it merges with a merge commit (`--merge`, or a stack's base), whoever opened the pull request, since GitHub makes the person merging that commit's author; a squash of a pull request the App opened still names it nowhere, as the App is its author (D-170) (#2254)
