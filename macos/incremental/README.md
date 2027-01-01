# Keep one native function across edits

This experimental driver takes the [checked LLVM route](../mir/checked.py).
It builds one named leaf as a separate arm64 Mach-O object and keeps that
object in a private directory. The regular Mac commands are unchanged.

Use Apple Silicon, Python 3.11+, Node 20+, Xcode with the macOS 26 SDK or
newer, and a trusted kit with matching proof records. Run from the repository
root with a new output directory.

```sh
export RATTLE_KIT="$(brew --prefix rattle-arm64)/libexec"
out=$(mktemp -d)
cp -R macos/incremental/example "$out/project"
python3 -B macos/incremental/build.py "$out/project/app.crates" \
  --function apply_mask --cache "$out/objects" -o "$out/first"
sed -i '' 's/x \^ 1/x ^ 2/' "$out/project/main.rt"
python3 -B macos/incremental/build.py "$out/project/app.crates" \
  --function apply_mask --cache "$out/objects" -o "$out/second"
```

Look for `"reused": true` on the second build. The two programs exit with
44 and 47. For repeated edits, add `--session` to the first command and enter
a fresh output path on each line after saving an edit. EOF ends the session.
A build error stops it. A session remembers the compiler digest while the
installed file stays the same. A new process hashes the compiler again.

## What gets repeated

The ordinary checker runs the entry crate's theorem and program verdict
on every build. The existing proof cache can supply logic and dependency
records. A missing library record stops the build. The theorem covers MIR.
LLVM, object reuse, linking and the executable are outside it.

The verdict's bytes go directly to the existing whole program MIR reader and
LLVM emitter. The selected function must be reachable in the entry crate,
have a plain path and an integer LLVM signature, and refer to no other symbol.
The driver replaces its definition with a declaration in the rest of the IR.
That rest, the C runtime and the final link run every time. Splitting also
prevents inlining across this boundary.

The object key covers the exact isolated IR, including its target, name,
specialization number, signature and body, Apple's clang path and digest,
arguments and fixed environment. A constant folded into the function changes
its key. A change to a proof alone still needs a fresh verdict. Use only a
trusted toolchain and private cache. A checksum catches damaged records.
Someone able to replace a record can replace that checksum too.

## A measured edit

Run `python3 -B macos/incremental/test.py`. On macOS 27.3, Homebrew 0.4.2
and Apple clang 21, changing private `adjust` reused `apply_mask`. Changing
`MASK` outside its body forced a different object and the program exited
with 46. In both cases the executable matched a fresh build with an empty
object store byte for byte. A false postcondition stopped before native
compilation. The test also rejects a non-leaf and a truncated record.

Six paired runs alternated the order of empty and populated object stores on
the same edited IR in one Python process. Median time from IR to executable
was 123.6 ms empty and 106.2 ms populated, saving 17.4 ms. This comparison
uses the same split build on both sides. The checked edit spent another
11.9 seconds in proof work. These measurements establish no speed advantage
over the ordinary unsplit driver.
