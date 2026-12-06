### Fixed

- In assisted mode (`[agents] author = "decider"`), `shipmill gh pr merge` written as a person now always names the decider in a `Co-authored-by` trailer, whoever opened the pull request, since GitHub makes a squash merge's author the pull request's opener, and names the App's bot only when the App did not open it, so a merge of the App's pull request no longer credits the App as co-author of its own commit and a pull request its decider opened no longer merges with no decider (#2077)
