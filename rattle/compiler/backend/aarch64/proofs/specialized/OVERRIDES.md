# What differs from `passes/quick-specialize/executable`

- `lemmas/{Linking,Theorem}.antt`: hand on that the program is plain.
- `specs/Driver.antt`: adds `ArePlainVersions`, what the walk (`aarch64/plain`) shows of the versions, and `AreBuiltFast` carries
  that the specialized program is plain where the source is.
- `lemmas/Items/Theorem.antt`: derives that from `ArePlainVersions`.
- `specs/Driver.antt`, `lemmas/Items/Holding.antt`: name `HoldsProgram` where AArch64 has it.
