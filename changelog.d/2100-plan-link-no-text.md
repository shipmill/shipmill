### Fixed

- Goal plans: `shipmill link` (`chains.py link`) on a goal plan, labelled `goal-plan` or opening with the plan marker, writes the relation alone and keeps its accepted body, a refused relation exiting 2; triage reads no `HOLD_UNLINKED` on a plan; a plan edited after its accept counts its answer date from that edit, so it no longer reads overdue at once and stops the product's project starts; and `shipmill status --item` on a plan names `edited after accept` and its answer date beside triage's conditions (#2100)
