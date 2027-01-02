#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Negative controls for the installed ad hoc 0.4.2 and 0.4.3 builds. Work only on private copies."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import signatures
from check import require


def fixtures():
    """Give synthetic binaries passing signatures to exercise the other gate conditions."""
    valid = dict(status=0, developer_id=True, hardened_runtime=True)
    for source, count in ((signatures.COMMIT, 39), (signatures.SOURCE_043, 16)):
        pins = signatures.delivery_pins(source)
        require(len(pins) == count, "incomplete release pins")
        with tempfile.TemporaryDirectory() as tmp, patch.object(
                signatures.darwin_signatures, "inspect", return_value=valid):
            root = Path(tmp)
            scripts = signatures.SCRIPTS.copy()
            links = dict.fromkeys(signatures.TOOLS, "external")
            links.update(signatures.ALIASES)
            if source == signatures.SOURCE_043:
                del links["bin/rattle"]
                scripts.update(("bin/rattle", "libexec/bin/rattle"))
                require("BUILDINFO.json" in pins, "missing build metadata pin")
            for name in scripts | signatures.NATIVE | {"libexec/" + name for name in pins}:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                if name in signatures.NATIVE:
                    path.write_bytes(b"\xcf\xfa\xed\xfe")
                else:
                    path.write_bytes(b"#!/bin/sh\n" if name in scripts else b"data")
                if name in scripts or name in signatures.NATIVE:
                    path.chmod(0o755)
            for name, target in links.items():
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).symlink_to(target)
            marker = root / "libexec/SOURCE"
            marker.write_text(source)
            expected = {name: signatures.digest(root / "libexec" / name) for name in pins}
            record = root / "fixture.json"
            buildinfo = expected.pop("BUILDINFO.json", None)
            record.write_text(json.dumps(dict(source=source, installed=expected, buildinfo_sha256=buildinfo)))
            with patch.dict(signatures.RECORDS, {source: (record, signatures.digest(record))}):
                report = signatures.audit(root, "FIXTURE123")
                require(report["native_signature_gate"] and report["source"] == source,
                        "refused matching fixture")
                require(not signatures.audit(root)["native_signature_gate"], "ignored missing team")
                name = "BUILDINFO.json" if source == signatures.SOURCE_043 else "share/rattle/host/build.py"
                path = root / "libexec" / name
                path.write_bytes(b"changed")
                for missing in (False, True):
                    if missing:
                        path.unlink()
                    report = signatures.audit(root, "FIXTURE123")
                    require(report["expected_executable_layout"] and not report["native_signature_gate"]
                            and report["changed_or_missing_delivery_pins"] == ["libexec/" + name],
                            "accepted changed or missing pin")
                marker.write_text(signatures.COMMIT if source == signatures.SOURCE_043 else signatures.SOURCE_043)
                require(not signatures.audit(root, "FIXTURE123")["expected_executable_layout"],
                        "accepted another version's launchers")
                record.write_text("{}")
                try:
                    signatures.delivery_pins(source)
                except ValueError:
                    pass
                else:
                    raise SystemExit("accepted changed release record")


def check(root):
    fixtures()
    result = subprocess.run([sys.executable, "-IB", HERE / "signatures.py", root],
                            stdout=subprocess.PIPE, check=False)
    require(result.returncode == 1, "expected the ad hoc kit to fail the native signature gate")
    report = json.loads(result.stdout)
    native = report["native"]
    require(report["expected_executable_layout"] and not report["changed_or_missing_delivery_pins"]
            and len(native) == 6 and "libexec/share/rattle/host/rattle-mac-check" in native,
            "incomplete executable inventory")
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
