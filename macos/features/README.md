# Feature checks in both backends

[features.py](features.py) compiles nine programs with Rattle's baseline
generator and with its optimizer, runs them natively on a Mac and compares each
answer with rustc's. It also gives both modes 14 programs that Rattle has to
refuse, and compares the reasons with recorded ones. All builds are
**unproved**.

wcygan/rattle has [native checks](https://github.com/xymoxy/rattle/blob/35ec6e7190974e0bff0e7839f638e1b4d9e02a2b/rattle/bootstrap/macos/check_native.py)
of the same areas in two modes. These programs were written without its sources,
so an agreement is no copy of its answers.

Run from the repository root on Apple Silicon with Python 3.11 or later, the
Xcode command line tools and rustc. Use a trusted native [hosted
compiler](../hosted/ARCHIVE.md) with the library sources from the same
installation, and a new output file. With the Homebrew package that is

```sh
kit="$(brew --prefix rattle-arm64)/libexec"
python3 -B macos/features/test_features.py
python3 -B macos/features/features.py "$kit/bin/rattle-host" \
  --library "$kit/share/rattle/library" -o "$PWD/features.json"
```

The test needs no Rattle compiler. It checks the programs and the recorded run
with rustc alone.
