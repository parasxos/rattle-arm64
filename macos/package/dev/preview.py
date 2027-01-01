#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Try the checkout's Mac commands in a new directory beside a trusted 0.4.2 install."""
import argparse
import hashlib
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bundle
import driver_files
import identity


# Public 0.4.2 kit inventories. Do not mix in a different compiler or driver.
INVENTORIES = {
    "SHA256SUMS": "be1017c4875e5ee369b72e5119510022969848a7a7cda0b1c30bfef251a73c86",
    "HOST.sha256": "df0494a3214ac913e1a7b7a7c0f087407a73523faace905f3ff458476a8a3784",
    "share/rattle/host/SHA256SUMS": "da81bde5dc529f8454f36781fa10a05a16fc3115333021f60bdc2612f016b906",
}


# Only the Quick coverage message and record changed. Replacing the driver
# would also change the library proof cache key (it includes host/*.py).
QUICK_REPORT = ("10fa292b021513e7a2f55d73b189b9e18ef40434aab2ec532309c8364b649fbc",
                "864a4b80ff0b8e9f4be7d41d8352ff7f50cd11708165f2715dabedcadcc7d913")


def copy_inputs(kit, root):
    for name, pin in INVENTORIES.items():
        listing = kit / name
        contents = listing.read_bytes()
        if hashlib.sha256(contents).hexdigest() != pin:
            raise ValueError(f"{name} does not match the Homebrew 0.4.2 kit")
        for line in contents.decode().splitlines():
            expected, path = line.split("  ", 1)
            relative = Path(name).parent / path
            if str(relative).startswith(("share/rattle/macos/", "share/rattle/rattle/",
                                         "share/rattle/host/tests/")) or path in (
                    "bin/rattle-live", "bin/rattle-trace", "bin/rattle-mac"):
                continue
            src, dst = kit / relative, root / relative
            if src.resolve() != src or not src.is_file():
                raise ValueError(f"expected regular file {src}")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src, dst)
            if identity.digest(dst) != expected:
                raise ValueError(f"changed 0.4.2 input {relative}")
    # Reuse installed records as hints. The normal checker validates them at build time.
    share = Path("share/rattle")
    for path in (kit / share / "proofs").rglob("*"):
        if path.is_symlink():
            raise ValueError(f"unexpected link in proof inputs: {path}")
    if (kit / share / "proofs").is_dir():
        shutil.copytree(kit / share / "proofs", root / share / "proofs")
    (root / "tools").mkdir()
    for name in ("bash", "python3"):
        (root / "tools" / name).symlink_to((kit / "tools" / name).resolve(strict=True))


def preview(kit, dest):
    kit = kit.resolve(strict=True)
    dest = dest.parent.resolve(strict=True) / dest.name
    if dest.exists() or dest.is_symlink() or kit in dest.parents:
        raise ValueError("choose a new directory outside the Homebrew installation")
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        root = Path(tmp) / "kit"
        copy_inputs(kit, root)
        host = root / "share/rattle/host"
        for source, target in driver_files.SOURCES.items():
            if target.startswith("tests/"):
                (host / target).parent.mkdir(exist_ok=True)
                shutil.copyfile(bundle.REPO / source, host / target)
                continue
            old, new = identity.digest(host / target), identity.digest(bundle.REPO / source)
            if target == "build.py" and (old, new) == QUICK_REPORT:
                (host / "tests").mkdir(exist_ok=True)
                shutil.copyfile(HERE / "preview_quick.py", host / "tests/preview_quick.py")
            elif old != new:
                raise ValueError(f"{source} needs a new compiler kit")
        shutil.copyfile(HERE / "rattle-mac", root / "bin/rattle-mac")
        (root / "bin/rattle-mac").chmod(0o755)
        bundle.live_stage.stage(bundle.REPO, root)
        bundle.identity(root, "preview+0.4.2", root)
        dest.mkdir()
        # Only replace the empty directory we just reserved.
        root.replace(dest)
    return dest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--kit", type=Path, help="Homebrew 0.4.2 libexec directory")
    args = parser.parse_args()
    try:
        kit = args.kit
        if kit is None:
            prefix = subprocess.check_output(["brew", "--prefix", "rattle-arm64"], text=True).strip()
            kit = Path(prefix) / "libexec"
        dest = preview(kit, args.destination)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"preview: {error}\n")
    print("Local preview with the 0.4.2 compiler. To use it in this shell, run")
    print('export PATH=' + shlex.quote(f"{dest}/bin:{dest}/tools") + ':"$PATH"')


if __name__ == "__main__":
    main()
