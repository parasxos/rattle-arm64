# Check your project in GitHub Actions

Commit this as `.github/workflows/mac.yml` in your own repository.
Set the project path to a trusted executable `.crates` file or a single
`.rt` file with tests. The default runner is GitHub's `macos-26`.

```yaml
name: Check Rattle on Mac
on:
  push:
    branches: [main]
  workflow_dispatch:
    inputs:
      version:
        description: Mac kit
        type: choice
        default: '0.4.3'
        options: ['0.4.3', '0.4.2']
permissions:
  contents: read
jobs:
  mac:
    uses: parasxos/rattle-arm64/.github/workflows/rattle-mac-project.yml@89f59d013561b1a609d220e1f93e669927bb80f6
    with:
      project: app.crates
      version: ${{ inputs.version || '0.4.3' }}
```

The [workflow](../.github/workflows/rattle-mac-project.yml) pins the setup
action, both Homebrew formulas and the [reporter](report.py). A push in
this example selects 0.4.3. Omitting the version input when calling the
workflow keeps 0.4.2. The job checks the bundled
hello program before running two independent commands on your project.

```sh
rattle-mac ./app.crates --prove -o "$(mktemp -d)/app"
rattle-mac test ./app.crates
```

A checked build gives a verdict on program MIR. It does not prove a running
Mac executable. The separate test program runs without proofs and tests
the last crate in the manifest. A failed phase or no active tests fails
the job. Open the file annotation for the local command. Diagnostics use
the compiler's file and line where available. Failed tests point to a
unique declaration in the matching crate root. If no line can be identified,
the annotation points to the project file.

Download `rattle-mac-junit` from the run summary for the checked build and
individual tests. GitHub keeps it for seven days. A job that never gets a
runner or stops during installation produces no project test results.

## Try an upgrade on one revision

For a manual run, choose the kit in the Actions tab. On an unchanged
branch, start with 0.4.2, then select 0.4.3 and finally 0.4.2 again.
Wait for each run to finish. Use a fresh runner for each version.
Check the commit on all three runs before comparing the JUnit reports.
The following commands dispatch the same workflow from your checkout.
Run one line at a time.

```sh
gh workflow run mac.yml --ref main -f version=0.4.2
gh workflow run mac.yml --ref main -f version=0.4.3
gh workflow run mac.yml --ref main -f version=0.4.2
```

Compare the listed test names and failures on the same sources.
Both versions test the last crate by default. In 0.4.3, `--workspace`
requests tests from every member. The workflow leaves it off.

## Use a dedicated Mac when hosted jobs cannot start

Register a dedicated Apple Silicon runner with labels `self-hosted`, `macOS`,
`ARM64` and `rattle-mac`. Use macOS 26 or newer, Homebrew and Xcode Command
Line Tools. Start from a clean runner with no competing tap or kit. Restrict
the runner group to trusted repositories and workflows. Add
`self_hosted: true` beside `project` under `with` and dispatch the workflow
on your protected default branch. The opt-in accepts only pushes and
manual runs on that branch. Other events fail on a hosted machine before
checkout. Never use a persistent Mac for untrusted code.

Run `python3 -B setup-rattle/test_report.py` from this repository to check
the reporter offline. The replay tests cover diagnostics and JUnit output.
A GitHub runner is needed to exercise scheduling and artifact upload.

## Check a release candidate

In the example above, set `release_check: true` next to `project`.
This job publishes no release. Budget up to five hours. The setup step checks the kit's
bundled example as usual. The project step uses `RATTLE_PROOF_CACHE=off`
with `--prove`, including for library dependencies. A reported proof cache
hit fails the check. The separate runtime tests still run without proofs.

The job also requires the existing empty-prelude control to reject a
function promising zero and returning eight. A missing compiler, unrelated
error or output executable fails that control.

Open the `rattle-mac-release-check` artifact for JUnit and
`rattle-receipt.json`. The receipt names the checkout revision and records
SHA256 digests of the entry file, compiler and JUnit report. A successful
checked build adds the executable digest. The entry digest covers just the
named file. Use the checkout revision to recover the rest of the sources.
The receipt identifies proof limits and JUnit explains failures and ignored
tests. Neither file establishes execution correctness on macOS. A timeout,
cancelled job or invalid project may leave no report.

Run `python3.13 -B setup-rattle/test_release_check.py` for fixture tests of
the receipt. [The cache tests](test_cache.py) also remove and alter records
using the driver's own validation code.

[Check Mac consumers](../.github/workflows/mac-consumers.yml) calls this job
on a [core example](smoke/main.rt) with one active test. It also builds
the standalone Swift package and transfers an example wheel and its test
to a fresh runner. The recipient checks both file digests and installs the
wheel offline without checking out the repository or installing Rattle.
Run the workflow manually to repeat those checks.

## Review a local run

On 1 January 2027 the installed 0.4.2 compiler ran the release job's
project step on macOS 27.3 with proof reuse disabled. The
[receipt](records/core-0.4.2/rattle-receipt.json) binds the
[JUnit report](records/core-0.4.2/rattle-junit.xml) to the
[checkout](https://github.com/parasxos/rattle-arm64/tree/9e9233e9d26cae09a0054e37d758b64332b64352/setup-rattle/smoke).
All three checks passed. The false contract promised zero and returned
eight. The compiler rejected it without leaving an executable.

The program check ends at MIR. The runtime test is a separate build
without proofs. The core library excludes `any-outline-unproved`,
`mem-unproved`, `object-unproved` and `slice-disjoint-unproved` from its
checked inputs. The control uses a minimal prelude to isolate the expected
proof failure. These files came from the local run. A hosted run uploads
its own files through the workflow above.

Run the same step from the checkout with the installed 0.4.2 kit and
compare the JUnit digest with the new receipt. Before running any checks,
the local script verifies the source revision and the SHA256 digests of
the launcher, hosted build driver, compiler and test runner. It records
those values in the receipt. A different kit stops before the first build.

```sh
kit="$(brew --prefix rattle-arm64)/libexec"
out="$(mktemp -d)"
GITHUB_SHA="$(git rev-parse HEAD)" RATTLE_PROOF_CACHE=off \
  RATTLE_MACOS_MIN=26.0 MACOSX_DEPLOYMENT_TARGET=26.0 \
  "$kit/tools/python3" -IB setup-rattle/release_check.py \
  --kit "$kit" --dest "$out" -- setup-rattle/smoke/app.crates
shasum -a 256 "$out/rattle-junit.xml"
cat "$out/rattle-receipt.json"
```
