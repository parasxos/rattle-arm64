#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Measure the live page while each incoming tap triggers a real schema swap."""
import argparse
from contextlib import closing
import json
import math
from pathlib import Path
import platform
import resource
import statistics
import subprocess
import sys
import tempfile
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "page"))
from browser import Browser
import serve
import live

SIZES = (64, 4096, 65536)
TAPS = 24

# Sample the actual view once per animation frame, including a missed intermediate
# count in the delay until a visible successor. Leave the normal page poll enabled.
PROBE = """async n => {
    const button = () => document.querySelector('#do-add');
    const sent = [], latency = [];
    let last = 0, reversals = 0;
    function frame() {
        const value = Number(button().textContent);
        const now = performance.now();
        if (value < last) reversals++;
        last = value;
        while (value > latency.length && sent.length > latency.length)
            latency.push(now - sent[latency.length]);
        if (latency.length < n) requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
    for (let i=0; i<n; i++) {
        sent.push(performance.now());
        button().click();
        await new Promise(resolve => setTimeout(resolve, 150));
    }
    const limit = performance.now()+10000;
    while (latency.length < n && performance.now()<limit)
        await new Promise(resolve => setTimeout(resolve, 25));
    return {latency, reversals, notice:document.querySelector('#notice').textContent};
}"""


def distribution(ms):
    return dict(median=round(statistics.median(ms), 2),
                p95=round(sorted(ms)[math.ceil(.95 * len(ms)) - 1], 2),
                samples=[round(t, 2) for t in ms])


def measure(size, programs):
    with tempfile.TemporaryDirectory() as work, closing(Browser()) as browser:
        db = Path(work) / "main.db"
        app = serve.App(HERE / "counter.rt", db, None)
        live.install(app.arguments("load"), programs[0])
        live.operate(app.arguments("send", action="seed", words=[str(size)]))
        swaps = []
        action = app.action
        order = threading.Lock()

        def during_change(name, **kwargs):
            with order:
                start = time.perf_counter()
                with app.lock:
                    live.migrate_sessions(db, ["main"], programs[(len(swaps) + 1) % 2])
                swaps.append(1000 * (time.perf_counter() - start))
                action(name, **kwargs)

        app.action = during_change
        server = serve.Server(app)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser.open(server.url)
            browser.wait("document.querySelector('#do-add')?.textContent === '0'", seconds=15)
            seen = browser.value(f"({PROBE})({TAPS})")
            status = live.operate(app.arguments("status", show_state=True))
            count, payload = status["state"]
            if isinstance(count, list):
                count, = count
            if (payload != "x" * size or seen["notice"] or not swaps or
                    len(swaps) != count or len(seen["latency"]) != count):
                raise ValueError(f"incomplete sample at {size} bytes, {count} applied, {seen}")
        finally:
            serve.stop(server)
    return dict(payload_bytes=size, taps=TAPS, applied=count, lost=TAPS-count,
                reversals=seen["reversals"], change_ms=distribution(swaps),
                visible_ms=distribution(seen["latency"]),
                server_peak_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--programs", nargs=2, type=Path, help="already built plain and wrapped counters")
    cli.add_argument("--child", type=int, choices=SIZES, help=argparse.SUPPRESS)
    args = cli.parse_args()
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        cli.error("requires native Apple Silicon")
    if args.child:
        if not args.programs:
            cli.error("missing compiled counters")
        print(json.dumps(measure(args.child, args.programs)))
        return
    with tempfile.TemporaryDirectory() as work:
        programs = args.programs or []
        if not programs:
            source = (HERE / "counter.rt").read_text()
            for name in ("plain", "wrapped"):
                file = Path(work) / name
                rt = file.with_suffix(".rt")
                rt.write_text(source if name == "plain" else source.replace("WRAP: bool = false", "WRAP: bool = true"))
                subprocess.run(["rattle-mac", rt, "--unproved", "-o", file], check=True)
                programs.append(file)
        rows = [json.loads(subprocess.check_output([sys.executable, "-IB", __file__, "--programs",
                                                   *programs, "--child", str(size)], timeout=65))
                for size in SIZES]
    print(json.dumps(dict(system=platform.mac_ver()[0], rows=rows), indent=2))
    if any(row["lost"] or row["reversals"] for row in rows):
        raise SystemExit("lost taps or displayed an older count")


if __name__ == "__main__":
    main()
