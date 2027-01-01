#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Type check the Quick join against a projection of the compiler interfaces.

This checks the composition, not the compiler or its imported theorems. Keep the
dependent records and lemma signatures from source. Abstract the types we never
inspect. With --plant, the checker must refuse the changed conclusion or verdict.
"""
import argparse
import os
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
    rel = path.resolve().relative_to(ROOT).as_posix()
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


def clause(path, function, label="", success=None):
    """Use one real ensures clause. For a known success instantiate result with Ok."""
    text = section(path, "fn " + function, "\n{")
    start = ("ensures " + label).rstrip() + " {"
    if text.count(start) != 1:
        raise ValueError(f"expected one {label} clause of {function} in {path}")
    body = " ".join(text.split(start)[1].split("}", 1)[0].split())
    if success:
        if not body.startswith("IfOk result "):
            raise ValueError(f"expected IfOk on {function}")
        body = body.replace("IfOk result ", f"IfOk {{E = BuildError}} (Ok {success}) ")
    return body


def driver():
    """Check that the actual success clauses compose on the returned file."""
    lib = "build/specializing/src/lib.rt"
    verdict = "build/specializing/src/verdict.rt"
    joined = clause("build/specializing/src/linked.rt", "link_beside", success="linked.now")
    same = clause(verdict, "executable_beside", "same", "bytes")
    built = clause(verdict, "executable_beside", "is_built", "bytes")
    counted = clause(lib, "counted").replace("result.bytes", "out.bytes")
    result = clause(lib, "build_with", "quick", "out")
    ordinary = clause(lib, "build_with", success="out")
    return f"""
pub driver_return :
    (parts : List Part) (crates : Ref (List Crate)) (more : Ref (List Definition))
    (clone : List Definition) (main : ℕ) (limits : CompilationConfig) (runtime : RuntimeConfig)
    (linked : Ref SpecializingLinked) (bytes : Ref Bytes) (out : Counted)
    → Every IsPart parts
    → ({joined.replace("foreign more", "foreign clone").replace("config", "runtime")})
    → ({same})
    → ({built})
    → clone ≡ more.now
    → {counted}
    → ({result.replace("config", "runtime")}) × ({ordinary.replace("config", "runtime")})
driver_return _ _ _ _ _ _ _ _ _ _ workers link same checked cloned count =
    let form = fast_of_verdict (link workers) checked cloned same count in
    (form, compiled_beside form)

"""


def project(plant, x86=False):
    joining = "build/specializing/lemmas/Joining.antt"
    defs = "codegen/specs/Internal/Definitions.antt"
    parts = "build/specializing/specs/Internal/Parts.antt"
    pieces = ("" if x86 else "aarch64/") + "codegen/specs/Internal/Pieces.antt"
    specialized = ("passes/quick-specialize/executable" if x86 else "aarch64/proofs/specialized")
    beside = "build/beside" if x86 else "aarch64/proofs/beside"
    shares = "passes/quick-specialize/executable/specs/Internal/Shares.antt"
    text = """from Prim.Native.Nat use ℕ
from RattleGenerated.Prelude use Err, Ok, Result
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
    text += section("../lemmas/src/Results.antt", "mod _ {ℓ} {T E : Type 0} where",
                    "  abbrev pub IfErr :")
    text += record("refinement/behavior/src/Budget.antt", "RuntimeConfig")
    text += section("abi/tables/model/src/Table.antt", "abbrev pub IsIn :")
    text += "mod _ {A : Type 0} where\n"
    text += section("passes/common/theory/src/Proofs/Lists.antt", "  pub in_right :")
    text += section("codegen/specs/Lemmas/Lists.antt", "  pub regroup :")
    text += """
mod _ (Definition Crate Origin Piece Object Share Part Known Symbol
       Version Foreign Function Declaration ProcessImage Retry BuildError : Type 0)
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
      (IsCompiledBeside : Foreign → CompilationConfig → RuntimeConfig → List CrateCode
          → ℕ → Bytes → Type 1)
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
        field = "pub body : IsLinkedBody (as_linked objects) it.bytes"
        if link.count(field) != 1:
            raise ValueError("cannot plant body")
        link = link.replace(field, "pub body : IsLinkedBody (as_linked []) it.bytes")
    inner += link
    inner += record(beside + "/specs/Beside.antt", "BuildsBeside")
    inner += record(parts, "HasFastForm").replace("code : Code", "code : Linked")
    inner += record(parts, "BuildsFast")
    inner += record("build/specializing/specs/Internal/Files.antt", "Linked").replace(
        "record Linked", "record SpecializingLinked").replace("Compiled.Linked", "Linked")
    inner += record(parts, "IsLinkedBeside").replace("it : Linked", "it : SpecializingLinked")
    # Only the fields used from the generated references, program and outputs.
    inner += """
