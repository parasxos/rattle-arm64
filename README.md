# Hosted compiler resources for Rattle on Apple Silicon

Use Homebrew on macOS 26 or newer. The recipe combines these files with the [base kit](https://github.com/parasxos/rattle-arm64/tree/413d91d2cd668ee17446b78d2d7be0aca1e7ccfa).

```sh
brew install parasxos/tap/rattle-arm64
rattle --help
rattle-mac hello.rt --quick -o hello --run
```

[Build sources and proof limits](https://github.com/parasxos/rattle-arm64/tree/b9de7631547dfc1bd503511701df30f684f8c814/macos/package/dev/host)

This experimental kit is ad hoc signed, without notarization. Trust the sources and run local code only. The native backend and executables remain unproved. See the [acceptance ledger](https://github.com/parasxos/rattle-arm64/blob/main/macos/evidence.tsv) for checked configurations.

The four xz archive parts are in alphabetical order. Homebrew checks each part and the reassembled archive. Its SHA256 is `e863ed2e134082201cedd34afbf2f37982ce35cc2dc483ae134a1ad412c6fcfe`.
