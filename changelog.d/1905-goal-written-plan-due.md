### Fixed

- `intake_state.py --goals` reads a written goal as the agent's (`a plan is due`) only when the same run's plan rows read a PLAN_DUE row for it, `a plan waits: <note>` on a PLAN_WAITS row, and otherwise `no plan is due` with no holder, which `shipmill status --item G-n` explains as owing no plan; before, a goal served by open work read as an agent owing a plan nobody would write (#1905)
