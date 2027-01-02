#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run upstream's program tests on ARM64 Linux, the inventory of macos/suite, with the baseline generator, Quick and O3.

  run.py --rattle PATH OUT [--only REGEX] [--modes ...] [--jobs 2]

Each program is built without a proof, and checked by upstream's own script: exit status and every byte of stdout,
three times. Programs that call C or Rust are linked with gcc and rustc into an image, as Bazel's rules do.
`OUT` keeps one file per test and mode, so a later run goes on. The tables go to OUT/results.
"""
import argparse, collections, concurrent.futures, csv, json, os, platform, shutil, subprocess, sys, threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parents[1] / "macos/suite"))
import suite as mac
from suite import corpus, levels

MODES = levels.LEVELS
ARCH = "needs an x86-64 processor"
RESOURCE = "over 2 GiB of code or constants: more memory and disk than this run is given (--large runs them)"
# Beyond the limits of this run for what they build or need, by their BUILD files: a 5 GB executable, and 22 GB
# of memory.
HEAVY = {"ffi/large:large": "its executable takes over 5 GB", "ffi/large_values:large_values": "takes about 22 GB of memory"}
FIELDS = ("test", "kind", "outcome", "class", "status", "passed", "stdout_bytes", "stdout_sha256", "reason")


def inventory(suite, large):
    """Every test label with its modes, and why it isn't run here."""
    for name, test in suite.tests.items():
        # The rule that builds the program. `test["rule"]` is the one that runs it.
        rule = test["rule"] if test["excluded"] == mac.CRATE else suite.files.packages[test["package"]][test["name"]]
        why = test["excluded"]
        test["binary"] = rule
        if why == mac.X86:
            yield name, test, "architecture", tuple(MODES), ARCH
        elif why == mac.HUGE:
            yield name, test, "program", mac.modes(rule), None if large else RESOURCE
        elif why == mac.CRATE:
            yield name, test, "crate tests", tuple(MODES), None
        elif rule["kind"] == "rattle_join":
            fixed = ("o3",) if rule.get("o3") else ("baseline",) if rule.get("baseline") else tuple(MODES)
            yield name, test, "joined", fixed, None
        else:
            heavy = None if large else HEAVY.get(name)
            yield name, test, "hosted" if why == mac.HOSTED else "program", mac.modes(rule), heavy


def call(step, words, cwd=None):
    done = subprocess.run([str(it) for it in words], cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, timeout=1800)
    if done.returncode:
        raise levels.Failed(step, done.stderr.decode(errors="replace").strip()[:4000] or f"status {done.returncode}")
    return done.stdout


