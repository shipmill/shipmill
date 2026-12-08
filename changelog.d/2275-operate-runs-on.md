### Added

- `operate.yml` takes a `runs-on` input, a runner label or a JSON list of labels (default `ubuntu-latest`), and `shipmill init --operate --runs-on <runner>` writes it into the operate caller, so a repo with only self-hosted runners can run shipmill operate; without `--runs-on` the caller is unchanged (#2275)
