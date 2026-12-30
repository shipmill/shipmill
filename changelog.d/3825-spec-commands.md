### Breaking

- The commands of `shipmill script specs` are now under `shipmill spec`, beside `open` and `adopt`: `spec new`, `spec check`, `spec find`, `spec criteria`, `spec coverage`, `spec contradictions`, `spec split` and `spec same-approval`. Arguments, output and exit codes are the same, save the command's name in the JSON. `shipmill script specs <verb>` and `shipmill specs <verb>` exit 2, write nothing and name the new command. Change them wherever you call them, such as in a CI workflow, in the same commit that moves its shipmill version (#3825)
