# Call Rattle from Python on ARM64 Linux

[Simon Massey](https://github.com/parasxos/rattle-arm64/pull/1) wrote this
Fibonacci library and its Python tests. The library exports one C function,
`uint32_t fib(uint32_t n)`. Try the largest result that fits in 32 bits.

From the repository root, use a [built ARM64 Linux compiler](../../ARM64.md#build-the-compiler-and-run-hello),
its matching source, a C compiler and Python 3.10 or later.

```sh
cd community/fibonacci
sh build.sh
python3 driver.py 47
python3 test_fib.py
```

Expect `2971215073` and three passing tests. The tests compare the shared
library with Python for every index from 0 to 47 and repeat calls in one
process. Try `python3 driver.py 48`. The caller rejects it before loading
the library because the next result, 4807526976, exceeds a 32-bit unsigned
integer. Other C callers must enforce the same limit.

To reuse an existing compiler, set `RATTLE_ROOT` to the matching source
directory containing `library/core`. The script uses `$RATTLE_ROOT/build/rattle`
unless you set `RATTLE` to a different executable. It rebuilds core and
the example in a fresh directory, then writes `build/libfib.so`. Use
`python3 driver.py --library /path/to/libfib.so 10` to try another trusted
build, or set `FIB_LIB` to its absolute path for the tests.

## Check the library on Apple Silicon

The Python example and the Mac program use [the same function](../../rattle/examples/fib_cdylib/src/lib.rt).
Its contract promises the Fibonacci number for an unsigned input up to 47.
With [rattle-mac](../../macos/package/dev/README.md) installed, check
[Simon's proof](../../rattle/examples/fib_cdylib/proofs) from the repository root.

```sh
rattle-mac rattle/examples/fib_cdylib/fib.crates --prove --library
```

The 0.4.3 kit checked the library. Changing the return value for zero to
one in a scratch copy made the theorem check fail. The proof assumes the
input limit. The Python and Mac callers enforce it. The Linux build links
with `--unproved`. The shared object and the callers have no proof.

## Run the same function on Apple Silicon

This [command line example](../../rattle/examples/fib_cdylib/cli/main.rt) adapts
[Simon Massey's CLI](https://github.com/UnboundedViewstampedReplication/rattle-aarch64/blob/c3ca8037c9073c44f5eec579577a3d1b3e2fa44f/examples/fib/main.rt)
from [PR #1](https://github.com/parasxos/rattle-arm64/pull/1).
From the repository root, build and run it with three consecutive inputs.

```sh
out=$(mktemp -d)
rattle-mac community/fibonacci/fib.crates --unproved -o "$out/fib"
"$out/fib" 46
"$out/fib" 47
"$out/fib" 48
```

Expect `Fibonacci(46) = 1836311903` and `Fibonacci(47) = 2971215073`.
For 48 the program prints the allowed range to standard error and exits
with status 2. This build skips proof checking.
