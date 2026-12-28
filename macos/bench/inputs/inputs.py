#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""How far the comparison of Rust, Blood and Rattle depends on the inputs.

  python3 -B macos/bench/inputs/inputs.py build PROGRAMS --kit PREFIX --fetch-blood
  python3 -B macos/bench/inputs/inputs.py check PROGRAMS
  python3 -B macos/bench/inputs/inputs.py time PROGRAMS -o TIMES.json
  python3 -B macos/bench/inputs/inputs.py report TIMES.json ...

build   inputs.rs with rustc and each Rattle generator, and blood/inputs.blood, on a Mac
check   that all programs print the same results for every case and seed, and both sorts too
time    rounds of every case and seed in every program, on a quiet Mac
report  the tables from one or more records. It needs no Mac.
"""

import argparse
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "workloads"), str(HERE.parent), str(HERE.parents[1] / "observe")]
import bench  # noqa: E402
import common  # noqa: E402
import hosted  # noqa: E402
import run  # noqa: E402

SEEDS = (11, 2718, 31415)
SORTS = ("random", "few", "nearly", "rising", "falling")
# Each kind of work with its kinds of input, and its sizes with how often one repeat does the work.
CASES = {
    "heap": (SORTS, {10_000: 30, 100_000: 3, 1_000_000: 1}),
    "library": (SORTS, {10_000: 30, 100_000: 3, 1_000_000: 1}),
    "small": (("even", "skewed", "runs"), {10_000: 100, 300_000: 4, 10_000_000: 1}),
    "large": (("even", "skewed", "runs"), {10_000: 100, 300_000: 4, 10_000_000: 1}),
    "sum": (("whole", "wide", "tiny"), {10_000: 100, 300_000: 4, 10_000_000: 1}),
    "matrix": (("unit",), {32: 100, 128: 4, 384: 1}),
    "bodies": (("unit",), {5: 80_000, 40: 1250, 320: 20}),
}
WHAT = {"heap": "heap sort, keys", "library": "library's sort, keys",
        "small": "histogram of 256, keys", "large": "histogram of 2^20, keys",
        "sum": "sum and squares, floats", "matrix": "matrix product, rows",
        "bodies": "a million pairs, bodies"}
# A process repeats all of it, and its median counts. The baseline takes 5 to 40 times as long.
REPEATS = {"baseline": 1}
USUAL = 3
PROGRAMS = ("rust", "checked", "blood", "baseline", "quick", "O3")
LINE = re.compile(r"(\d+) (\d+) (\d+)")


def cells():
    """(work, kind, size, times) of every case."""
    return [(work, kind, size, times) for work, (kinds, sizes) in CASES.items()
            for kind in kinds for size, times in sizes.items()]


def build(arguments):
    """The programs in a new folder, with a record of what made them."""
    folder = arguments.programs.resolve()
    folder.mkdir(parents=True)
    prefix = Path(arguments.kit).resolve()
    host = prefix / "bin/rattle-host"
    common.need(host.is_file(), f"{prefix} has no bin/rattle-host")
    made = {"host": common.host(), "rattle-host": bench.digest(host),
            "rustc": common.run("rustc", "-V").strip(), "left to the baseline": {}, "programs": {}}
    with common.scratch() as scratch:
        for name in PROGRAMS:
            if name == "blood":
                if not arguments.fetch_blood and not arguments.blood_archive:
                    continue
                program, found = bench.build_blood(arguments, scratch, False, HERE / "blood",
                                                   run.BLOOD)
                made["blood"] = f"{found['compiler']}, {' '.join(found['flags'])}"
            elif name in run.RUST:
                program = scratch / name
                common.run("rustc", "--edition", "2024", "-C", "opt-level=3", *run.RUST[name],
                           f"--remap-path-prefix={HERE}=.", HERE / "inputs.rs", "-o", program)
            else:
                work = scratch / f"build-{name}"
                work.mkdir()
                notes = hosted.build(prefix, HERE / "inputs.crates", work / "image.s",
                                     run.BUILDS[name][0], "macos", notes=True, inside=True)
                program = hosted.link(work / "image.s", scratch / name)
                if name != "baseline":
                    made["left to the baseline"][name] = sorted(set(re.findall(
                        r"note: `(.+?)`.* is left to the baseline generator", notes)))
            (folder / name).write_bytes(program.read_bytes())
            (folder / name).chmod(0o755)
            made["programs"][name] = {"sha256": bench.digest(folder / name),
                                      "bytes": (folder / name).stat().st_size}
    (folder / "made.json").write_text(json.dumps(made, indent=1) + "\n")
    print(json.dumps(made, indent=1))


def once(program, work, kind, size, seed, times, repeats):
    """The result, and for each repeat the nanoseconds of making the input and of the work."""
    done = subprocess.run([program, work, kind, str(size), str(seed), str(times),
                           str(repeats)], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=1800)
    where = f"{Path(program).name} {work} {kind} {size} {seed}"
    common.need(done.returncode == 0, f"{where} ended with {done.returncode}: {done.stderr[-500:]}")
    lines = [LINE.fullmatch(line) for line in done.stdout.splitlines()]
    common.need(len(lines) == repeats and all(lines), f"{where} printed {done.stdout[:200]}")
    results = {line[1] for line in lines}
    common.need(len(results) == 1, f"{where}: its repeats differ: {results}")
    return results.pop(), [(int(line[2]), int(line[3])) for line in lines]


def programs_in(folder):
    made = json.loads((folder / "made.json").read_text())
    found = {}
    for name, it in made["programs"].items():
        found[name] = folder.resolve() / name
        common.need(bench.digest(found[name]) == it["sha256"], f"{name} isn't the program built")
    return made, found


def check(programs):
    """The results of every case and seed, which have to be the same in all programs."""
    results = {}
    for work, kind, size, times in cells():
        for seed in SEEDS:
            lines = {name: once(program, work, kind, size, seed, times, 1)[0]
                     for name, program in programs.items()}
            common.need(len(set(lines.values())) == 1,
                        f"{work} {kind} {size} {seed}: the results differ: {lines}")
            results[work, kind, size, seed] = next(iter(lines.values()))
    for (work, kind, size, seed), line in results.items():
        if work == "heap":
            common.need(line == results["library", kind, size, seed],
                        f"the two sorts of {kind} {size} {seed} differ")
        others = [results[work, kind, size, it] for it in SEEDS if it != seed]
        common.need(line not in others, f"{work} {kind} {size}: two seeds give the same")
    return results


def short(number):
    """Four digits are more than the clock is good for."""
    return int(float(f"{number:.4g}"))


def summary(samples):
    """Medians of making and of working, and the slowest work, in nanoseconds."""
    return [short(statistics.median(it[0] for it in samples)),
            short(statistics.median(it[1] for it in samples)), short(max(it[1] for it in samples))]


def measure(programs, results, rounds, limit, patience, save):
    """Rounds of every case and seed. Only those that start and end at a low load are kept."""
    names, kept, dropped = list(programs), [], 0
    while len(kept) < rounds and dropped <= rounds:
        before, runs = run.wait_for_quiet(limit, patience), []
        turn = len(kept) + dropped
        for at, (work, kind, size, times) in enumerate(cells()):
            for seed in SEEDS:
                shift = (turn + at) % len(names)
                found = {}
                for name in names[shift:] + names[:shift]:
                    line, samples = once(programs[name], work, kind, size, seed, times,
                                         REPEATS.get(name, USUAL))
                    common.need(line == results[work, kind, size, seed],
                                f"{name} {work} {kind} {size} {seed} prints {line} now")
                    found[name] = summary(samples)
                runs.append([found[name] for name in names])
        after = run.load()
        if after <= limit:
            kept.append({"load": [round(before, 2), round(after, 2)], "runs": runs})
        else:
            dropped += 1
        print(f"round {turn + 1}: load {before:.2f} to {after:.2f}, {len(kept)} kept", flush=True)
        save(kept, dropped)
    common.need(kept, f"all {dropped} rounds ended at a load above {limit}")


def time_all(arguments):
    made, programs = programs_in(arguments.programs)
    host = common.host()
    results = check(programs)
    print(f"{len(results)} inputs give the same result in {', '.join(programs)}", flush=True)

    def save(kept, dropped):
        arguments.output.write_text(json.dumps(
            {"host": host, "made": made, "names": list(programs), "seeds": SEEDS,
             "cells": cells(), "each": ["ns making", "ns working", "ns slowest work"],
             "results": list(results.values()), "left out": dropped, "rounds": kept},
            separators=(",", ":")) + "\n")

    measure(programs, results, arguments.rounds, arguments.quiet, arguments.patience, save)


class Record:
    """One machine's rounds: `made`, `worked` and `slowest` by program, case and seed."""

    def __init__(self, data):
        self.data, self.names = data, data["names"]
        self.made, self.worked, self.slowest = {}, {}, {}
        inputs = [(work, kind, size, seed) for work, kind, size, _ in data["cells"]
                  for seed in data["seeds"]]
        self.times = {(work, kind, size): times for work, kind, size, times in data["cells"]}
        for it in data["rounds"]:
            common.need(len(it["runs"]) == len(inputs), "a round lacks some inputs")
            for case, row in zip(inputs, it["runs"]):
                for name, values in zip(self.names, row):
                    for table, value in zip((self.made, self.worked, self.slowest), values):
                        table.setdefault((name, *case), []).append(value)
        self.inputs = inputs

    def over(self, name, case, table=None, rounds=slice(None)):
        """The median ratio to Rust in the same round."""
        table = table or self.worked
        ours, rust = table[(name, *case)][rounds], table[("rust", *case)][rounds]
        return statistics.median(a / b for a, b in zip(ours, rust))


