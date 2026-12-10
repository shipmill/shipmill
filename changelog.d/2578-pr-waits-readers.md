### Changed

- The gate's change check reads when each item an open pull request's Depends on line names, or an idle hand waits on, closed (its `closedAt`, a merged pull request's merge time) in the same query per 100 items as its `updatedAt`, and refuses a closed item GitHub answers without one; tests prove a pull request waiting on an open pull request reads `WAITS_ON` in PRS_PARKED and `waits on <owner/repo>#N (open)` in `shipmill status --item` until that pull request merges or closes (#2578)
