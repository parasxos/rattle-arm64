# Check zlib streams on Apple Silicon

This check builds [the zlib example](../../rattle/examples/zlib/README.md)
as native Mac programs, and tests that they exchange data with zlib 1.4 at
every level that each supports. It is a finite test. **No proof covers a Mac
executable.**

```sh
curl -LO https://github.com/madler/zlib/releases/download/v1.4/zlib-1.4.tar.gz
python3 -B macos/compression/build.py /path/to/rattle-host "$PWD/zlib-programs"
python3 -B macos/compression/check.py --zlib zlib-1.4.tar.gz \
  --compress zlib-programs/compress --decompress zlib-programs/decompress \
  --reference zlib-programs/reference
```

You need Apple Silicon, Python 3.9 or later, Xcode command line tools, and a
trusted hosted compiler that takes `--target aarch64-macos`, such as
`rattle-host` from the [developer package](../package/dev/README.md).
`--mode` chooses O3 for the whole program, which is the default, the `quick`
generator or the `baseline` one.
