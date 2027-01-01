# A fixed sample of 43 Mac programs

The [peer report](https://github.com/punnerud/rattle-mpe/blob/cca581aab7f892d1eed79e129a4be6d0dd98fdea/rattle/docs/MACOS-PORTS.md#local-runs-of-two-other-ports)
identifies two of its 43 programs by name, `net/options` and `extend_impls`. [Our list](sample.tsv) marks them `named`.
The other 41 are independent choices. Comparing totals with that report
would require knowing the other names and how each program was invoked.

## Which originals ran

All 43 sources, test invocations and expected outputs match
[upstream 3237c1496b](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/tests).
Five `focus` rows cover device numbers, file names, memory limits, ownership
and empty receives. The 36 `hash` rows are the remaining
[common cases](../../arm64-evidence/common/manifest.json) with the lowest
SHA-256 of their UTF-8 id, excluding those five and `library/net/options`.
The Rust dialect source `extend_impls.rs` comes directly from upstream.
The choices were made with the earlier results available.

The table below reuses the [suite records](../suite/results) on one M2 Max
running macOS 27.3. All three builds used the same compiler and library,
identified in [details.json](../suite/results/details.json). A match requires
the declared shell status and every stdout byte in all three attempts.
The sample lists each observed status and stdout digest together. They
agree across modes as sets. A shell status of 132 can also mean SIGILL.
The [suite](../suite/README.md#compiler-fallbacks) records fallback functions
even in optimized builds.

| Generator requested | Matched | Differed | Excluded |
| --- | ---: | ---: | ---: |
| Baseline | 35 | 5 | 3 |
| Quick | 35 | 5 | 3 |
| O3 | 35 | 5 | 3 |

* The multicast send, the number of `/dev/null` and a filename containing
  byte `0xff` differ on Darwin. The earlier runtime also lacked `fchownat`.
  Empty receives passed 2/3 times at baseline, 1/3 at Quick and 2/3 at O3.
  The [later repairs](../mismatches/README.md) keep their own results.
* macOS refused the address space limits on `many_readers`, `reclaimed`
  and `refused`. The table preserves the actual limits and leaves these
  rows out of both outcome counts.

## Fresh checks on 1 January 2027

[run.txt](run.txt) records one run per case and mode with Homebrew 0.4.2
on an M2 Max with macOS 27.3. Baseline and Quick agreed on every status and
stdout byte. The installed driver's unproved path does not offer O3.
Each program got an empty scratch directory as its argument.

| Source | Result in both modes |
| --- | --- |
| Original `extend_impls.rs`, with a one line crates file | Exit 0, matched upstream |
| Original `net/options.rt` | Exit 0, different stdout. The IPv4 multicast test returned false |
| Original `paths/tree.rt` | Exit 1, empty stdout, OS error 84 |
| Darwin variant of `net/options.rt` | Exit 0, the IPv4 operation returned the expected error, Linux number 99 |
| Darwin variant of `paths/tree.rt` | Exit 0, the listing matched with the single byte z in place of `0xff` |

[control.c](control.c) checks the first differing operations independently.
The send from loopback to 239.1.2.3 returned `EADDRNOTAVAIL`. Creating a
file named with byte `0xff` returned `EILSEQ`, and creating z succeeded. [run.py](run.py)
makes both variants in temporary copies. The multicast variant checks the
error from the group function and skips the rest of that group on failure.
Neither variant contributes to the original results.

Other existing Darwin checks compare [file operations](../darwin-files/README.md)
with libSystem, [socket shutdown](../darwin-sockets/README.md) with a C reader,
and [child processes, timers and signals](../darwin-clocks/REFERENCE.md)
with an independent C program. Those results are separate from this sample.

## Repeat

Use a full clone with both recorded trees and Python 3.11 or later.
The first two commands only check records. The last builds ten programs
and a C control on Apple Silicon with Xcode command line tools.

```sh
python3 -B macos/sample/sample.py --check
python3 -B macos/sample/test_sample.py
python3 -B macos/sample/run.py "$(brew --prefix rattle-arm64)/libexec"
```

All Rattle builds here were unproved. No proof was run or credited for
these tests. No other port was installed or run for this sample.