pub record Ref (T : Type 0) : Type 0 where
  pub now : T

pub record Counted : Type 0 where
  pub bytes : Bytes

"""
    if not x86:
        inner += record("aarch64/proofs/refinement/macquick/specs/Quick.antt", "HasQuickForm")
        inner += """
pub record Program : Type 0 where
  pub assembly : Ref (List Definition)
  pub limits : CompilationConfig
  pub runtime : RuntimeConfig
  pub main : ℕ

pub record Built : Type 0 where
  pub bytes : Bytes
  pub retries : List Retry

"""
    inner += section(joining, "part_of_part :", "all_still_have :")
    # Only the foreign projection of beside_of is used.
    inner += section(beside + "/specs/Beside.antt", "pub record Beside ", "  pub is_tame")
    inner += section(beside + "/specs/Lemmas.antt", "abbrev pub beside_of :",
                     "  is_tame = is_tame;") + "}\n\n"
    foreign = ("codegen/common/linking/specs/Lemmas/Foreign.antt" if x86 else
               "aarch64/baseline/linking/lemmas/Foreign.antt")
    holds = section(foreign, "pub holds_among_more :", "holds_among_more keeps")
    items = section(specialized + "/lemmas/Items/Theorem.antt",
                    "pub items_are_built_fast :", "items_are_built_fast limits")
    fast = section(specialized + "/lemmas/Linking.antt",
                   "pub fast_build :", "fast_build foreign").replace("Loading.", "")
    inner += "pub record Lemmas : Type 1 where\n" + indent(holds, "  ")
    inner += ("mod _ (lemmas : Lemmas) (" + items.removeprefix("pub ").rstrip()
              + ") (" + fast.removeprefix("pub ").rstrip() + ") where\n")
    inner += indent(holds + "holds_among_more f h = lemmas.holds_among_more f h\n\n", "  ")
    joined = source(joining)
    proof = joined[joined.index("pub fast_of_code :"):]
    proof = proof.replace("it : Linked", "it : SpecializingLinked").replace("Compiled.Linked", "Linked")
    proof += "\n" + driver()
    if not x86:
        mac = (HERE / "specs/BuiltQuick.antt").read_text()
        proof += "\n" + mac[mac.index("pub quick_of_form :"):]
        quick = clause("build/src/quick.rt", "executable", "quick")
        fresh = clause("build/src/quick.rt", "executable", "fresh")
        # Project the two fields of this call's return value. Refuse to use
        # this model if the generator changes how either field is obtained.
        output = section("build/src/quick.rt", "    Ok(Built {", "    })").splitlines()
        for field in ("bytes: built.bytes,", "retries: Vec::new(),"):
            if [line.strip() for line in output].count(field) != 1:
                raise ValueError(f"unrecognised Quick return, expected {field}")
        build = clause("build/specializing/src/lib.rt", "build_with", "quick", "built")
        build = build.replace("more.now limits config", "program.assembly.now program.limits program.runtime")
        build = build.replace("main it.bytes", "program.main it.bytes")
        # Apply the theorem to the actual postconditions, without assuming
        # that IfOk alone gives a success or that a different result suffices.
        proof += f"""
pub stage_return :
    (program : Program) (crates : Ref (List Crate)) (result : Result Built BuildError) (it : Built)
    → ({quick})
    → ({fresh})
    → result ≡ Ok it
    → (foreign : Foreign) → HoldsForeign program.runtime.uses_avx512 foreign program.assembly.now
    → IsTame foreign
    → (it.retries ≡ []) × HasQuickForm foreign program.limits program.runtime
        (map code_of crates.now) program.main it.bytes
