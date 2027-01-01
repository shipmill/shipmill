### Fixed

- A pull request labelled `human` and assigned to the maintainer waits on the maintainer in `items show` and the gate's walk, as `status` already said, since `human` counts as `role:maintainer`; both read the label in any case, so `Role:Maintainer` counts there too (#3946)
