### Changed

- Spec 095 (outside failure ends) reads the `no_github` end after the `github_limit` cause and before `disk` and the network's `error`: a headless session whose every GitHub call failed and whose failed GitHub calls read GitHub's rate limit, anywhere in its log, ends `github_limit` and pauses the host, and every other all-failed log ends `no_github`; S-095-1 and S-095-9, and D-136 superseding D-134 (#2262)