class Builder(mac.Builder):
    """The Mac suite's steps, with Linux's link, and the foreign code that a program brings."""

    def __init__(self, compiler, out, suite, cc, rustc):
        super().__init__(compiler, out, suite)
        self.cc, self.rustc, self.foreign = cc, rustc, out / "foreign"
        self.foreign.mkdir(exist_ok=True)
        self.foreign_lock = threading.RLock()

    # Foreign code, as bazel/foreign.bzl builds it

    def rule(self, package, label):
        # A label with no colon and no `//` names a target of the same package.
        package, name = mac.resolve(package, label if ":" in label or "//" in label else ":" + label)
        with self.suite.reading:
            return package, name, self.suite.files.read(package)[name]

    def slug(self, package, name):
        return f"{package.replace('/', '.')}+{name}"

    def c_library(self, package, label):
        """The words that link one cc_library or rust_library."""
        package, name, rule = self.rule(package, label)
        if rule["kind"] == "alias":
            return self.c_library(package, rule["actual"])
        if rule["kind"] == "rattle_exports":
            raise levels.Failed("foreign", "exports as a dependency")
        folder, source = self.foreign / self.slug(package, name), self.suite.files.root / package
        with self.foreign_lock:
            done = folder / "made.json"
            if done.exists():
                return corpus.load(done)
            folder.mkdir(exist_ok=True)
            if rule["kind"] == "cc_library":
                objects = []
                for it in rule["srcs"]:
                    if it.endswith((".c", ".S", ".cc", ".cpp")):
                        objects.append(folder / (Path(it).stem + ".o"))
                        # The reader takes a `select`'s default, which is x86-64's. Their AArch64 choice is `small`.
                        copts = ["-mcmodel=small" if word == "-mcmodel=medium" else word
                                 for word in rule.get("copts", ())]
                        call("cc", [self.cc, "-fPIC", *copts, "-iquote", self.suite.files.root, "-c",
                                    source / it, "-o", objects[-1]])
                call("ar", ["ar", "rcs", folder / f"lib{folder.name}.a", *objects])
                kind = "static:+whole-archive" if rule.get("alwayslink") else "static"
                made = {"native": [str(folder)], "link": [f"{kind}={folder.name}"], "extern": []}
            elif rule["kind"] == "rust_library":
                made = {"native": [], "link": [], "extern": [[name.replace(".", "_"), str(self.rlib(
                    folder, name.replace(".", "_"), source / rule["srcs"][0], rule.get("edition", "2024"), []))]]}
            else:
                raise levels.Failed("foreign", f"no rule for {rule['kind']}")
            levels.save(done, made)
        return made

    def rlib(self, folder, name, source, edition, flags):
        made = folder / f"lib{name}.rlib"
        call("rustc", [self.rustc, "--edition", edition, "--crate-type", "rlib", "--crate-name", name,
                       "-Cpanic=unwind", *flags, source, "-o", made])
        return made

    def shims(self, package, name):
        """The Rust crate of one Rattle crate's `extern` blocks, with the libraries that define them, or None."""
        with self.suite.reading:
            rule = self.suite.files.read(package)[name]
        if rule.get("cc_deps") is None and rule.get("rust_deps") is None:
            return None
        crate = self.suite.crate(package, name)
        crate_id = name.replace(".", "_") + "_shims"
        folder = self.foreign / (self.slug(package, name) + ".shims")
        with self.foreign_lock:
            done = folder / "made.json"
            if done.exists():
                return corpus.load(done)
            folder.mkdir(exist_ok=True)
            below = [self.c_library(package, it) for it in (*(rule.get("cc_deps") or ()), *(rule.get("rust_deps") or ()))]
            self.step("shims", crate, folder / "shims.rs", *self.interfaces(crate), crate.root)
            flags = [word for it in below for path in it["native"] for word in ("-L", f"native={path}")]
            flags += [word for it in below for lib in it["link"] for word in ("-l", lib)]
            flags += [word for it in below for other, path in it["extern"] for word in ("--extern", f"{other}={path}")]
            rlib = self.rlib(folder, crate_id, folder / "shims.rs", "2024", flags)
            made = {"name": crate_id, "rlib": str(rlib),
                    "search": sorted({str(Path(path).parent) for it in below for _, path in it["extern"]})
                    + [path for it in below for path in it["native"]]}
            levels.save(done, made)
        return made

    def root_source(self, shims, imports):
        lines = ["#![no_main]", f'#[link(name = "{imports.name}", kind = "static", modifiers = "+verbatim")] '
                 'unsafe extern "C" {}'] if imports else []
        return "\n".join(lines + [f"extern crate {it['name']};" for it in shims]) + "\n"

    def rust_image(self, work, shims, imports, output, kind="bin", source=None, extra=()):
        flags = [word for it in shims for word in ("--extern", f"{it['name']}={it['rlib']}", "-L",
                                                   f"dependency={Path(it['rlib']).parent}")]
        flags += [word for it in shims for path in it["search"] for word in ("-L", path)]
        if imports:
            flags += ["-L", f"native={imports.parent}"]
        if source is None:
            source = work / f"{output.name}.root.rs"
            source.write_text(self.root_source(shims, imports))
        call("rustc", [self.rustc, "--edition", "2024", "--crate-type", kind, "--crate-name", "image",
                       *flags, *extra, source, "-o", output])

    def imports(self, crate, objects, output):
        self.step("imports", crate, output, *objects)

    def objects(self, test, crate, mode, work):
        """The objects of a crate and of every crate below it, and the shims of those that call out."""
        below = self.suite.below(crate)
        for it in crate.deps:
            self.prepare(self.suite.crate(*it), mode)
        if mode != "baseline":
            self.front(crate, work)
        said, refusal = self.object(crate, mode, work / "program.object", work / "program.bodies")
        shims = [made for made in (self.shims(*it.key) for it in (*below, crate)) if made]
        return [work / "program.object", *(self.part(it, mode) for it in below)], shims, refusal

    def exports(self, test, label, mode, work):
        """`rattle_exports`: a library's imports and foreign code, for an image whose `main` isn't Rattle's."""
        package, name, rule = self.rule(test["package"], label)
        library = self.suite.crate(*mac.resolve(package, rule["crate"]))
        below = self.suite.below(library)
        for it in (*below, library):
            self.prepare(it, mode)
        objects = [self.part(it, mode) for it in (library, *below)]
        self.imports(library, objects, work / "imports.o")
        shims = [made for made in (self.shims(*it.key) for it in (*below, library)) if made]
        self.rust_image(work, shims, None, work / "libforeign.a", "staticlib")
        return [work / "imports.o", "-Wl,--start-group", work / "libforeign.a", "-Wl,--end-group",
                "-lgcc_s", "-lutil", "-lrt", "-lpthread", "-lm", "-ldl", "-lc", "-Wl,-z,nodelete"], shims, objects

    def join_image(self, test, label, mode, work):
        package, name, rule = self.rule(test["package"], label)
        image = work / "image"
        if rule["kind"] == "cc_binary":
            words, options = [], list(rule.get("linkopts", ()))
            if rule.get("linkshared"):
                options.append("-shared")
            for it in rule["deps"]:
                words += self.exports({"package": package}, it, mode, work)[0]
            if {"-static", "-static-pie"} & set(options):  # libgcc_s is only a shared object
                words = ["-lgcc_eh" if it == "-lgcc_s" else it for it in words]
            call("cc", [self.cc, *options, "-pthread", *(self.suite.files.root / package / it for it in rule["srcs"]),
                        *words, "-o", image])
        elif rule["kind"] == "rust_binary":
            link = []
            for it in rule["link_deps"]:
                words = self.exports({"package": package}, it, mode, work)[0]
                link += [f"-Clink-arg={word}" for word in words]
            self.rust_image(work, [], None, image, source=self.suite.files.root / package / rule["srcs"][0], extra=link)
        else:
            raise levels.Failed("image", f"no rule for {rule['kind']}")
        return image

    def program(self, test, mode, work):
        elf = work / "program"
        rule = test["binary"]
        if rule["kind"] == "rattle_join":
            package, name = mac.resolve(test["package"], rule["crate"])
            crate = self.suite.crate(package, name)
            image = self.join_image(test, rule["image"], mode, work)
            for it in (*self.suite.below(crate), crate):
                self.prepare(it, mode)
            objects = [self.part(it, mode) for it in (crate, *self.suite.below(crate))]
            sizes, refusal = [], None
        else:
            crate = self.suite.crate(test["package"], test["name"])
            objects, shims, refusal = self.objects(test, crate, mode, work)
            sizes, image = crate.sizes, None
            if rule.get("cc_deps") is not None or rule.get("rust_deps") is not None:
                self.imports(crate, objects, work / "imports.o")
                image = work / "image"
                self.rust_image(work, shims, work / "imports.o", image)
        if rule.get("foreign_stack"):
            sizes = [*sizes, "--foreign-stack", str(rule["foreign_stack"])]
        self.step("link", crate, elf, "--unproved", *(["--image", image] if image else []), *objects, *sizes)
        return elf, {"second_try": refusal}


