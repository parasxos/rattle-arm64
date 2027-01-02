# Did the Mac print the same thing as Linux?

On 2 January 2027 the Foundation's [0.1.0 Mac package](https://rattlefoundation.org/install/)
ran all three examples unchanged on an M2 Max with macOS 27.3. We used
the authors' expected files as the reference. The maintainer reported
the same outputs on x86 Linux in [issue 794](https://github.com/rattle-foundation/rattle/issues/794).

| Program | Tests passed | Matched stdout, bytes |
| --- | ---: | ---: |
| [utf8_scan](https://github.com/rattle-foundation/rattle/issues/794#issuecomment-8193379805) | 5 | 200 |
| [lease](https://github.com/rattle-foundation/rattle/issues/794#issuecomment-8186082002) with [rattle-time](https://github.com/papaonlegs/rattle-time/tree/f4002b55edc308506e24555db0e0c45f8463d9e7) | 3 | 293 |
| [checkpoint](https://github.com/oxura/rattle/tree/7a06602940692d6346184321b2140e2a7857d333/rattle/examples/checkpoint) | 2 | 60 |

With `KIT` set to the absolute path of the extracted Foundation Mac
package at [c65ee4e](https://github.com/rattle-foundation/rattle/tree/c65ee4e79bbffa41661898e4fb940f5ed2bbbc75),
run from each example directory. Save the expected stdout of
`utf8_scan` as `expected.txt` including the last newline.

```sh
out=$(mktemp)
python3 -IB "$KIT/cargo-rattle" run --compiler "$KIT" > "$out" &&
  cmp expected.txt "$out" &&
  python3 -IB "$KIT/cargo-rattle" test --compiler "$KIT"
```

This [Mac result](https://github.com/rattle-foundation/rattle/issues/794#issuecomment-8313944823)
covers compilation, execution and tests. The Foundation package is
external to our distribution. No proofs were run on the Mac for this comparison.

## Compare two sets of raw captures

The [Foundation maintainer](https://github.com/rattle-foundation/rattle/issues/794#issuecomment-8231674267)
asked to compare the entire output of three programs from the same revisions.
This tool checks recordings. It does not build the programs or check proofs.

On each machine, start with an empty directory. Save the exact commit of the
example including its vendored sources, and the raw stdout of a successful run.
For instance, from a clean checkout containing a built `utf8_scan`:

```sh
mkdir -p captures
./utf8_scan > captures/utf8_scan.tmp &&
  git rev-parse HEAD > captures/utf8_scan.commit &&
  mv captures/utf8_scan.tmp captures/utf8_scan.stdout
```

Repeat for `lease` and `checkpoint` with their own executable paths and source
commits. Stop on any build or run failure and keep stderr separate. Copy the
two directories as `linux` and `mac`. From this repository's root run

```sh
python3 -B community/foundation/compare_stdout.py linux mac
```

The first difference is reported at a zero based byte offset. A missing final
newline counts. Matching files say nothing about how they were produced.
Keep the toolchain versions and build commands with the report.

To test the comparison with synthetic data use
`python3 -B community/foundation/test_compare_stdout.py`.

## More Foundation comparisons

[Retained memory after freeing vectors](heap/retention/) · [Time shuffled frees on ARM64 Linux](heap/README.md) · [Compare the server on ARM64 and x86](server/README.md)
