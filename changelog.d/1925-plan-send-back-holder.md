### Fixed

- `shipmill status --item` of a goal plan the maintainer sent back with an edit, newer than its last revision, names product intake as the holder (`waits on product intake to revise it`), from a `#N PLAN_ANSWERED answer=edit` part of the watch's `--item` PLAN_STATE row; once intake posts the revision it names the maintainer again. Before, it read the generic plan row, so the maintainer's edit looked uncounted (#1925)