class TestBuilder:
    """The harnesses of a `rattle_test`, as bazel/rules.bzl declares them."""

    def __init__(self, builder, suite):
        self.builder, self.suite = builder, suite

    def build(self, test, mode, work):
        with self.suite.reading:
            rules = self.suite.files.read(test["package"])
        rule = test["rule"]
        package, name = mac.resolve(test["package"], rule["crate"])
        library = self.suite.crate(package, name)
        builder = self.builder
        for it in library.deps:
            builder.prepare(self.suite.crate(*it), mode)
        with self.suite.reading:
            declared = self.suite.files.read(package)[name]
        more = [self.suite.crate(*mac.resolve(package, it)) for it in declared.get("test_deps", ())]
        for it in more:
            builder.prepare(it, mode)
        keys = list(dict.fromkeys([*library.deps, *(it.key for it in more)]))
        tested = mac.SimpleNamespace(key=(package, name + ".tests"), root=library.root, deps=keys,
                                     words=[*library.words, "--tests"], sizes=[])
        parts = builder.interfaces(tested)
        builder.step("interface", tested, work / "tests.interface", *parts, "--codegen-output", work / "tests.rtc", library.root)
        builder.step("bodies", tested, work / "tests.bodies", *parts, "--export-output", work / "tests.rtg", library.root)
        builder.step("test-list", tested, work / "test-list", *parts, library.root)
        below = self.suite.below(tested)
        bodies = [builder.part(it, levels.BODIES[mode]) for it in below] if mode != "baseline" else []
        given = ["--baseline", *parts, library.root] if mode == "baseline" else [
            *MODES[mode], work / "tests.bodies", *bodies]
        builder.step("object", tested, work / "tests.object", *given)
        harnesses = []
        for harness, root in (("plain", "plain.rt"), ("with_io", "with_io.rt")):
            # The harness depends on the tested crate, which has its tests, and on std.
            std = self.suite.crate("library/std", "std")
            builder.prepare(std, mode)
            crate = mac.SimpleNamespace(
                key=("bazel/harness", harness), root=f"bazel/harness/{root}",
                words=["--crate-name", harness], sizes=[], deps=[("library/core", "core"), ("library/std", "std")])
            extern = ["--interface", work / "tests.interface", "--codegen-interface", work / "tests.rtc"]
            own = builder.interfaces(crate) + extern
            out = work / harness
            try:
                if mode == "baseline":
                    builder.step("object", crate, out.with_suffix(".object"), "--baseline", *own, crate.root)
                else:
                    builder.step("interface", crate, out.with_suffix(".interface"), *own,
                                 "--codegen-output", out.with_suffix(".rtc"), crate.root)
                    builder.step("bodies", crate, out.with_suffix(".bodies"), *own,
                                 "--export-output", out.with_suffix(".rtg"), crate.root)
                    builder.step("object", crate, out.with_suffix(".object"), *MODES[mode], out.with_suffix(".bodies"),
                                 work / f"tests.{levels.BODIES[mode]}",
                                 *(builder.part(it, levels.BODIES[mode]) for it in
                                   {it.key: it for it in [*self.suite.below(crate), *below]}.values()))
                every = {it.key: it for it in [*self.suite.below(crate), *below]}
                builder.step("link", crate, out, "--unproved", out.with_suffix(".object"), work / "tests.object",
                             *(builder.part(it, mode) for it in every.values()))
            except levels.Failed:
                if harness == "plain":
                    raise
                out.write_text("")
            harnesses.append(out)
        script = self.suite.files.root / "bazel/run_tests.sh"
        return f'exec /bin/bash {script} {harnesses[0]} {harnesses[1]} {work / "test-list"}\n'


