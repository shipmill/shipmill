### Fixed

- `shipmill unlink` posts the comment that takes the hold up before it reads whether `text-wait` comes off, so a failed read of a listed blocker through its product token no longer leaves the unlink without its comment (#2605)