def spread(values):
    return max(values) / min(values)


def outliers(values):
    """The places of the values that are far from their median: 5 times the usual distance and 5%."""
    middle = statistics.median(values)
    usual = 1.4826 * statistics.median(abs(it - middle) for it in values)
    return [at for at, it in enumerate(values) if abs(it - middle) > max(5 * usual, 0.05 * middle)]


def changes(record, name):
    """By how much the ratio to Rust changes with each thing, everything else being the same.

    The first is a control: the same input, with the rounds in three parts. It shows what three
    measurements of one thing differ by, so a change of seed has to exceed it to mean anything."""
    thirds = [slice(at, None, 3) for at in range(3)]
    found = {"nothing": {case: spread([record.over(name, case, rounds=it) for it in thirds])
                         for case in record.inputs}}
    groups = {"seed": {}, "size": {}, "kind": {}}
    for case in record.inputs:
        work, kind, size, seed = case
        ratio = record.over(name, case)
        groups["seed"].setdefault((work, kind, size), {}).setdefault(seed, []).append(ratio)
        groups["size"].setdefault((work, kind), {}).setdefault(size, []).append(ratio)
        groups["kind"].setdefault((work, size), {}).setdefault(kind, []).append(ratio)
    for what, group in groups.items():
        found[what] = {key: spread([statistics.median(it) for it in by.values()])
                       for key, by in group.items() if len(by) > 1}
    return found


