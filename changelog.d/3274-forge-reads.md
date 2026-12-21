### Changed

- v2's core, build 8 (spec 166): GitHub's reads are `forge/` modules: `GitHubReads` and `GitHubDirection` (`forge.reads`), the list read (`forge.item_list`) and the extraction of an item's facts (`forge.item_facts`), whose `issue_facts` and `pull_facts` drop their unused `marker` parameter; the listing's types are `domain.listing`'s, so `store` imports no old module for them, the old modules import each name back, and no command's output changes (#3274)
