### Changed

- `shipmill gh pr create`, and the `gh api` calls that open a pull request, exit 2 with `PULL_REQUEST_BY_OPERATION` in every mode, App or host, before any token or read and whatever the body holds. Open one with `shipmill pr open`, a spec's with `shipmill spec open`, and a revert with `shipmill revert open`: they check the plan and write the origin lines, which `shipmill gh` no longer reads from a new pull request's body (S-156-8, S-171-42, #2869, #2800, #3597)
