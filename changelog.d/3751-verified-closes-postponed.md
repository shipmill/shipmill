### Fixed

- `shipmill gh issue close <n> --reason completed` closes a postponed issue found built after all once the App's verified comment (`shipmill marker render verified`) follows its postpone verdict, instead of refusing it so that built work could only close as not planned; a won't fix stays refused, and the postponed refusal names the way out (#3751)
