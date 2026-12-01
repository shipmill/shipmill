### Changed

- `shipmill status --summary` and `shipmill queue` read product intake faster: `intake_state.py --plans --projects` starts the reads that take no other read's result (the open issues, the opportunities, the direction, the accepted opportunities, the open pull requests, the plan issues, the heads, the open plans) at once, beside each other, and reads them in the order it did, so its rows, its exit code, and a failed read's message are unchanged (#1979)
