### Added

- `shipmill progress <n>` writes an item's one status comment, and `shipmill wait <n> --on <owner/repo#M>` links an issue or pull request to the item it waits on and posts the waits-on hold (`--turn` for a pull request's merge-order wait), each with `--json` and coded refusals; `shipmill link --json` and `chains.py link|unlink --json` give a link's refusal its code, and `shipmill gh` refuses a hand-written waits-on marker with `WAIT_BY_OPERATION` (#2730)
