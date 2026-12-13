### Fixed

- An opportunity the maintainer answered "keep it open until ..." no longer reads as waiting on their accept or decline: a `Kept open until: <condition>` line in its newest trusted triage comment makes `shipmill status --item` and `shipmill queue` read it as waiting until that condition, off the maintainer's lists, until its body is edited after that comment (product intake grouping a request into it), which brings it back (#2266)
