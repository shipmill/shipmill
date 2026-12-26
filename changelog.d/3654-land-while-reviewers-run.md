### Fixed

- A headless landing session lands the pull requests that are ready while its reviewers run, and records each review when it returns: github-pr-triage launches the reviewers in the background and keeps the turn open until the last one reports, where it waited for the slowest one before it did anything else (#3654)
