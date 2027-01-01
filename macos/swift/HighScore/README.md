# High Score

Which score should the game keep? SwiftUI passes two scores to a Rattle
helper and displays the higher one. Change either score to try a tie.

## Run on a Mac

Copy this directory alone to an Apple Silicon Mac with macOS 26 or
newer, Homebrew and Xcode with Swift 6. Install the Rattle kit (tested
with 0.4.2).

```sh
brew install parasxos/tap/rattle-arm64
open Package.swift
```

In Xcode, choose **HighScore** and **My Mac**, then Run. If prompted,
review the local CheckGuest plugin. The initial result should be **17**.
Increase **Previous best** past 17 and the result should follow it.

For a terminal check without a window, run this from the same directory.
The plugin uses `/opt/homebrew/bin/rattle-mac` by default. For another
installation set `RATTLE_MAC` to the absolute path before building.

```sh
swift run -j 2 HighScore --check
```

```text
12 17 -> 17
8 8 -> 8
4294967295 0 -> 4294967295
```

The [standalone build on macOS 26.7.3](https://github.com/parasxos/rattle-arm64/actions/runs/53165026148/job/164633988752)
copied this folder to a temporary directory and matched all three scores.

## Try a compiler error

In [Guest/score.rt](Guest/score.rt) change `else { before }` to
`else { missing_score }` and build again. Look for this diagnostic
in the build log.

```text
Guest/score.rt:6:44: error: nothing named `missing_score` is in scope
```

Undo the edit to build again.

## What Rattle checks

The build plugin runs `rattle-mac --prove` and requires a successful
program MIR check before it bundles the executable. The contract on
`high_score` says the result equals the maximum for every pair of
unsigned 32-bit scores. The Swift app calls the helper as a process.
The argument parsing and printing in the unconfined entry point, SwiftUI
and the native executable are outside that contract.
