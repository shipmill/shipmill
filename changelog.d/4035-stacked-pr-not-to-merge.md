### Fixed

- Under `land = "propose"`, a `shipmill-ready` pull request based on another open pull request's branch is no longer given to the maintainer to merge: the watch, `status` and `items show` say it waits on that pull request, whose `frees` counts it, and give it back once it is retargeted to the default branch. A pull request into a branch no open pull request has as its head, such as a release branch, stays the maintainer's, and its `status` step names the branch it merges into (#4035)
