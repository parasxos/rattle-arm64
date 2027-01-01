# Call a Rattle byte filter from Swift

How many digits are in “4 cats, 12 dogs”? The Swift client gives Rattle
the UTF-8 bytes and a record containing the bounds for ASCII digits.

```swift
import Counters

let digits = RangeFilter(low: 48, high: 57)
let count: UInt32 = count_between(Array("4 cats, 12 dogs".utf8), digits)
```

[The client package](Example/Package.swift) has its own manifest. Its
`Counters` target uses the `RattleUnproved` build tool plugin. SwiftPM
builds the library and generates the Swift declarations. The tests
expect three digits in the string and zero in an empty buffer.

For a standalone SwiftUI app, open [High Score](HighScore/README.md).
It calls a separate Rattle helper with a checked maximum function.

## Try it on Apple Silicon

Use macOS 26 or newer, Swift 6 with the macOS SDK and a kit with
[`rattle-mac staticlib`](../library/README.md). From this repository's
root, when that command is installed, run

```sh
export RATTLE_MAC="$(command -v rattle-mac)"
swift test -j 2 --package-path macos/swift/Example
```

Homebrew 0.4.2 predates `staticlib`. With that kit, stage the current
driver and library tools in a temporary directory instead. This uses
the installed compiler and libraries and leaves Homebrew unchanged.

```sh
base="$(brew --prefix rattle-arm64)/libexec"
preview="$(mktemp -d)"
mkdir -p "$preview/bin" "$preview/share/rattle"
ln -s "$base/bin/rattle-host" "$base/bin/rattle-bootstrap" "$preview/bin/"
ln -s "$base/tools" "$preview/"
ln -s "$base/share/rattle/library" "$preview/share/rattle/"
cp macos/package/dev/rattle-mac "$preview/bin/"
python3 -IB macos/package/dev/live/stage.py . "$preview"
export RATTLE_MAC="$preview/bin/rattle-mac"
swift test -j 2 --package-path macos/swift/Example
```

Run `python3 -IB macos/swift/check.py` with that same environment to
exercise a signature change in a temporary copy. It changes the Rattle
result to `u64`. The old client must fail to assign a `UInt64` to a
`UInt32`. Updating the Swift declaration to `UInt64` must then pass
without cleaning the build. Both widths passed with Swift 6.4.4 on macOS
27.3 using the staged driver and Homebrew 0.4.2 compiler.

## Use the plugin in a local package

Copy `Package.swift` and `Plugins` from this folder into a directory
called `RattleSwift` next to your package. Set its dependency to
`.package(name: "RattleSwift", path: "../RattleSwift")`. Apply the plugin
to one Swift target as shown in the example. Keep at least one Swift
source in the target. Put the manifest `app.crates` and its sources
in a flat `Guest` directory at the root of your package.

The plugin tracks the guest files, driver and generator. Use an absolute
`RATTLE_MAC` path or the default `/opt/homebrew/bin/rattle-mac`. Clean
the Swift build after replacing a compiler behind an unchanged launcher.

## Scope

* Use trusted sources. `staticlib --unproved` gives no proof of the
  program, its native library or the Swift calls. A panic can end the
  host process.
* Each exported C function takes an immutable byte slice, then a flat
  `#[repr(C)]` record by value, and returns an integer. The fields and
  result must be fixed-width integers of 8 to 64 bits. Use simple names
  valid in all three languages. Aliases, macros and nested layouts are
  outside this example.
* The generator reads the [archive builder's C header](../library/build.py).
  A small C adapter reconstructs the record from scalar arguments. Swift
  borrows the array for the duration of the call and provides a valid
  address even for an empty slice.
* SwiftPM copies the ad hoc signed dylib into the target's resource
  bundle. The first call loads it by path and keeps it for the process
  lifetime. The example covers local Mac builds. It does not handle app
  signing or distribution.