def report(records, say):
    names = [it for it in records[0].names if it != "rust"]
    common.need(all(it.names == records[0].names and it.inputs == records[0].inputs
                    for it in records), "the records don't have the same programs and inputs")
    for at, it in enumerate(records):
        loads = [load for one in it.data["rounds"] for load in one["load"]]
        say(f"{chr(97 + at)}: {it.data['host']}, {len(it.data['rounds'])} rounds at a load of "
            f"{min(loads)} to {max(loads)}, {it.data['left out']} left out")
    say(f"seeds {', '.join(map(str, records[0].data['seeds']))}. {len(records[0].inputs)} inputs, "
        "the same result in every program")

    def table(title, head, rows, width=20):
        say()
        say(title)
        say(f"{'':25}{'kind':8}{'size':>10}" + "".join(f"{it:>{width}}" for it in head))
        for (work, kind, size), row in rows:
            say(f"{WHAT[work]:25}{kind:8}{size:>10}" + "".join(f"{it:>{width}}" for it in row))

    def ratios(name, cell, table):
        found = [it.over(name, (*cell, seed), getattr(it, table))
                 for it in records for seed in it.data["seeds"]]
        return f"{statistics.median(found):.2f} ({min(found):.2f}-{max(found):.2f})"

    def rust(cell, table):
        return statistics.median(value for it in records for seed in it.data["seeds"]
                                 for value in getattr(it, table)[("rust", *cell, seed)])

    shown = [tuple(it[:3]) for it in records[0].data["cells"]]
    table("The work alone, over Rust's in the same round: median (least-most of the medians by "
          "seed and machine)", ["Rust, us", *names],
          [(cell, [f"{rust(cell, 'worked') / 1000:.1f}", *(ratios(n, cell, "worked") for n in names)])
           for cell in shown])
    table("Making the input, over Rust's", ["Rust, us", *names],
          [(cell, [f"{rust(cell, 'made') / 1000:.1f}", *(ratios(n, cell, "made") for n in names)])
           for cell in shown])

    def both(name, cell):
        found = []
        for it in records:
            for seed in it.data["seeds"]:
                case = (*cell, seed)
                ours, its = ([a + b for a, b in zip(it.made[(n, *case)], it.worked[(n, *case)])]
                             for n in (name, "rust"))
                found.append(statistics.median(a / b for a, b in zip(ours, its)))
        return f"{statistics.median(found):.2f}"

    table("If the input were not timed apart: its share of Rust's time, and making and working "
          "together over Rust's", ["share", *names],
          [(cell, [f"{rust(cell, 'made') / (rust(cell, 'made') + rust(cell, 'worked')):.0%}",
                   *(both(n, cell) for n in names)]) for cell in shown], 11)

    say()
    say("By what factor the ratio to Rust changes with one thing alone: median, nine in ten, most")
    say(f"{'':12}{'':12}" + "".join(f"{it:>24}" for it in names))
    for at, record in enumerate(records):
        found = {name: changes(record, name) for name in names}
        for what in ("nothing", "seed", "size", "kind"):
            shown_ = []
            for name in names:
                values = sorted(found[name][what].values())
                shown_.append(f"{statistics.median(values):.2f}  "
                              f"{values[int(0.9 * (len(values) - 1))]:.2f}  {values[-1]:.2f}")
            say(f"{chr(97 + at):4}{what:20}" + "".join(f"{it:>24}" for it in shown_))
    if len(records) > 1:
        shown_ = []
        for name in names:
            values = sorted(spread([it.over(name, case) for it in records])
                            for case in records[0].inputs)
            shown_.append(f"{statistics.median(values):.2f}  "
                          f"{values[int(0.9 * (len(values) - 1))]:.2f}  {values[-1]:.2f}")
        say(f"{'':4}{'machine':20}" + "".join(f"{it:>24}" for it in shown_))
    for what in ("seed", "size", "kind"):
        say()
        say(f"The largest changes with the {what}")
        for name in names:
            found = [changes(it, name)[what] for it in records]
            worst = sorted(found[0], key=lambda key: -min(it[key] for it in found))[:3]
            say(f"  {name:10}" + "; ".join(
                f"{' '.join(map(str, key))}: {min(it[key] for it in found):.2f}" for key in worst))

    say()
    say("Runs far from the median of the same program, input and machine (5 times the usual "
        "distance and 5%)")
    say(f"{'':8}{'program':10}{'runs':>8}{'far':>7}{'slower':>8}{'faster':>8}{'most':>8}"
        f"{'spread, median':>16}{'nine in ten':>13}")
    worst = []
    for at, it in enumerate(records):
        by_round = [0] * len(it.data["rounds"])
        for name in it.names:
            far, slower, ranges, most, runs = 0, 0, [], 1.0, 0
            for case in it.inputs:
                values = it.worked[(name, *case)]
                middle = statistics.median(values)
                runs += len(values)
                ranges.append((max(values) - min(values)) / middle)
                for place in outliers(values):
                    far += 1
                    slower += values[place] > middle
                    by_round[place] += 1
                    factor = values[place] / middle
                    most = max(most, factor, 1 / factor)
                    worst.append((max(factor, 1 / factor), factor, chr(97 + at), name, case,
                                  place + 1))
            ranges.sort()
            say(f"{chr(97 + at):8}{name:10}{runs:>8}{far:>7}{slower:>8}{far - slower:>8}{most:>8.2f}"
                f"{statistics.median(ranges):>16.1%}{ranges[int(0.9 * (len(ranges) - 1))]:>13.1%}")
        say(f"{chr(97 + at):8}by round: {' '.join(map(str, by_round))}")
    say()
    say("The farthest")
    for _, factor, machine, name, case, place in sorted(worst, reverse=True)[:12]:
        say(f"  {factor:.2f} times the median: {machine}, round {place}, {name}, "
            f"{' '.join(map(str, case))}")
    say()
    say("Slowest repeat over the median repeat of the same process: median, nine in ten, most")
    for at, it in enumerate(records):
        for name in it.names:
            found = sorted(a / b for key, values in it.slowest.items() if key[0] == name
                           for a, b in zip(values, it.worked[key]))
            say(f"{chr(97 + at):8}{name:10}{statistics.median(found):>8.2f}"
                f"{found[int(0.9 * (len(found) - 1))]:>8.2f}{found[-1]:>8.2f}")
    say()
    made = records[0].data["made"]
    say(f"built on {made['host']} with {made['rustc']}, {made.get('blood', 'no Blood')} and "
        f"rattle-host {made['rattle-host'][:12]}, unproved")
    for name, left in made["left to the baseline"].items():
        say(f"{name} left to the baseline: {', '.join(left) or 'nothing'}")
    for name, it in made["programs"].items():
        say(f"  {name:10}{it['bytes']:>10} bytes, SHA-256 {it['sha256']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    actions = parser.add_subparsers(dest="action", required=True)
    make = actions.add_parser("build")
    make.add_argument("programs", type=Path, help="a new folder")
    make.add_argument("--kit", required=True, help="Mac compiler prefix with bin/rattle-host")
    blood = make.add_mutually_exclusive_group()
    blood.add_argument("--blood-archive", type=Path, help="the pinned Mac archive")
    blood.add_argument("--fetch-blood", action="store_true", help=f"download Blood {bench.BLOOD}")
    actions.add_parser("check").add_argument("programs", type=Path)
    timing = actions.add_parser("time")
    timing.add_argument("programs", type=Path)
    timing.add_argument("--rounds", type=int, default=12, help="rounds that count")
    timing.add_argument("--quiet", type=float, default=2.5, help="the most load allowed")
    timing.add_argument("--patience", type=float, default=25, help="minutes to wait for it")
    timing.add_argument("-o", "--output", type=Path, required=True)
    actions.add_parser("report").add_argument("records", type=Path, nargs="+")
    arguments = parser.parse_args()
    try:
        if arguments.action == "build":
            build(arguments)
        elif arguments.action == "check":
            made, programs = programs_in(arguments.programs)
            print(f"{len(check(programs))} inputs give the same result in {', '.join(programs)}")
        elif arguments.action == "time":
            time_all(arguments)
        else:
            report([Record(json.loads(it.read_text())) for it in arguments.records],
                   lambda line="": print(line.rstrip()))
    except common.Failed as failure:
        sys.exit(f"FAIL: {failure}")


if __name__ == "__main__":
    main()
