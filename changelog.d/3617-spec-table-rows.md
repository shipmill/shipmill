### Fixed

- A spec pull request's answer stays standing when another merged pull request adds a row to a table of that spec the answered edit didn't touch: each table row now compares as a block of its own, as a list item does, so only a change to the same row asks again (#3617)
