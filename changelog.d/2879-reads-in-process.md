### Changed

- The watch reads intake, upstream reports and chains in its own process, starting no child for them, and a read made in process keeps the lines its pool threads write, a failed read's `error:` line among them; intake's in-process run takes only its own thread's output, so the watch's other threads no longer mix into it (#2879)
