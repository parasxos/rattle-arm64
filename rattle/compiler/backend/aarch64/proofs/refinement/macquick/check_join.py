#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Type check the Quick join against a projection of the compiler interfaces.

This checks the composition, not the compiler or its imported theorems. Keep the
dependent records and lemma signatures from source. Abstract the types we never
inspect. With --plant, the checker must refuse the changed conclusion or verdict.
"""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile
from textwrap import indent

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[3]
ROOT = BACKEND.parents[2]


def source(name):
    path = BACKEND / name
    if path.is_file():
        return path.read_text()
    # Sparse checkouts omit the common compiler sources. Never replace a
    # deleted or modified working file by the committed version.
    rel = path.relative_to(ROOT).as_posix()
    tracked = subprocess.check_output(["git", "ls-files", "-t", "--", rel], cwd=ROOT, text=True)
    if tracked != f"S {rel}\n":
        raise FileNotFoundError(path)
    return subprocess.check_output(["git", "show", ":" + rel], cwd=ROOT, text=True)


def section(path, start, end="\n\n"):
    text = source(path) + "\n\n"
    first = text.index(start)
    return text[first:text.index(end, first)].rstrip() + "\n\n"


def record(path, name):
    return section(path, "pub record " + name + " ")


def project(plant):
    defs = "codegen/specs/Internal/Definitions.antt"
    parts = "build/specializing/specs/Internal/Parts.antt"
    pieces = "aarch64/codegen/specs/Internal/Pieces.antt"
    shares = "passes/quick-specialize/executable/specs/Internal/Shares.antt"
    text = """from Prim.Native.Nat use ℕ
from RattleGuarantees.Crates use CrateCode
from RattleLanguage.Limits use CompilationConfig
from RattleLinuxInputs.Inputs use Inputs
from std.List use List, [], ◌∷◌, ◌++◌, map
from std.Bool use Bool
from std.Logic use inr, ◌⊎◌
from std.Option use Option
from std.Path use ap, sym, refl, ◌≡◌, ◌∙◌

abbrev pub Bytes : Type 0
Bytes = List ℕ

"""
    text += record("refinement/behavior/src/Budget.antt", "RuntimeConfig")
    text += section("abi/tables/model/src/Table.antt", "abbrev pub IsIn :")
    text += "mod _ {A : Type 0} where\n"
    text += section("passes/common/theory/src/Proofs/Lists.antt", "  pub in_right :")
    text += section("codegen/specs/Lemmas/Lists.antt", "  pub regroup :")
    text += """
mod _ (Definition Crate Origin Piece Object Share Part Known Symbol
       Version Foreign Function Declaration ProcessImage : Type 0)
      (Named : Type 0 → Type 0)
      (code_of : Crate → CrateCode)
      (declarations_of : List Crate → List (Named Declaration))
      (definitions_of : List Object → List Definition)
      (local_ids : List Definition → List ℕ)
      (as_linked : List Object → List Object)
      (CanLink : List Object → Type 0)
      (IsLinkedBody : List Object → Bytes → Type 0)
      (IsStaticPie : Bytes → Type 0)
      (WhenLoaded : Bytes → (ProcessImage → Type 0) → Type 0)
      (HasProgram : List Object → ProcessImage → Type 0)
      (AreBuiltFast : Foreign → CompilationConfig → RuntimeConfig → List CrateCode
          → ℕ → List Object → Type 1)
      (every_call : ℕ → Bool)
      (WithRuntime : List ℕ → List ℕ → (ℕ → Bool) → CompilationConfig → List Definition
          → Symbol → RuntimeConfig → List Object → Type 0)
      (UsesNone : Origin → Type 0)
      (HasOrigin : CompilationConfig → Origin → List Definition → Type 1)
      (OwnsData : List (Named Declaration) → List ℕ → List ℕ → Type 0)
      (IsPiece : Piece → Type 1)
      (IsShare : Share → List Definition → Type 1)
      (versions_of : List Share → List Version)
      (shown_in copies_in : List Version → List (Named Function))
      (LacksAll : List Definition → List (Named Function) → Type 0)
      (IsTame : Foreign → Type 0)
      (HoldsForeign : Bool → Foreign → List Definition → Type 0)
      (Fit : CompilationConfig → List Crate → ℕ → List Share → List Origin → Known
          → (ℕ → Bool) → (ℕ → Bool) → Type 0)
      (IsPart : Part → Type 1) where

