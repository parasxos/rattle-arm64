#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Package the offline website or the sources for a local Mac timing run."""

import argparse
from pathlib import Path
import re
from zipfile import ZipFile, ZipInfo

WEB = Path(__file__).resolve().parent
ROOT = WEB.parents[1]


def website(parser):
    for name in (WEB / "public.txt").read_text().splitlines():
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*\.[a-zA-Z0-9]+", name):
            parser.error(f"unexpected asset name {name!r}")
        if name not in {"sitemap.xml", "indexnow.txt"}:
            yield WEB / name, name


def mac_check():
    yield WEB / "mac-check.md", "README.md"
    # Keep the relative layout the timer and the pressure observer use.
    for name in ("macos/package/dev/first_result.py", "community/mac-comparison/pressure.py",
                 "community/mac-comparison/fixtures/library.crates",
                 "community/mac-comparison/fixtures/multiply.rt"):
        yield ROOT / name, name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mac-check", action="store_true", help="include only the Mac checks and fixtures")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    files = [(ROOT / "LICENSE", "LICENSE"), (ROOT / "NOTICE", "NOTICE")]
    files.extend(mac_check() if args.mac_check else website(parser))
    folder = "Rattle-Mac-check" if args.mac_check else "Rattle-ARM64"
    if len({name for _, name in files}) != len(files) or any(
            p.resolve() != p or not p.is_file() for p, _ in files):
        parser.error("check for missing, linked or duplicate assets")
    # A stable date and uncompressed bytes keep the two CI jobs reproducible.
    with ZipFile(args.output, "x") as archive:
        for path, name in files:
            member = ZipInfo(f"{folder}/{name}")
            member.create_system = 3
            member.external_attr = 0o100644 << 16
            archive.writestr(member, path.read_bytes())


if __name__ == "__main__":
    main()
