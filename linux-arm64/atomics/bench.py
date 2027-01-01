#!/usr/bin/env python3
"""Times two million contended increments with LSE atomics and with exclusive loops.

    python3 -B linux-arm64/atomics/bench.py --kit KIT --container NAME --record FILE [--runs 9]

Runs on an Apple Silicon Mac, once as a Mac program and once as a Linux program in the container,
the two modes in turn. Nothing else should be running: the load at each run is in the record. No
proof is checked.
"""
import argparse, json, os, platform, re, subprocess, sys, tempfile
from pathlib import Path

sys.dont_write_bytecode = True
import build

HERE = Path(__file__).resolve().parent
TOTAL = 2_000_000


def out(*command):
    return subprocess.run(command, capture_output=True, text=True, check=True, timeout=600).stdout.strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--kit", type=Path, required=True)
    parser.add_argument("--container", required=True)
    parser.add_argument("--record", type=Path, required=True)
    parser.add_argument("--folder", default="/tmp", help="where in the container to make a new folder")
    parser.add_argument("--runs", type=int, default=9)
    args = parser.parse_args()
    inside = ["docker", "exec", args.container]
    temporary = tempfile.TemporaryDirectory()
    work = Path(temporary.name).resolve()
    there = out(*inside, "mktemp", "-d", "-p", args.folder)
    programs = {}
    for mode in ("lse", "llsc"):
        for system, target in (("macOS", "aarch64-macos"), ("Linux", "aarch64-linux")):
            made = work / f"bench-{system}-{mode}"
            build.build(args.kit.resolve(), HERE / "bench.rt", made, target=target, atomics=mode)
            if system == "macOS":
                programs[system, mode] = [str(made)]
            else:
                out("docker", "cp", str(made), f"{args.container}:{there}/{made.name}")
                programs[system, mode] = [*inside, f"{there}/{made.name}"]
    cpu = next((line for line in out(*inside, "lscpu").splitlines() if line.startswith("Model name")), "")
    flags = out(*inside, "sh", "-c", "grep -m1 Features /proc/cpuinfo")
    record = {
        "increments": TOTAL, "threads": 8, "ordering": "SeqCst",
        "macOS": {"version": platform.mac_ver()[0], "cpu": out("sysctl", "-n", "machdep.cpu.brand_string"),
                  "model": out("sysctl", "-n", "hw.model"), "processors": os.cpu_count(),
                  "lse": out("sysctl", "-n", "hw.optional.arm.FEAT_LSE")},
        "Linux": {"kernel": out(*inside, "uname", "-r"), "cpu": " ".join(cpu.split()[2:]),
                  "processors": int(out(*inside, "nproc")), "lse": "atomics" in flags.split(),
                  "machine": "a container in a virtual machine on the same Mac"},
        "runs": [],
    }
    if record["macOS"]["lse"] != "1" or not record["Linux"]["lse"]:
        sys.exit("FAIL: this processor has no LSE")
    for run in range(args.runs):
        for (system, mode), command in sorted(programs.items(), key=lambda p: (p[0][0], (p[0][1] == "llsc") ^ (run % 2))):
            load = os.getloadavg()[0]
            printed = out(*command)
            found = re.fullmatch(r"counter (\d+) nanoseconds (\d+)", printed)
            if not found or int(found[1]) != TOTAL:
                sys.exit(f"FAIL: {system} {mode}: {printed}")
            record["runs"].append({"os": system, "mode": mode, "run": run, "counter": int(found[1]),
                                   "nanoseconds": int(found[2]), "load": round(load, 2)})
    args.record.write_text(json.dumps(record, indent=1) + "\n")
    for system, mode in sorted(programs):
        times = sorted(r["nanoseconds"] for r in record["runs"] if (r["os"], r["mode"]) == (system, mode))
        print(f"{system} {mode}: median {times[len(times) // 2] / 1e6:.1f} ms, {times[0] / 1e6:.1f} to "
              f"{times[-1] / 1e6:.1f}, counter {TOTAL} in {len(times)} runs")


if __name__ == "__main__":
    main()
