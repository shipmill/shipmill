### Added

- `shipmill decision ask` posts a needs-decision question (or files it as a new issue with `--new`), `shipmill decision decide` a decided comment with its `decided` label, and `shipmill triage verdict` an implement verdict or a proposed plan with its `Files:` line, each with `--json` and coded refusals checked before any write; `shipmill gh` refuses these records written by hand (`QUESTION_BY_OPERATION`, `DECIDED_BY_OPERATION`, `VERDICT_BY_OPERATION`) and every relay header by hand, a veto's included (#2731)
