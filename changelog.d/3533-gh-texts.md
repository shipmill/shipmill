### Changed

- `shipmill gh` runs a create, comment, edit, label, close or reopen as one operation, its `gh api` form held to the same rules. An edit of a question comment is refused and names `decision ask` (#3310). An issue whose newest verdict is wont-fix or postponed closes only as not planned or as a duplicate (#3229). An edit can't drop or change a pair an operation owns (#3316). A `gh api` write that names a state or a label in a file or in its query, or a repo by its numeric id, is refused
