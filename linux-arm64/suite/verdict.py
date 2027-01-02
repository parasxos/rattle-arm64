#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run the verdicts of upstream's program tests on ARM64 Linux, and each program that a verdict accepts.

  verdict.py WORKSPACE OUT --revision COMMIT [--only REGEX] [--modes ...] [--jobs 1]
  verdict.py WORKSPACE OUT --plan

WORKSPACE is a `rattle` folder in which Bazel has built the library's theorems and the Linux logic
(bazel-bin/rattle, bazel-bin/library, bazel-bin/bazel). It is only read. For each eligible program this checks the
theorem of each of its crates with the steps that Bazel's rules run, asks for the verdict in each mode, and runs
the accepted executable with upstream's own check, three times.

All programs are done in one mode before the next mode starts, and a row that is already there is kept, so a run
that stopped goes on where it was. --plan lists the programs, what is left and the table of the rows that are there,
without running the compiler, on any system.
"""
import argparse, collections, concurrent.futures, hashlib, json, os, platform, re, shutil, subprocess, sys, threading, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "macos/suite")]
import run as linux
from run import mac, corpus, levels

MODES = linux.MODES
# Programs whose theorem has to be refused.
CONTROLS = ("overflow", "false_ensures")
MEMORY = "glibc.malloc.top_pad=67108864:glibc.malloc.hugetlb=1:glibc.malloc.tcache_count=1000"
TIMEOUT = 3600
ORDER = ("quick", "baseline", "o3")
LIBRARIES = ("core", "os", "access", "heap", "global", "alloc", "std")
# Libraries that only some tests use, so the workspace may not have built them.
MORE_LIBRARIES = ("bump", "arena")
WRITTEN = ("rti", "rtc", "rtb", "contracts", "contracts.below", "theorem")
FREE_GB = 12


class Refused(Exception):
    """A step that didn't accept: the step, and what it said."""


