### Fixed

- The item cache pages an issue's sub-issues and blockers past the first 50 and counts its children from GitHub's total, so a parent with more than 50 children keeps its closed ones and `child_count` is right; rows read with the capped read are read again once (#3173)
