### Changed

- `items show --fresh` serves the triage rules' repo reads (decided pull requests, tags, compares, file history) and the host's and the App's logins while kept within the hour, as D-196 bounded them, instead of reading them again on every call (D-216, #3175)