stage_return program crates result it = quick_of_success program crates.now result it

pub from_specializer :
    (program : Program) (crates : Ref (List Crate)) (built : Counted)
    → ({build})
    → (foreign : Foreign) → HoldsForeign program.runtime.uses_avx512 foreign program.assembly.now
    → IsTame foreign
    → HasQuickForm foreign program.limits program.runtime (map code_of crates.now) program.main built.bytes
from_specializer program crates built form foreign holds tame =
    let it : Built = record {{ bytes = built.bytes; retries = []; }} in
    (stage_return program crates (Ok it) it form refl refl foreign holds tame).1
"""
    if plant and plant != "body":
        old, new = {
            "objects": ("objects = form.link.objects;", "objects = [];"),
            "bytes": ("main bytes\nquick_of_build", "main []\nquick_of_build"),
            "fit": ("code.origins known keeps is_whole\n    → OwnsData (declarations_of crates) "
                    "code.locals code.holders\n    → HasFastForm",
                    "code.origins known is_whole keeps\n    → OwnsData (declarations_of crates) "
                    "code.locals code.holders\n    → HasFastForm"),
            "retry": ("(built : Counted)\n    → (IfOk", "(built : Counted) (retry : Retry)\n    → (IfOk"),
            "result": ("stage_return program crates result it = quick_of_success program crates.now result it",
                       "stage_return program crates result it = quick_of_success program crates.now (Ok it) it"),
            "verdict": ("counted ≡ it.code.bytes", "counted ≡ []"),
        }[plant]
        if proof.count(old) != 1:
            raise ValueError(f"cannot plant {plant}")
        proof = proof.replace(old, new)
        if plant == "retry":
            proof = proof.replace("crates built form foreign", "crates built retry form foreign")
            proof = proof.replace("retries = [];", "retries = [ retry ];")
    return text + indent(inner + indent(proof, "  "), "  ")


def kernel(kit, work, x86):
    sys.path.insert(0, str(ROOT / "macos/proofs"))
    from entry import modules

    out, = work.glob("check_antt.*/out")
    names = ["fast_of_code", "compiled_fast", "is_linked", "fitted", "fast_of_verdict",
             "compiled_beside", "driver_return"]
    if not x86:
        names += ["quick_of_build", "quick_of_parts", "quick_of_success", "stage_return",
                  "from_specializer"]
    roots = ["Rattle-macquick-specs.Join." + name for name in names]
    folder = work / "modules"
    modules(out, folder, roots)
    command = [kit / "bin/antt-core", "--kernel", "new", "--allow-native-ext", "nat,char,string",
               "-j", "3", *[w for root in roots for w in ("--show", root)], folder]
    run = subprocess.run(command, capture_output=True, text=True)
    lines = run.stdout.splitlines()
    if (run.returncode or not lines or lines[-1] != "passed"
            or sum(line.endswith("; axioms: none") for line in lines) != len(names)):
        raise ValueError(f"kernel refused the projection\n{run.stdout[-800:]}\n{run.stderr[-800:]}")
    print("Projected theorems passed without axioms:", ", ".join(names))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", required=True, type=Path)
    parser.add_argument("--plant", choices=("objects", "bytes", "fit", "body", "retry",
                                            "result", "verdict"))
    parser.add_argument("--kernel", action="store_true", help="recheck the projection with antt-core")
    parser.add_argument("--x86", action="store_true", help="check the shared proofs on x86 signatures")
    args = parser.parse_args()
    if args.x86 and args.plant:
        parser.error("--plant checks the AArch64 projection")
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        specs = work / "specs"
        specs.mkdir()
        (specs / "Join.antt").write_text(project(args.plant, args.x86))
        print("Quick join interface projection", "x86" if args.x86 else "AArch64", flush=True)
        command = [sys.executable, "-B", ROOT / "arm64-evidence/wc/macho/check_antt.py",
                   "--kit", args.kit, "--keep", f"macquick={specs}"]
        result = subprocess.run(command, env={**os.environ, "TMPDIR": folder})
        if not result.returncode and args.kernel:
            kernel(args.kit, work, args.x86)
        return result.returncode


if __name__ == "__main__":
    sys.exit(main())
