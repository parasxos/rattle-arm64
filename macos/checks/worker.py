#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Observe completed driver steps, including the point just before cache publication."""
from pathlib import Path
import os
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bootstrap"))
import build

INTERRUPTED = 73


def compile_one(prefix, source, output, cache, trace, mode):
    original_run = build.run

    def observe(*command, **kwargs):
        result = original_run(*command, **kwargs)
        if Path(command[0]).name != "rattle-bootstrap":
            return result
        name = command[command.index("--crate-name") + 1]
        step = command[1]
        with trace.open("a") as log:
            log.write(f"{name} {step}\n")
        if mode == "interrupt" and (name, step) == ("app", "codegen-interface"):
            # Abruptly end only this test process. The real compiler just exited
            # successfully and the driver has not yet written the app object.
            os._exit(INTERRUPTED)
        return result

    class RacingCache(build.Cache):
        def lock(self, name, key, cancelled):
            if name == "rates":
                # Both processes must see a cold key before either takes its
                # lock. Waiting after compilation would block the other writer.
                gate = trace.parent
                (gate / (trace.name + ".ready")).touch(exist_ok=False)
                deadline = time.monotonic() + 30
                while len(list(gate.glob("*.log.ready"))) < 2:
                    if time.monotonic() > deadline:
                        raise RuntimeError("concurrent writer did not reach the cold cache")
                    time.sleep(0.05)
            return super().lock(name, key, cancelled)

    build.run = observe
    try:
        build.build(prefix, source, output, cache_dir=cache,
                    cache_class=RacingCache if mode == "race" else build.Cache)
    finally:
        build.run = original_run


if __name__ == "__main__":
    prefix, source, output, directory, trace, mode = sys.argv[1:]
    compile_one(Path(prefix), Path(source), Path(output), Path(directory) if directory else None,
                Path(trace), mode)
