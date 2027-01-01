#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate and check the Quick return obligations in two reduced Rattle crates.

The caller, its clauses, the specializer signature, and the shared answer names
come from this checkout. The fixture models the omitted compiler operations.
It is a check of generated obligations, not a proof of the compiler.
"""
import argparse
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[7]


def fixture(folder, plant):
    manifest = folder / "sample.crates"
    manifest.write_text("specializing specializing/lib.rt std\n"
                        "backend backend/lib.rt std specializing\n")
    specializing = folder / "specializing"
    backend = folder / "backend"
    for d in (specializing, backend):
        (d / "specs").mkdir(parents=True)
        (d / "proofs").mkdir(parents=True)
    (backend / "proofs/Lib.antt").write_text(
        "pub from Rattle.core.specs.Lemmas.Auto use auto as default_tactic\n")
    orig = ROOT / 'rattle/compiler/backend'
    qc = (orig / "build/src/quick.rt").read_text()
    if plant:
        if qc.count("bytes: built.bytes,") != 1:
            raise ValueError("unexpected Quick return")
        qc = qc.replace("bytes: built.bytes,", "bytes: 0,")
    lib = (orig / "build/specializing/src/lib.rt").read_text()
    results = (ROOT / 'rattle/compiler/lemmas/src/Results.antt').read_text()

    # A nontrivial return property makes a change to the bytes fail. The
    # specializer model returns the entry id. Its witness records that equality.
    (specializing / 'specs/Lib.antt').write_text('''from Prim.Native.Nat use ℕ
from RattleGenerated.Prelude use Ok, Err, Result
from std.List use List
from std.Path use ◌≡◌, ◌∙◌

abbrev pub code_of : ℕ → ℕ
code_of n = n

pub record BuildsFast (more : List ℕ) (limits config : ℕ) (old : List ℕ) (main bytes : ℕ) : Type 1 where
  pub emitted : ℕ
  pub same : bytes ≡ emitted
  pub built : emitted ≡ main

abbrev pub BuildsBeside : List ℕ → ℕ → ℕ → List ℕ → ℕ → ℕ → Type 0
BuildsBeside _ _ _ _ main bytes = bytes ≡ main

pub compiled_beside : {more : List ℕ} {limits config : ℕ} {old : List ℕ} {main bytes : ℕ}
    → BuildsFast more limits config old main bytes
    → BuildsBeside more limits config old main bytes
compiled_beside form = form.same ∙ form.built

''' + results[results.index('mod _ {ℓ} {T E : Type 0} where'):results.index('  abbrev pub IfErr :')])

    # Keep build intact, including its delegation to build_with. Replace the
    # internals of build_with after the two postconditions.
    parts = lib[lib.index('pub fn build<'):lib.index('    let offers = if workers.is_empty()')]
    types = "Unit ItemId Hint Definition Policy CompilationConfig RuntimeConfig Pool Optimizing BuildError"
    aliases = ''.join(f'pub type {name} = usize;\n' for name in types.split())
    (specializing / 'lib.rt').write_text('''ghost { from Rattle.specializing.specs use IfOk, code_of, BuildsFast, BuildsBeside };
ghost { from std.List use map };
''' + aliases + '''
#[derive(Drop)]
pub struct Built {
    pub bytes: usize,
    pub unlinked: usize,
    pub fallbacks: Vec<usize>,
}
''' + parts + '''    Ok(Built { bytes: main, unlinked: 0, fallbacks: Vec::new() })
}
''')

    # The goal names, arguments and the projection of the quick proof into
    # the ordinary proof are the compiler's. Only the witness construction differs.
    root = (orig / 'build/specializing/proofs/Answers/Root.antt').read_text()
    (specializing / 'proofs/Lib.antt').write_text('''pub mod Root
pub from Rattle.core.specs.Lemmas.Auto use auto as default_tactic
''')
    (specializing / 'proofs/Root.antt').write_text('''from RattleGenerated.Prelude use ThisTarget
mod Root {𝓁 ≥ 1} ⦃this_target : ThisTarget⦄ where
from Rattle.specializing.specs use compiled_beside
from std.Path use refl
use Rattle.specializing.crate.needs {𝓁} as goal
''' + root[root.index('pub build_with-returns-clause-quick :'):root.index('    let is_library')] + '''    record { emitted = known.args.main; same = refl; built = refl }

''' + root[root.index('pub build_with-returns :'):])

    # The body and all clauses of quick::executable are copied verbatim.
    (backend / 'specs/Lib.antt').write_text('''from Prim.Native.Nat use ℕ
from Rattle.backend.types use Program
from Rattle.specializing.specs use BuildsBeside, code_of
from std.List use List, map

abbrev pub BuildsFrom : List ℕ → Program → ℕ → Type 0
BuildsFrom crates program =
    BuildsBeside program.assembly.now program.limits program.runtime (map code_of crates) program.main
''')
    (backend / 'lib.rt').write_text('''mod quick;
#[derive(Clone, Copy)]
pub struct Program<'a> {
    pub assembly: &'a [usize],
    pub hints: &'a [usize],
    pub main: usize,
    pub limits: usize,
    pub runtime: usize,
}

#[derive(Drop)]
pub struct Built {
    pub bytes: usize,
    pub unlinked: usize,
    pub offered: usize,
    pub optimized: usize,
    pub rewrites: usize,
    pub fallbacks: Vec<usize>,
    pub mir: Vec<u8>,
    pub retries: Vec<usize>,
}
''')
    (backend / 'quick.rt').write_text('''ghost { from Rattle.backend.specs use BuildsFrom };
ghost { from Rattle.specializing.specs use IfOk, code_of, BuildsFast };
ghost { from std.List use [], map };
use crate::{Built, Program};
use specializing::{BuildError, Unit, Policy, Pool, Optimizing as Worker};
fn hints_in(_hints: &[usize]) -> Vec<(usize, usize)> { Vec::new() }

''' + qc[qc.index('pub(crate) fn executable<'):qc.index('fn hints_in(')])

    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", required=True, type=Path)
    parser.add_argument("--plant", action="store_true", help="return zero in place of built.bytes")
    args = parser.parse_args()
    sys.path.insert(0, str(args.kit.resolve(strict=True) / "share/rattle/host"))
    import build
    import proof

    with tempfile.TemporaryDirectory() as work:
        folder = Path(work).resolve()
        source = fixture(folder, args.plant)
        cache, output = folder / "cache", folder / "work"
        cache.mkdir(mode=0o700)
        output.mkdir()
        proof.verify(build.COMPILER, build.SHARE, build.roots(source), output,
                     cache=cache, library=True, reuse_only=True)
        for crate, goal in (("specializing", "build_with-returns-clause-quick"),
                            ("backend", "quick-executable-returns-clause-quick"),
                            ("backend", "quick-executable-returns-clause-fresh")):
            files = (output / (crate + ".theorem.cache")).glob("*-crate-needs*.oantt")
            if not any(goal.encode() in p.read_bytes() for p in files):
                raise ValueError(f"missing generated goal {goal}")
            print("Checked fixture goal", goal)


if __name__ == "__main__":
    main()
