### Changed

- The merge gate holds a pull request whose issue's question has only a relay its marker refuses: that relay is no answer, as every other reader reads it (D-228, #3516)

### Fixed

- The merge gate no longer prints an ask the maintainer answered at a head that conflicts with its base, and an answer that approved a spec counts at a later head with the same spec though the ask also says the spec's work is, or isn't, accepted (#3152)
- `shipmill script specs same-approval` and the merge gate leave out a spec's Issues and Verification sections, which are filled in after the approval, so a stacked spec isn't asked again when its base lands them; a heading or a criterion's line added there still asks, and so do an empty section added and a section moved, which read as format (#2967)
- A decision a spec's pull request claimed reads as the same one once main lands it under another number with the same title and fields, so the spec isn't asked again (#3143)
