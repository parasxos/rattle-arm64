# Apple Silicon compiler preview

Experimental unproved baseline compiler built from [this source revision](https://github.com/parasxos/rattle-arm64/tree/7114c55084afe0d55b4663c2658c347ab14217e5).
This preview targets macOS 15 or newer on arm64. The compiler uses an ad hoc signature and links only to libSystem. Includes a prebuilt standard library and 496 notice files. No Linux host, Rust proof engine, proof claims or dependency on another Rattle fork.

Archive SHA256 `df18ff3dc0d7f6955b69a3e5575687ed9b8aba30f7956644276fc2d463d22db5`. Compiler SHA256 `d8d3b99e57d68dfc7e26cb4341884c21485ef5c8a52469bc277e5a31f72e640b`.

[Build procedure](https://github.com/parasxos/rattle-arm64/blob/7114c55084afe0d55b4663c2658c347ab14217e5/macos/rebuild/SEED.md). The compiler was rebuilt from all 81 bootstrap crates on Apple Silicon. The Mac link used LLD and the 15.0 deployment target. Use an independently verified archive digest before installation. This preview is undergoing compatibility testing.
