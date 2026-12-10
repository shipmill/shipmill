### Added

- `shipmill doctor` has a `labels` block driven by the label registry: it warns about each label the registry wants under the repository's config that the repository lacks, with the command that creates it in the registry's color and description; about a label still described as a released shipmill once described it, with the edit command; and about open issues and pull requests carrying a deprecated label, naming its spec and up to ten of them (spec 128) (#2442)
