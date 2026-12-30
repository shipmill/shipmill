### Changed

- A self-found issue (spec 165) is accepted with `shipmill decision note <n> --by <login> --accept`, and a `+1` on its body no longer counts. The note can be recorded from a session, the gate reads it as it reads any new comment, instead of on a later sweep, a later note without `--accept` takes it back, and the flag is refused in a session the gate started. In a repository with `[agents] self_found_held_since`, record the acceptance of each open issue you accepted with a `+1`, or it reads held again. No read asks for those reactions any more (#3922)
