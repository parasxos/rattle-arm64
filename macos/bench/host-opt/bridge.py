#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build a private CPU-tuned AnTT bridge with the frozen 0.4.2 release recipe."""
import argparse
import importlib.util
import os
from pathlib import Path
import sys

RECEIPT = "f176cd174134e778c371f6a6e0aab58f5310cf7f3d97a1f1cfabfac52890054a"


def inputs(frozen):
    src = frozen / "src"
    sys.path.insert(0, str(src / "macos/hosted"))
    import generations as chain
    if ((frozen / "commit").read_text().strip() != "5682cfff3f6e0c4182c35f7bc048be98712c1c17"
            or chain.checksum(frozen / "gen2/generation.json") != RECEIPT):
        raise ValueError("use the complete frozen 0.4.2 rebuild")
    os.environ.update(SOURCE_DATE_EPOCH="1798727033", MACOSX_DEPLOYMENT_TARGET="26.0",
                      RATTLE_MACOS_MIN="26.0")
    return chain, chain.read(frozen / "gen2")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frozen", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    frozen, work = args.frozen.resolve(strict=True), args.output.resolve()
    chain, _ = inputs(frozen)
    spec = importlib.util.spec_from_file_location("release", frozen / "tools/host/compile.py")
    release = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(release)
    environment = release.environment

    def tuned(*args):
        env = environment(*args)
        env["CARGO_ENCODED_RUSTFLAGS"] += chr(31) + "-Ctarget-cpu=native"
        return env

    work.mkdir(mode=0o700)
    release.environment = tuned
    release.adapt(frozen / "src", work / "source")
    archive = release.bridge(chain.native, work / "source", frozen / "gen2/objects/antt.shims",
                             frozen / "vendor", work)
    print("bridge", chain.checksum(archive))


if __name__ == "__main__":
    main()
