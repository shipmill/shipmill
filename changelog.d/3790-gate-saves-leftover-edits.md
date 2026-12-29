### Fixed

- The gate no longer stops on every tick when an ended session left a tracked file changed in the gate's own checkout: with no session running, the tick saves the changes under the worktree's git dir (`shipmill-displaced/<UTC stamp>-edits/`), checks the copy, restores the files, says where the copy is and goes on. `shipmill status` and `shipmill factory` name each copy until you delete it. A person's main working tree is never touched, and when the changes can't be saved whole the tick stops as before (#3790)