class Kit:
    def __init__(self, workspace, out, suite, limit):
        self.workspace, self.out, self.suite, self.limit = workspace, out, suite, limit
        built = workspace / "bazel-bin"
        self.compiler = built / "rattle"
        if not self.compiler.is_file():
            self.compiler = built / "bazel/rattle"
        self.checked = built / "bazel/checked_linux_logic"
        self.hashes = built / "bazel/linux_logic.hashes"
        self.library = built / "library"
        # The compiler and the library belong together. A build in the workspace replaces them, so the run watches.
        watched = [self.compiler, *library_files(self.library, LIBRARIES + MORE_LIBRARIES)]
        self.watched = {path: self.stamp(path) for path in watched}
        self.logic, self.logics = self.roots(self.hashes), {}
        self.parts, self.locks, self.lock = out / "proofs", collections.defaultdict(threading.Lock), threading.Lock()
        self.parts.mkdir(parents=True, exist_ok=True)
        self.peak = {}

    @staticmethod
    def stamp(path):
        try:
            found = path.stat()
        except FileNotFoundError:
            return None
        return found.st_mtime_ns, found.st_size, found.st_ino

    def unchanged(self):
        changed = [path.name for path, was in self.watched.items() if self.stamp(path) != was]
        if changed:
            raise SystemExit(f"the workspace changed during the run ({', '.join(changed[:3])}); nothing more is recorded")

    def roots(self, hashes):
        """The folder of each library of the logic: the one whose files have the hash that the build recorded.

        The hash is that of bazel/hash_library.sh.
        """
        external = (self.workspace / "bazel-out").resolve().parent / "external"
        places = [Path(d) for base in (self.workspace / "logic", self.workspace / "antt",
                                       self.workspace / "third_party/antt", self.workspace / "tests", external)
                  for d, _, _ in os.walk(base, followlinks=True) if d.endswith("/src")]
        found = {}
        for line in hashes.read_text().splitlines():
            name, wanted, *files = line.split()
            for place in places:
                if all((place / it).is_file() for it in files):
                    data = b"".join((place / it).read_bytes() + b"\0" for it in files)
                    if hashlib.sha256(len(data).to_bytes(8, "little") + data).hexdigest() == wanted:
                        found[name] = place
                        break
            else:
                raise SystemExit(f"no folder has the logic library {name}")
        return found

    def logic_of(self, rule, package):
        """The checked logic of a rule, its hashes and its folders, as `logic` in bazel/proofs.bzl picks it."""
        label = rule.get("logic")
        if not label:
            return self.checked, self.hashes, self.logic
        folder, _, name = label.removeprefix("//").partition(":")
        if label.startswith(":"):
            folder = package
        name = name or folder.rsplit("/", 1)[-1]
        built = self.workspace / "bazel-bin" / folder
        checked, hashes = built / name, built / f"{name}.sources.hashes"
        with self.lock:
            if checked not in self.logics:
                if not (checked.is_dir() and hashes.is_file()):
                    raise Refused("logic", f"the workspace has no checked logic //{folder}:{name}")
                self.logics[checked] = checked, hashes, self.roots(hashes)
            return self.logics[checked]

    def call(self, step, crate, output, words, needs_depth=None, logic=None):
        """One step, with its time and its peak of memory."""
        command = [self.compiler, step, *crate.words, "--output", output]
        if step != "link":
            checked, hashes, roots = logic or (self.checked, self.hashes, self.logic)
            command += ["--checked-logic", checked, "--logic-hashes", hashes]
            for name, root in roots.items():
                command += ["--logic", f"{name}={root}"]
            if needs_depth is not None:
                command += ["--max-type-depth", needs_depth]
        command += words
        started, peak = time.monotonic(), [0]
        process = subprocess.Popen([str(it) for it in command], cwd=self.workspace, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                   env=dict(os.environ, GLIBC_TUNABLES=MEMORY))
        stop = threading.Event()

        def watch():
            while not stop.wait(0.2):
                try:
                    status = Path(f"/proc/{process.pid}/status").read_text()
                    peak[0] = max(peak[0], int(re.search(r"VmRSS:\s+(\d+)", status)[1]))
                except (OSError, TypeError):
                    continue
                if peak[0] > self.limit * 1_000_000:
                    process.kill()

        thread = threading.Thread(target=watch)
        thread.start()
        try:
            said = process.communicate(timeout=TIMEOUT)[1].decode(errors="replace")
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            raise Refused(step, "timeout")
        finally:
            stop.set()
            thread.join()
        spent = {"step": step, "crate": crate.words[1], "seconds": round(time.monotonic() - started, 1),
                 "megabytes": peak[0] // 1000}
        if peak[0] > self.limit * 1_000_000:
            raise Refused(step, f"memory: over {self.limit} GB")
        if process.returncode or not Path(output).is_file():
            raise Refused(step, said.strip()[:6000] or f"status {process.returncode}")
        return spent

    # The crates

    def declared(self, key):
        with self.suite.reading:
            return self.suite.files.read(key[0])[key[1]]

    def is_library(self, key):
        return key[0] == f"library/{key[1]}"

    def antt(self, package, option, folder):
        """The words that name a folder's .antt files. lemmas/ stands for specs/Lemmas/."""
        root = self.suite.files.root / package
        words = []
        for top, prefix in (("specs", ""), ("lemmas", "Lemmas/")) if folder == "specs" else ((folder, ""),):
            for path in sorted((root / top).rglob("*.antt")):
                words += [option, f"{prefix}{path.relative_to(root / top).as_posix()}={path.relative_to(self.workspace)}"]
        return words

    def contracts_read(self, package, option):
        """The crate's specs, and the proofs that give its impls' members, as read_by_contracts in bazel/proofs.bzl."""
        root = self.suite.files.root / package
        words = self.antt(package, option, "specs")
        for path in sorted((root / "proofs").rglob("*.antt")):
            name = path.relative_to(root).as_posix()
            if name == "proofs/Impls.antt" or name.startswith("proofs/Impls/"):
                words += [option, f"../{name}={path.relative_to(self.workspace)}"]
        return words

    def rooted(self, crate):
        """The crate's root, as a path from the workspace."""
        return (self.suite.files.root / crate.root).relative_to(self.workspace)

    def part(self, key, extension):
        return self.parts / f"{key[0].replace('/', '.')}+{key[1]}.{extension}"

    def interfaces(self, crate, const_eval):
        words = []
        for key in crate.deps:
            words += ["--interface", self.interface(key)]
        if const_eval:
            for key in crate.deps:
                words += ["--codegen-interface", self.layouts(key)]
        return words

    def interface(self, key):
        return self.library / key[1] / f"{key[1]}.rti" if self.is_library(key) else self.part(key, "rti")

    def layouts(self, key):
        return self.library / key[1] / f"{key[1]}.rtc" if self.is_library(key) else self.part(key, "rtc")

    def bodies(self, key):
        return self.library / key[1] / f"{key[1]}.rtb" if self.is_library(key) else self.part(key, "rtb")

    def contracts(self, key):
        return self.library / key[1] / f"{key[1]}.contracts" if self.is_library(key) else self.part(key, "contracts")

    def theorem(self, key):
        return self.library / key[1] / f"{key[1]}.theorem" if self.is_library(key) else self.part(key, "theorem")

    def below(self, crate):
        return [it.key for it in self.suite.below(crate)]

    def contracts_below(self, crate):
        """The direct dependencies' contracts and every library crate's below."""
        keys = [*(it for it in self.below(crate) if self.is_library(it)), *crate.deps]
        return [word for key in dict.fromkeys(keys) for word in ("--contracts", self.contracts(key))]

    def front(self, crate, const_eval, spent, logic):
        """The files that every mode takes: bodies, and for a crate that others use, its interface."""
        words = self.interfaces(crate, const_eval)
        spent.append(self.call("bodies", crate, self.part(crate.key, "rtb"),
                               [*[w for k in crate.deps for w in ("--interface", self.interface(k))],
                                *[w for k in crate.deps for w in ("--codegen-interface", self.layouts(k))],
                                "--export-output", self.part(crate.key, "rtg"), self.rooted(crate)], logic=logic))
        return words

    def shared(self, key, spent):
        """A crate of the test that others use: interface, bodies, contracts and theorem, once."""
        if self.is_library(key):
            if not self.theorem(key).is_file():
                raise Refused("library", f"the workspace has no theorem of {key[1]}")
            return
        with self.lock:
            lock = self.locks[key]
        with lock:
            done = self.part(key, "done")
            if done.exists():
                if done.read_text():
                    raise Refused(*json.loads(done.read_text()))
                return
            try:
                crate, rule = self.suite.crate(*key), self.declared(key)
                for it in crate.deps:
                    self.shared(it, spent)
                const_eval = rule.get("const_eval", False)
                depth = rule.get("needs_type_depth")
                logic, listed = self.logic_of(rule, key[0]), axioms(rule, foreign=True)
                codegen = [w for k in crate.deps for w in ("--codegen-interface", self.layouts(k))] if const_eval else []
                interfaces = [w for k in crate.deps for w in ("--interface", self.interface(k))]
                self.front(crate, const_eval, spent, logic)
                spent.append(self.call("interface", crate, self.part(key, "rti"), [
                    *interfaces, *[w for k in crate.deps for w in ("--codegen-interface", self.layouts(k))],
                    "--codegen-output", self.part(key, "rtc"), self.rooted(crate)], logic=logic))
                root = ["--untracked", self.rooted(crate)]
                # The contracts step names the library crates below, as bazel/proofs.bzl does.
                library = [it[1] for it in self.below(crate) if self.is_library(it)]
                spent.append(self.call("contracts", crate, self.part(key, "contracts"), [
                    *(["--library-crates", ",".join(library)] if library else []), *listed, *interfaces, *codegen, *self.contracts_below(crate), *self.contracts_read(key[0], "--antt"), *root], depth, logic))
                spent.append(self.call("theorem", crate, self.part(key, "theorem"), [
                    *listed, *interfaces, *codegen, *self.contracts_below(crate), "--contracts", self.contracts(key),
                    *self.antt(key[0], "--antt", "proofs"), *root], depth, logic))
            except Refused as error:
                done.write_text(json.dumps(error.args))
                raise
            done.write_text("")

    def program(self, test, work):
        """The main crate's steps that every mode shares."""
        spent = []
        crate = self.suite.crate(test["package"], test["name"])
        rule = test["binary"]
        for it in crate.deps:
            self.shared(it, spent)
        const_eval = rule.get("const_eval", False)
        logic = self.logic_of(rule, test["package"])
        interfaces = [w for k in crate.deps for w in ("--interface", self.interface(k))]
        codegen = [w for k in crate.deps for w in ("--codegen-interface", self.layouts(k))]
        spent.append(self.call("bodies", crate, work / "main.rtb", [
            *interfaces, *codegen, "--export-output", work / "main.rtg", self.rooted(crate)], logic=logic))
        spent.append(self.call("theorem", crate, work / "main.theorem", [
            *axioms(rule, foreign=False), "--threads", "2", *interfaces, *(codegen if const_eval else []), *self.contracts_below(crate),
            *self.antt(test["package"], "--antt", "proofs"), *self.contracts_read(test["package"], "--spec"),
            "--untracked", self.rooted(crate)], rule.get("needs_type_depth"), logic))
        return crate, spent

    def verdict(self, test, crate, mode, work):
        keys = self.below(crate)
        theorems = [self.theorem(it) for it in keys] + [work / "main.theorem"]
        options = ["--baseline"] if mode == "baseline" else [] if mode == "quick" else ["-O3"]
        options += axioms(test["binary"], foreign=True)
        if foreign(test["binary"]):
            # libc starts it: the image has the foreign code, and the verdict assumes the listed contracts.
            with self.lock:
                builder = self.builder
            place = work / f"{mode}.image"
            place.mkdir()
            objects, shims, _ = builder.objects(test, crate, mode, place)
            builder.imports(crate, objects, place / "imports.o")
            builder.rust_image(place, shims, place / "imports.o", place / "image")
            options += ["--image", place / "image"]
        if mode == "o3" and not test["binary"].get("fallback", False):
            options.append("--no-fallback")
        for size in ("stack_size", "table_space"):
            if test["binary"].get(size):
                options += ["--" + size.replace("_", "-"), test["binary"][size]]
        hints = [] if mode == "baseline" else [w for it in keys for w in ("--bodies", self.bodies(it))] + [
            "--bodies", work / "main.rtb"]
        output = work / f"{mode}.program"
        logic = self.logic_of(test["binary"], test["package"])
        spent = self.call("verdict", crate, output, [*options, *hints, *theorems], logic=logic)
        listed = Path(f"{output}.axioms")
        text = listed.read_text() if listed.is_file() else ""
        named = re.findall(r'^axiom "?([^"\s,]+)', text, re.M)
        # A list that names nothing this way, such as one of foreign functions, still makes the verdict conditional.
        return output, spent, sorted(set(named)) or (["see the verdict's list"] if text.strip() else [])


def library_files(library, names):
    return [library / name / f"{name}.{extension}" for name in names for extension in WRITTEN]


def version(path):
    """The version of the compiler that wrote a file, from its header."""
    with open(path, "rb") as file:
        found = re.match(rb"rattle ([0-9a-f]{16}) ", file.read(64))
    if not found:
        raise SystemExit(f"{path} has no compiler header")
    return found[1].decode()


def one_compiler(compiler, library, work):
    """The version of the compiler, once every library file that the run reads is shown to be its own."""
    work.mkdir(parents=True, exist_ok=True)
    (work / "probe.rt").write_text("fn main() -> u8 {\n    0\n}\n")
    subprocess.run([compiler, "interface", "--crate-name", "probe", "--output", work / "probe.rti",
                    "--codegen-output", work / "probe.rtc", work / "probe.rt"], check=True)
    mine, others = version(work / "probe.rti"), collections.defaultdict(list)
    more = [name for name in MORE_LIBRARIES if (library / name / f"{name}.theorem").is_file()]
    for path in library_files(library, LIBRARIES + tuple(more)):
        if not path.is_file():
            raise SystemExit(f"the workspace has no {path.relative_to(library.parent)}")
        if version(path) != mine:
            others[version(path)].append(path.name)
    if others:
        raise SystemExit("two compilers: bazel-bin's compiler is version " + mine + "".join(
            f", but version {other} wrote {len(names)} library files ({', '.join(names[:3])}, ...)"
            for other, names in others.items()))
    return mine


def foreign(rule):
    return rule.get("cc_deps") is not None or rule.get("rust_deps") is not None


def axioms(rule, foreign):
    """The `--axiom` words: the logic's axioms, and for a verdict also the foreign contracts that it may assume."""
    return [word for name in rule.get("axioms") or () if foreign or "." in name for word in ("--axiom", name)]


def control(kit, suite, work, source):
    """Asks for the theorem of a planted program. Returns what refused it, or None."""
    (work / "src").mkdir(parents=True, exist_ok=True)
    (work / "src/main.rt").write_text(source)
    crate = mac.SimpleNamespace(key=("control", "control"), words=["--crate-name", "control"], sizes=[],
                                deps=[("library/core", "core")])
    crate.root = str(work / "src/main.rt")
    interfaces = ["--interface", kit.interface(("library/core", "core"))]
    try:
        kit.call("theorem", crate, work / "control.theorem", [
            "--threads", "2", *interfaces, "--contracts", kit.contracts(("library/core", "core")),
            "--untracked", crate.root])
    except Refused as error:
        return error.args[1]
    return None


def eligible(suite, items):
    """Each label's place: "eligible", or why no verdict is asked for."""
    for name, test, kind, modes, why in items:
        if why:
            yield name, test, modes, "excluded: " + why
        elif kind == "joined":
            yield name, test, modes, "excluded: code joined to a foreign image; no verdict covers it"
        elif kind == "crate tests":
            yield name, test, modes, "excluded: a harness of #[test] functions, whose verdict is its own test"
        elif test["binary"].get("proved", True) is False:
            yield name, test, modes, "excluded: upstream declares it unproved"
        elif kind == "hosted":
            yield name, test, modes, "assumption: libc starts it, and its foreign contracts are assumed"
        else:
            yield name, test, modes, "eligible"


CLASSES = ("success", "success with assumptions", "unsupported goal", "runtime failure", "resource limit",
           "excluded", "not run")


def classed(row, place):
    if place.startswith("excluded"):
        return "excluded"
    if not row:
        return "not run"
    if row["outcome"] == "success":
        return "success with assumptions" if place.startswith("assumption") or row.get("assumes") else "success"
    if row["outcome"] == "runtime failure":
        return "runtime failure"
    return "resource limit" if row["reason"].startswith(("memory:", "timeout")) else "unsupported goal"


def refusal(said):
    """What refused a control, without the paths of the machine."""
    goal = re.search(r" (goal [\w-]+)", said)
    return said.split(" --> ")[0] + (f", {goal[1]}" if goal else "")


def report(out, items):
    """One line for every label and level of the inventory, so that the counts add up."""
    (out / "results").mkdir(parents=True, exist_ok=True)
    lines = []
    for mode in ORDER:
        counts = collections.Counter()
        for name, test, declared, place in items:
            if mode not in declared:
                continue
            path = out / "tests" / mode / f"{name.replace('/', '.')}.json"
            row = corpus.load(path) if path.exists() else None
            outcome, axioms = classed(row, place), []
            counts[outcome] += 1
            if outcome == "excluded":
                outcome += ": " + place.split(": ", 1)[1]
            elif row and row["outcome"] != "success":
                why = f"{row['step']}: {row['reason']}" if "reason" in row else f"status {row['status']}"
                why = re.sub(r"\S*/(?=(tests|library|bazel-bin)/)", "", why)
                outcome += ": " + " ".join(why.split())[:160]
            elif outcome == "success with assumptions":
                axioms = row.get("assumes") or test["binary"].get("axioms") or []
            seconds = f"{sum(it['seconds'] for it in row['spent']):.1f}" if row and row.get("spent") else "-"
            lines.append([name, mode, outcome, ", ".join(axioms) or "-", seconds])
        print(f"{mode}: {sum(counts.values())} labels = " + " + ".join(
            f"{counts[it]} {it}" for it in CLASSES if counts[it]))
    with open(out / "results/verdicts.tsv", "w", encoding="utf-8") as file:
        file.write("test\tlevel\toutcome\taxioms\tseconds\n" + "".join("\t".join(it) + "\n" for it in lines))
    about = {}
    for name, key in (("about", None), ("more-libraries", "more_library_theorems"), ("controls", "refused_controls")):
        path = out / f"{name}.json"
        if path.exists():
            found = json.loads(path.read_text())
            if name == "controls":
                found = {name: refusal(said) for name, said in found.items()}
            about |= {key: found} if key else found
    (out / "results/verdicts-about.json").write_text(json.dumps(about, indent=1, ensure_ascii=False) + "\n")


def plan(out, items, modes):
    """What a run would ask for, what is left of it, and the table of what is there."""
    places = collections.Counter(it[3] for it in items)
    for place, count in sorted(places.items()):
        print(f"{count:5} {place}")
    asked = [it for it in items if not it[3].startswith("excluded")]
    for mode in modes:
        here = [it for it in asked if mode in it[2]]
        done = sum((out / "tests" / mode / f"{it[0].replace('/', '.')}.json").exists() for it in here)
        print(f"{mode}: {len(here)} programs to ask, {done} done, {len(here) - done} left")
    report(out, items)


def sha256(path):
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--only")
    parser.add_argument("--modes", nargs="+", default=list(ORDER), choices=list(MODES))
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--memory", type=float, default=3.0, help="GB that one step may take")
    parser.add_argument("--revision", help="the workspace's commit, for the record")
    parser.add_argument("--plan", action="store_true")
    args = parser.parse_args()
    if not args.plan and not args.revision:
        parser.error("--revision is needed")
    if not args.plan and (platform.system() != "Linux" or platform.machine() != "aarch64"):
        raise SystemExit("this runs on ARM64 Linux")
    workspace, out = args.workspace.resolve(strict=True), args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    suite = mac.Suite(workspace)
    for test in suite.tests.values():
        for it in ("input", "output"):
            if test["rule"].get(it):
                suite.fixture(test["package"], test["rule"][it])
    items = list(eligible(suite, linux.inventory(suite, False)))
    if args.plan:
        return plan(out, items, args.modes)
    kit = Kit(workspace, out, suite, args.memory)
    about = {"revision": args.revision, "compiler_version": one_compiler(kit.compiler, kit.library, out / "control"),
             "compiler": sha256(kit.compiler), "library_theorems": {
                 name: sha256(kit.library / name / f"{name}.theorem") for name in LIBRARIES},
             "kernel": platform.release(),
             "page_size": os.sysconf("SC_PAGESIZE"), "runs": args.runs,
             "refused_limits": mac.refused(suite)}
    mac.same_place(out, "about.json", about)
    (out / "build/crates").mkdir(parents=True, exist_ok=True)
    kit.builder = linux.Builder(kit.compiler, out / "build", suite, "gcc", "rustc")
    # Kept beside about.json, which must stay as it was for a run to go on.
    (out / "more-libraries.json").write_text(json.dumps(
        {name: sha256(kit.library / name / f"{name}.theorem") for name in MORE_LIBRARIES
         if (kit.library / name / f"{name}.theorem").is_file()}, indent=1) + "\n")
    controls = {}
    for name in CONTROLS:
        said = control(kit, suite, out / "control", (HERE / "controls" / f"{name}.rt").read_text())
        if said is None:
            raise SystemExit(f"control: {name} was ACCEPTED")
        controls[name] = " ".join(said.split())[:400]
        print(f"control: {name} was refused:", controls[name], flush=True)
    (out / "controls.json").write_text(json.dumps(controls, indent=1, ensure_ascii=False) + "\n")
    def one(item, mode):
        name, test, modes, place = item
        if mode not in modes:
            return
        paths = {mode: out / "tests" / mode / f"{name.replace('/', '.')}.json"}
        if paths[mode].exists():
            return
        free = shutil.disk_usage(out).free / 1e9
        if free < FREE_GB:
            raise SystemExit(f"stopped: {free:.1f} GB free, under {FREE_GB}")
        work = out / "work" / name.replace("/", ".")
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        try:
            crate, spent = kit.program(test, work)
            shared = None
        except (Refused, levels.Failed, ValueError, KeyError, OSError) as error:
            shared = error.args if isinstance(error, (Refused, levels.Failed)) else (type(error).__name__, str(error))
        for mode, path in paths.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists():
                continue
            row = {"test": name, "mode": mode}
            if shared:
                row |= {"outcome": "not accepted", "step": shared[0], "reason": shared[1]}
            else:
                row["spent"] = list(spent)
                try:
                    program, cost, assumes = kit.verdict(test, crate, mode, work)
                    row["spent"].append(cost)
                    if assumes:
                        row["assumes"] = assumes
                except (Refused, levels.Failed) as error:
                    row |= {"outcome": "not accepted", "step": error.args[0], "reason": error.args[1]}
                else:
                    script = suite.script(test, program)
                    runs = [mac.execute(script) for _ in range(args.runs)]
                    passed = sum(it["passed"] for it in runs)
                    row |= {"outcome": "success" if passed == len(runs) else "runtime failure", "passed": passed,
                            "status": next((it for it in runs if not it["passed"]), runs[0])["status"],
                            "executable": corpus.digest(program.read_bytes())}
            kit.unchanged()
            levels.save(path, row)
            took = " ".join(f"{it['step']}={it['seconds']}s/{it['megabytes']}MB" for it in row.get("spent", ()))
            said = row.get("reason", "").splitlines()[0][:200] if row.get("reason") else ""
            print(mode, name, row["outcome"], row.get("step", ""), said, took, flush=True)
        shutil.rmtree(work, ignore_errors=True)

    todo = [it for it in items if not it[3].startswith("excluded") and (not args.only or re.search(args.only, it[0]))]
    for mode in args.modes:
        with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
            waiting = [pool.submit(one, it, mode) for it in todo]
            try:
                for done in concurrent.futures.as_completed(waiting):
                    done.result()
            except BaseException:
                pool.shutdown(cancel_futures=True)
                raise
        report(out, items)


if __name__ == "__main__":
    main()
