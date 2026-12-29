### Fixed

- Merge gate: a person's Request changes now withdraws that person's own earlier approval, so the pull request needs
  a review again. Before, the approval still counted, and only GitHub's branch protection could hold the merge. A
  new approval counts again; a comment, or another person's review, withdraws nothing, and the App's review record
  counts as before (#3807)
