### Changed

- Product intake writes a goal plan's markers (`plan`, `plan-item`, `plan-revised`, `plan-replaced`, `plan-recheck`, `plan-outcome`, `goal-overdue`) as spec 160 pairs printed by `shipmill marker render`, and every plan reader reads them from the pairs alone: a plan's goal, revision and Work ids come from its `plan` pair, a relayed answer from the relay's keys (a send-back is always an edit), a person's answer from its reading when one is recorded, and a filed item from the plan's sub-issues; `PLAN_MALFORMED` is retired, and a legacy plan line counts for nothing (#2960)
