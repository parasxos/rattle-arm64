# Compare two Mac compiler builds

Keep the released 0.4.2 host. Both compilers produced identical guest
images in each comparison and agreed on the verdicts. The timing sample
is too small and the Mac too busy to establish a reliable speedup.

[Observed medians](result.json) in seconds on an M2 Max, macOS 27.3,
1 January 2027. CPU time is user plus system time for the child process.

| Workload | Pairs | Release elapsed | Tuned elapsed | Release CPU | Tuned CPU |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1,024 functions | 4 | 0.798 | 0.319 | 0.526 | 0.216 |
| Compressor | 2 | 85.273 | 17.925 | 52.705 | 13.025 |

The one minute load average was 196.43 at the start and 208.03 at the
end. The two measured compressor runs on the candidate took 23.74 and
12.11 seconds. The paired release runs took 91.51 and 79.04 seconds.
Other jobs ran concurrently. Power and thermal state were uncontrolled.
The JSON includes each sample in order, warmups as pair zero, medians,
median absolute deviations, file hashes and the three load averages.

## What changed

The reference is the installed 0.4.2 `rattle-host`. The [delivery
record](../../../community/mac-reproduction/0.4.2-delivery.json) pins
the installed binaries and the second compiler generation for commit
`5682cfff3f6e0c4182c35f7bc048be98712c1c17`.

The [candidate](candidate.json) keeps that generation's interfaces and
193 of its 223 objects. Quick rebuilt the seven library crates and the
23 compiler crates needed by resolution, type checking and borrow
checking. Quick reported 509 uses of the baseline generator, including
500 vector operations, eight intrinsics and one type size or layout
limit. These are counts of messages, which can include specializations.
The vendored Rust bridge uses the release recipe plus
`-Ctarget-cpu=native`. These changes were measured together.

The linker checked unchanged imports, writer source, guest ranges,
dynamic libraries, ad hoc signature and CLI help. The resulting private
executable is 154,629,392 bytes. The release is 144,256,256 bytes.
This is a compiler experiment. It does not qualify the CPU specific
build for distribution to other Macs.

## What was checked

The [program](verdict.py) chains 1,024 total functions with the same
return contract as the [constant example](../../proofs/constant/main.rt).
Each host proved the application, accepted its own theorem through the
MIR and baseline verdicts, produced the same MIR and complete guest ELF,
and passed that image to the installed `rattle-native --checked`. The
signed programs were identical. Both exited 42 with no output. Both
hosts rejected a separate function returning 43 under a promise of 42,
with a return clause failure and no theorem.

These checks were untimed. The release used the packaged logic records
and five threads. The candidate checked all 42 logic libraries from
source with two threads. The intermediate theorem files differ, including
the `wrote` digest for `Rattle.app.crate.link`. Each file carries 51
kernel stamps with its own host digest. The seals differ. All 51
module, source, content and export headers match. The check compares
these fields as well as the verdicts and their outputs. This does not
establish that caches are interchangeable, verify the compiler or
prove the signed Mac application.

## What was timed

Each process ran `build --unproved --baseline` with two threads. This
measures compilation through guest ELF output, including process startup.
It excludes proof checking, Mac linking and execution. Both hosts used
the same input paths and flags. The repeated chain build uses the same
source as the proof check. Its unproved ELF differs from the verdict
ELF. Images are compared across hosts within each mode.

The second build uses the release [compressor recipe](../../compression/build.py)
with the ELF target, including 12 application crates and seven library
crates. There are 147,260 lines in 856 Rattle files under those source
roots, counting any files skipped by these entry points. No theorem was
requested for this project.

One warmup per host precedes four measured pairs for the chain and
two for the compressor. Each order gets equal weight. The harness
requires identical digests for the complete ELF and guest text
on every pass, including the warmups. It links the final
image of each set. The chain must exit 42 silently. Python's zlib must
recover 8,192 input bytes from the compressor output.

The original screen required a median time reduction of at least 5%
and three wins in four pairs on both projects. With the Mac still
under heavy load, we capped the compressor run at two measured pairs.
We stopped the original driver after it had compared and logged the
last guest, preserving that image for the execution check. The report
uses those logs and the saved images. The [driver](measure.py) now
applies that cap directly.

## Repeat from a trusted complete rebuild

Start at the repository root on Apple Silicon with the [frozen 0.4.2
rebuild](../../../community/mac-reproduction/REBUILD.md), the matching
installed kit with packaged proofs, and the same tool versions.
Python 3.11.2 ran the checks and timings here. The scripts use the
frozen source, tool copy, vendor tree, generation and source overlay in
place. All outputs go in a new private directory.
Absolute paths affect Rust source stamps. Different directories can
produce different host hashes.

```sh
set -e
frozen=/private/tmp/rattle-0.4.2-rebuild
kit=/opt/homebrew/opt/rattle-arm64/libexec
bench=macos/bench/host-opt
work=$(mktemp -d)
export TMPDIR="$work"
python=$(command -v python3)
export PATH="/opt/homebrew/opt/rust/bin:/opt/homebrew/opt/python@3.15/bin:$PATH"
python3.15 -B "$bench/bridge.py" "$frozen" "$work/bridge" >"$work/bridge.log" 2>&1
python3.15 -B "$bench/quick.py" "$frozen" "$work/quick" >"$work/quick.log" 2>&1
python3.15 -B "$bench/quick.py" "$frozen" "$work/quick" --front >"$work/front.log" 2>&1
python3.15 -B "$bench/link.py" "$frozen" "$work" >"$work/link.json"
"$python" -B "$bench/verdict.py" "$kit" "$kit/bin/rattle-host" "$work/release"
"$python" -B "$bench/verdict.py" "$kit" "$work/candidate/rattle" "$work/tuned"
"$python" -B "$bench/measure.py" "$frozen" "$kit" "$work" >"$work/result.json"
```
