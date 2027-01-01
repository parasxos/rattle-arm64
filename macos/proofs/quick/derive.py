# SPDX-License-Identifier: Apache-2.0
"""Mount the production Specializes predicate down to its operation and result relations."""
from pathlib import Path


def predicates(work):
    backend = Path(__file__).resolve().parents[3] / "rattle/compiler/backend"
    proofs = backend / "passes/common/theory/src/Proofs"
    quick = backend / "passes/quick-specialize"
    result = []

    def clause(path, head):
        text = path.read_text()
        if text.count(head) != 1:
            raise ValueError(f"{path}: expected one {head}")
        return text[text.index(head):].split("\n\n", 1)[0]

    def mount(name, text):
        output = work / (name + ".antt")
        output.write_text(text.replace("RattleMirOptimizer.Proofs.Refinement.Expected",
                                       "Rattle.macho_writer.specs.Expected").replace(
            "RattleMirOptimizer.Proofs.Refinement.Relation", "Rattle.macho_writer.specs.Refinement").replace(
            "RattleMirOptimizer.Proofs.BlockIds.Renumbering", "Rattle.macho_writer.specs.Reply"))
        result.append(output)

    mount("Expected", (proofs / "Refinement/Expected.antt").read_text())
    mount("Refinement", (proofs / "Refinement/Relation.antt").read_text())
    mount("Hiding", (proofs / "Hiding/Relation.antt").read_text())
    renumber = proofs / "BlockIds/Renumbering.antt"
    header = renumber.read_text().split("from RattleMirOptimizer.", 1)[0]
    mount("Reply", "\n\n".join([
        header + """from RattleTrees.Node use ◌⊕◌
from std.Bool use Bool
from std.Option use some
from std.Logic use inl, inr""",
        *(clause(renumber, head) for head in ("pub data Reply ", "abbrev pub memory_reply ",
                                              "abbrev pub request_reply ", "abbrev pub reply ")),
    ]) + "\n")

    source = quick / "theory/src/Specialized.antt"
    mount("Versions", "\n\n".join([
        """from Rattle.macho_writer.specs.Clauses use AreInstances, CallsInstance, Instances, Starts
from Rattle.macho_writer.specs.Inlined use Functions, origin
from Rattle.macho_writer.specs.Hiding use Known, KnowsValues, Hides, SameKnown, no_secrets
from Rattle.macho_writer.specs.Expected use Expected
from Rattle.macho_writer.specs.Refinement use Code, Leeway, Setting
from RattleDenotation.Denotation use
    aborting, check_result, context_of, goes_on, or_fault, run_function
from RattleDenotation.Program use Program, enter
from RattleLanguage.Syntax use Function, FunctionId, Ty, type_overflow, u8
from RattleLanguage.Types use Concrete, Declarations, Environment
from RattleLanguage.Value use Callee, Value, to_values
from RattleTrees.Tree use ◌>>=◌
from std.Bool use cond
from std.List use List, [], ◌∷◌, ◌++◌
from std.Logic use ◌⊎◌
from std.Option use none, some
from std.Path use ◌≡◌""",
        clause(backend / "abi/tables/model/src/Table.antt", "abbrev pub IsIn :"),
        clause(backend / "abi/tables/model/src/Table.antt", "abbrev pub gather :"),
        clause(proofs / "Hiding/Calls.antt", "pub record Replaces "),
        clause(proofs / "Copying.antt", "abbrev pub setting_of :"),
        clause(proofs / "Copying/Calls.antt", "abbrev pub after_prologue :"),
        clause(proofs / "Optimized/Derived.antt", "pub record Improves "),
        clause(source, "abbrev pub calling :"),
        clause(source, "abbrev pub IsVersion :"),
        clause(source, "pub record AreSpecialized "),
        clause(quick / "executable/specs/Specializes.antt", "pub record Specializes "),
    ]) + "\n")
    prune = backend / "passes/prune/theory/src"
    mount("Names", (prune / "Names.antt").read_text().replace(
        "RattleTables.Table", "Rattle.macho_writer.specs.Versions"))
    mount("Reaching", (prune / "Reaching.antt").read_text().replace(
        "RattleTables.Table", "Rattle.macho_writer.specs.Versions").replace(
        "RattlePruning.Names", "Rattle.macho_writer.specs.Names"))
    mount("Pruning", "\n\n".join([
        """from Rattle.macho_writer.specs.Names use Name
from Rattle.macho_writer.specs.Inlined use Functions, with_functions
from Rattle.macho_writer.specs.Reaching use Reaches
from Prim.Native.Nat use ℕ
from RattleDenotation.Program use Program
from RattleInstances.Program use Instances, IsAmong
from RattleLanguage.Syntax use FunctionId
from RattleLanguage.Value use Callee
from std.Bool use Bool, true
from std.Path use ◌≡◌""",
        clause(prune / "Declared.antt", "pub data IsRoot "),
        clause(prune / "Declared.antt", "pub record IsReached "),
        clause(quick / "executable/specs/Specializes.antt", "abbrev pub KeepsDeclared :"),
    ]) + "\n")
    return result