"""
    inner = record("codegen/specs/Files.antt", "Linked")
    inner += record(defs, "IsPartOf")
    inner += record(defs, "Grows").replace("Part", "Fragment")
    inner += section(defs, "abbrev pub Adds")
    inner += record(defs, "HasEach")
    inner += record("codegen/specs/Internal/Index.antt", "Every")
    inner += section("codegen/lemmas/Parts/Items/Adding.antt", "pub part_of_prefix :")
    inner += record(pieces, "HasPlainOrigin") + record(shares, "HasShare")
    inner += record(parts, "AreCodeOf") + record(parts, "AreJoined")
    # Keep both AreJoined declarations distinct in the one test module.
    inner += record(pieces, "AreJoined").replace("AreJoined", "JoinedPieces")
    inner += section("codegen/specs/Internal/Copies.antt", "pub record StartsListed", "  pub declared")
    link = record(pieces, "IsLinkOf").replace("AreJoined", "JoinedPieces")
    if plant == "body":
        # A link whose body describes other objects cannot certify this build.
        field = "pub body : IsLinkedBody (as_linked objects) it.bytes"
        if link.count(field) != 1:
            raise ValueError("cannot plant body")
        link = link.replace(field, "pub body : IsLinkedBody (as_linked []) it.bytes")
    inner += link
    inner += record("aarch64/proofs/refinement/macquick/specs/Quick.antt", "HasQuickForm")
    # Only the foreign projection of beside_of is used.
    inner += section("aarch64/proofs/beside/specs/Beside.antt", "pub record Beside ", "  pub is_tame")
    inner += section("aarch64/proofs/beside/specs/Lemmas.antt", "abbrev pub beside_of :",
                     "  is_tame = is_tame;") + "}\n\n"
    holds = section("aarch64/baseline/linking/lemmas/Foreign.antt", "pub holds_among_more :",
                    "holds_among_more keeps")
    items = section("aarch64/proofs/specialized/lemmas/Items/Theorem.antt",
                    "pub items_are_built_fast :", "items_are_built_fast limits")
    inner += "pub record Lemmas : Type 1 where\n" + indent(holds, "  ")
    inner += "mod _ (lemmas : Lemmas) (" + items.removeprefix("pub ").rstrip() + ") where\n"
    inner += indent(holds + "holds_among_more f h = lemmas.holds_among_more f h\n\n", "  ")
    proof = (HERE / "specs/BuiltQuick.antt").read_text()
    proof = proof[proof.index("in_whole :"):]
    if proof.count("pub quick_of_parts :") != 1:
        raise ValueError("expected one quick_of_parts theorem")
    if plant and plant != "body":
        old, new = {
            "objects": ("objects = link.objects;", "objects = [];"),
            "bytes": ("main code.bytes\nquick_of_parts", "main []\nquick_of_parts"),
            "fit": ("code.origins known keeps is_whole\n    → OwnsData",
                    "code.origins known is_whole keeps\n    → OwnsData"),
        }[plant]
        if proof.count(old) != 1:
            raise ValueError(f"cannot plant {plant}")
        proof = proof.replace(old, new)
    return text + indent(inner + indent(proof, "  "), "  ")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", required=True, type=Path)
    parser.add_argument("--plant", choices=("objects", "bytes", "fit", "body"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        (Path(work) / "Join.antt").write_text(project(args.plant))
        print("Quick join interface projection", flush=True)
        return subprocess.run([sys.executable, "-B", ROOT / "arm64-evidence/wc/macho/check_antt.py",
                               "--kit", args.kit, f"macquick={work}"]).returncode


if __name__ == "__main__":
    sys.exit(main())
