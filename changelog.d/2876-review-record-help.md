### Fixed

- The delivery hook's review-writer rule passes `shipmill review record --help` and `-h`, which only read the help, instead of refusing them without `--writer`; a `-h` after `--` or as `--writer`'s value is still refused (#2876)
