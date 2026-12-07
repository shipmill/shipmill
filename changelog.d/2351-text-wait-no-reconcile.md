### Changed

- Spec 126: the `text-wait` label is written and removed only with the link change itself (`shipmill link`, `unlink`, `--migrate`), never by the sweep's reconcile; a hand edit of a body leaves it stale, a stated limit; D-149 supersedes D-148 (#2351)