def classed(row, why_kind):
    """The class of a line. A pass that ends in a trap or a signal is an expected crash."""
    if row["outcome"] == "excluded":
        return {ARCH: "architecture restriction", mac.LIMIT: "refused limit"}.get(row.get("reason"), "resource restriction")
    if row["outcome"] != "pass":
        return "timeout" if why_kind == "timeout" else row["outcome"]
    return "expected crash" if why_kind.isdigit() and int(why_kind) >= 128 else "pass"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rattle", required=True, type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--only")
    parser.add_argument("--modes", nargs="+", default=list(MODES), choices=list(MODES))
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--large", action="store_true")
    parser.add_argument("--cc", default="gcc")
    parser.add_argument("--rustc", default="rustc")
    parser.add_argument("--revision", help="the commit that these sources are of, if this folder isn't a git clone")
    args = parser.parse_args()
    if platform.system() != "Linux" or platform.machine() != "aarch64":
        raise SystemExit("this runs on ARM64 Linux")
    out = args.out.resolve()
    if " " in str(out):
        raise SystemExit("upstream's script doesn't quote the program, so OUT can't have a space")
    out.mkdir(parents=True, exist_ok=True)
    (out / "crates").mkdir(exist_ok=True)
    compiler = args.rattle.resolve(strict=True)
    revision = args.revision or subprocess.run(["git", "-C", HERE, "rev-parse", "HEAD"], check=True,
                                               capture_output=True, text=True).stdout.strip()
    suite = mac.Suite()
    for test in suite.tests.values():
        for it in ("input", "output"):
            if test["rule"].get(it):
                suite.fixture(test["package"], test["rule"][it])
    without = mac.refused(suite)
    about = {"revision": revision, "compiler": corpus.digest(compiler.read_bytes()), "kernel": platform.release(),
             "page_size": os.sysconf("SC_PAGESIZE"), "machine": platform.machine(), "runs": args.runs,
             "cc": mac.version(args.cc, "--version"), "rustc": mac.version(args.rustc, "--version"),
             "refused_limits": without}
    mac.same_place(out, "about.json", about)
    builder = Builder(compiler, out, suite, args.cc, args.rustc)
    harnesses, running = TestBuilder(builder, suite), threading.Lock()
    todo = []
    items = list(inventory(suite, args.large))
    for name, test, kind, modes, why in items:
        for mode in args.modes:
            path = out / "tests" / mode / f"{name.replace('/', '.')}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            if mode in modes and not why and not path.exists() and (not args.only or mac.re.search(args.only, name)):
                todo.append((name, test, kind, mode, path))
    print(f"{len(todo)} to run", flush=True)

    def one(item):
        name, test, kind, mode, path = item
        levels.enough_disk(out, 1)
        if set(test["rule"].get("ulimits") or ()) & set(without):
            row = {"outcome": "excluded", "reason": mac.LIMIT}
        else:
            work = out / "work" / f"{mode}-{path.stem}"
            shutil.rmtree(work, ignore_errors=True)
            work.mkdir(parents=True)
            try:
                if kind == "crate tests":
                    script, row = harnesses.build(test, mode, work), {}
                else:
                    program, row = builder.program(test, mode, work)
                    script = suite.script(test, program)
            except (levels.Failed, subprocess.TimeoutExpired, ValueError, KeyError, OSError) as error:
                step, reason = error.args if isinstance(error, levels.Failed) else (type(error).__name__, str(error))
                row = {"outcome": "not built", "step": step, "reason": reason.replace(str(out), "$OUT")[:3000]}
            else:
                runs = []
                with running:  # one at a time: some tests need a port, and some count what else goes on
                    for _ in range(args.runs):
                        runs.append(mac.execute(script))
                if kind == "crate tests":
                    for it in runs:
                        it["passed"] = it["status"] == "not started" and it["passed"]
                passed = sum(it["passed"] for it in runs)
                distinct = [it for n, it in enumerate(runs) if it not in runs[:n]]
                row |= {"outcome": "pass" if passed == len(runs) else "fail", "passed": passed, "results": distinct}
            shutil.rmtree(work, ignore_errors=True)
        levels.save(path, {"test": name, "kind": kind, "mode": mode} | row)
        return row

    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        waiting = {pool.submit(one, it): it for it in todo}
        for number, done in enumerate(concurrent.futures.as_completed(waiting), 1):
            name, _, _, mode, _ = waiting[done]
            row = done.result()
            said = "" if row["outcome"] == "pass" else ": " + (row["reason"].splitlines()[0][:150] if "reason" in row
                                                              else f"status {row['results'][0]['status']}")
            print(f"{number}/{len(todo)} {mode} {name} {row['outcome']}{said}", flush=True)
    report(out, suite, items, args)


