#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Negative controls for the installed ad hoc 0.4.2 build. Work only on private copies."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import signatures
from check import require


def check(root):
    result = subprocess.run([sys.executable, "-IB", HERE / "signatures.py", root],
                            stdout=subprocess.PIPE, check=False)
    require(result.returncode == 1, "expected the ad hoc kit to fail the native signature gate")
    report = json.loads(result.stdout)
    native = report["native"]
    require(report["expected_executable_layout"] and not report["changed_or_missing_delivery_pins"]
            and len(native) == 6 and "libexec/share/rattle/host/rattle-mac-check" in native,
            "incomplete 0.4.2 executable inventory")
    require(report["signatures_valid"] and not report["native_signature_gate"]
            and not report["all_match_developer_id"] and report["notarization"] == "not assessed"
            and all(row["status"] == 0 and row["signature"] == "ad hoc"
                    and row["requirement_status"] == -67050 and not row["developer_id"]
                    for row in native.values()), "signature classification changed")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        nested = folder / "nested"
        nested.mkdir()
        original = nested / "data.bin"
        data = bytearray((root / "libexec/bin/rattle-native").read_bytes())
        original.write_bytes(data)
        original.chmod(0o600)
        (folder / "link").symlink_to(nested, target_is_directory=True)
        require(dict(signatures.inventory(folder)) == {original: "native", folder / "link": "link"},
                "missed a nested binary without execute permission or followed a link")
        require(signatures.darwin_signatures.inspect(original)["signature"] == "ad hoc",
                "copy no longer has the original signature")
        data[32768] ^= 1
        changed = nested / "changed"
        changed.write_bytes(data)
        invalid = signatures.darwin_signatures.inspect(changed)
        require(invalid["status"] != 0 and not invalid["developer_id"], "accepted damaged signature")
    print("PASS six ad hoc signatures, Developer ID refused, nested code found, changed copy refused")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    check(cli.parse_args().root.resolve(strict=True))
