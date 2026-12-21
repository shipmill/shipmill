"""v2's forge (spec 166 section 8): GitHub's reads and the one call path every gh call takes,
`forge.call`, lifted from `GitHubReads`, `item_list`, `item_facts`, `github_budget` and
`scripts/gh_call.py` in 4.0's eighth to tenth pull requests. It imports `domain`, `policy` and
itself, never `ops` and never `store`"""