def report(out, suite, items, args):
    """One line for every label and mode, whether it ran or not, so that the counts add up to the inventory."""
    (out / "results").mkdir(exist_ok=True)
    for mode in args.modes:
        rows = []
        for name, test, kind, modes, why in items:
            if mode not in modes:
                continue
            path = out / "tests" / mode / f"{name.replace('/', '.')}.json"
            row = {"outcome": "excluded", "reason": why} if why else corpus.load(path) if path.exists() else {"outcome": "not run"}
            shows = next((it for it in row.get("results", ()) if not it["passed"]), row.get("results", [None])[0])
            line = {"test": name, "kind": kind, "outcome": row["outcome"], "reason": row.get("reason", "")}
            if shows:
                line |= {"status": shows["status"], "passed": f"{row['passed']}/{args.runs}",
                         "stdout_bytes": shows["stdout"]["bytes"],
                         "stdout_sha256": shows["stdout"]["sha256"] if shows["stdout"]["bytes"] else ""}
            line["class"] = classed(row, str(line.get("status", "")))
            rows.append(line)
        with open(out / "results" / f"{mode}.tsv", "w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file, delimiter="\t", lineterminator="\n", quoting=csv.QUOTE_NONE, quotechar=None,
                                escapechar="\\")
            writer.writerow(FIELDS)
            writer.writerows([mac.cell(it.get(key)).split("\n")[0].replace("\t", " ") for key in FIELDS] for it in rows)
        print(mode, len(rows), "labels:", dict(collections.Counter(it["class"] for it in rows)))
    shutil.copy(out / "about.json", out / "results/about.json")


if __name__ == "__main__":
    main()
