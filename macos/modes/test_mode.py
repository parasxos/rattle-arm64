# SPDX-License-Identifier: Apache-2.0
"""Check choices without building a compiler."""
import hashlib
import itertools
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import mode
import replay


class Choices(unittest.TestCase):
    def test_entries(self):
        names = {"app::large": "flat: oversized frame"}
        def entry(name, code=mode.FRAME, address=0):
            return mode.classify(name, code, address, "o3", names)
        self.assertEqual(entry("app::large#123"), ("baseline", "fallback", names["app::large"]))
        self.assertEqual(entry("app::large", b""), ("o3", "function", None))
        self.assertEqual(entry("app::large.thunk"), ("baseline", "thunk", None))
        self.assertEqual(entry("_start"), ("linker", "runtime", None))
        self.assertIn("no compiler note", entry("app::unknown")[2])
        wrapper = mode.FRAME + struct.pack("<7I", 0xAA1D03E6, 0x94000005, 0x910003BF,
                                           0xA8C17BFD, mode.RET, mode.RET, mode.RET)
        self.assertEqual(entry("app::many", wrapper), ("o3", "shared wrapper", None))
        self.assertEqual(entry("app::many", wrapper, 4)[1], "fallback")

    def test_quick_shared(self):
        def item(key, name, payload):
            return struct.pack("<QB", key, len(name)) + name + struct.pack("<I", len(payload)) + payload

        # A verdict with two units. Names are unique in the MIR except for
        # app::dup. One function and a copy in the image may use the same name.
        mir = (struct.pack("<IQB", 0, 1, 2) + b"\x03"
               + item(1, b"app::main", b"\0") + item(2, b"app::dup", b"\x01")
               + item(3, b"app::shared", b"\x02") + b"\x01" + item(4, b"app::type", b"\x01")
               + b"\x01" + item(5, b"app::dup", b"\x01") + b"\0")
        generic = mode.generic_functions(mir)
        self.assertEqual(generic, {"app::shared"})
        with self.assertRaisesRegex(ValueError, "truncated"):
            mode.generic_functions(mir[:-1])

        def entry(name, code=mode.FRAME, notes=None):
            return mode.classify(name, code, 0, "quick", notes or {}, generic)

        self.assertIn("shared generic", entry("app::shared")[2])
        self.assertEqual(entry("app::shared")[0:2], ("baseline", "fallback"))
        self.assertEqual(entry("app::shared", b""), ("quick", "function", None))
        self.assertEqual(entry("app::shared", notes={"app::shared": "why"})[2], "why")
        self.assertEqual(entry("app::shared.thunk"), ("baseline", "thunk", None))
        self.assertEqual(entry("core::other", b"")[0], "quick or o3")
        for name in ("app::main", "app::dup", "app::shared#123", "app::unknown"):
            self.assertEqual(entry(name)[2], "baseline entry sequence, no compiler note")

    def test_library_generators(self):
        def entry(*words):
            code = struct.pack(f"<{len(words)}I", *words)
            return mode.classify("std::f", code, 0, "quick", {})[0]

        # From checked hello, with and without a stack limit test.
        checked = [0xD10103E9, 0xEB1B013F, 0x5400004A, 0x140014B1, 0xD10103FF, 0xF9001FFE]
        self.assertEqual(entry(*checked), "o3")
        self.assertEqual(entry(0xD10043FF, 0xF90007FE), "o3")
        self.assertEqual(entry(0xA9BF7FFE, 0xD10303FF), "quick")  # stp x30,xzr
        self.assertEqual(entry(0xA9BF77F3), "quick")  # stp x19,x29
        # A different frame size, stack check, offset, register or order
        # is insufficient evidence, as is a matching sequence in the body.
        for index, bit in enumerate([1 << 14, 1, 1, 1 << 31, 1 << 14, 1 << 10]):
            changed = checked.copy()
            changed[index] ^= bit
            self.assertEqual(entry(*changed), "quick or o3")
        for words in ((0xD10043FF,), (0xD10043FF, 0xF90007FD), (0xA9BF4FFD,),
                      (mode.RET, *checked), (mode.RET,), (0xAA0003E9, mode.RET)):
            self.assertEqual(entry(*words), "quick or o3")

    def test_logged_replay(self):
        def row(size, generator="quick or o3"):
            return dict(name="os::destroy", size=size, generator=generator)

        lines = ["Name 11 os::destroy", "Name 12 os::destroy", "O3 11 4", "Quick 12 false"]
        rows = [row(4), row(760, "baseline")]
        replay.apply(rows, lines)
        self.assertEqual(rows[0], dict(row(4, "o3"), replay_item="11"))
        self.assertEqual(rows[1], row(760, "baseline"))
        rows = [row(8)]
        replay.apply(rows, ["Name 13 os::destroy", "Quick 13 true"])
        self.assertEqual(rows[0], dict(row(8, "quick"), replay_item="13"))
        for rows, trace in (([row(8)], lines), ([row(4), row(4)], lines),
                            ([row(4, "baseline")], lines), ([row(4)], lines + lines),
                            ([row(4)], lines[:2]), ([row(4)], lines + ["Quick 11 true"])):
            with self.assertRaises(ValueError):
                replay.apply(rows, trace)

    def test_quick_retry(self):
        # Even with matching output and a nonempty transformed MIR, an old
        # receipt may just repeat the requested generator after a retry.
        sys.path.insert(0, str(mode.MAC / "native"))
        import report
        good = json.loads((mode.MAC / "modes/quick/record.json").read_bytes())
        self.assertTrue(mode.first_quick(good))
        self.assertIn("mac_follows_quick", report.loaded(good, []))
        lost = "the specialized program failed a check, so nothing is optimized: injected"
        retry = dict(good, attempt=2, retries=[lost], fallbacks=[lost])
        for record in (retry, dict(good, attempt=2), dict(good, retries=[lost]),
                       dict(good, fallbacks=[lost])):
            self.assertFalse(mode.first_quick(record))
            self.assertIn("not covered", report.loaded(record, []))
            with self.assertRaisesRegex(ValueError, "after a Quick retry"):
                mode.function_report(None, None, record, False)
            with self.assertRaisesRegex(ValueError, "first attempt"):
                replay.trace(Path(), None, None, record)
        self.assertIn("mac_fair_built_beside", report.loaded(
            dict(retry, level="o3", settings=["-O3", "--whole-program"]), []))

        with tempfile.TemporaryDirectory() as tmp:
            kit = Path(tmp)
            (kit / "bin").mkdir()
            (kit / "bin/rattle-mac").touch()
            source = kit / "example.rt"
            source.touch()
            args = SimpleNamespace(kit=kit, output=kit / "app", source=source,
                                   generator=["quick"], unproved=False, strict=False,
                                   functions=False, replay_generation=None, crate=[])

            def legacy(command, **kwargs):
                command[command.index("-o") + 1].write_bytes(b"baseline")
                retry["inputs"]["output"] = hashlib.sha256(b"baseline").hexdigest()
                command[command.index("--record") + 1].write_text(json.dumps(retry))

            with patch.dict(os.environ), patch.object(mode.subprocess, "run", legacy), \
                    patch.object(mode.platform, "system", return_value="Darwin"), \
                    patch.object(mode.platform, "machine", return_value="arm64"), \
                    patch.object(mode.platform, "mac_ver", return_value=("26.0",)):
                info = mode.run(args)
            self.assertEqual(info["generator"], "unconfirmed")
            self.assertEqual(info["requested"], "quick")
            self.assertNotIn("mac_follows_quick", info["record"]["coverage"])
            self.assertNotIn("HasQuickForm", "\n".join(report.report(retry, args.output)))

    def test_graph(self):
        crates = [("core", None, ()), ("helper", None, ("core",)), ("app", None, ("core", "helper"))]
        for a, b, c in itertools.product(mode.NATIVE, repeat=3):
            values = dict(core=a, helper=b, app=c)
            args = [f"{k}={v}" for k, v in values.items()]
            if a == "baseline" or (b == "baseline" and c != b) or a == b == c:
                with self.assertRaises(ValueError):
                    mode.selection(crates, args)
            else:
                self.assertEqual(mode.selection(crates, args), values)
        for args in (["app=o3", "app=baseline"], ["unknown=quick"], ["app=llvm"]):
            with self.assertRaises(ValueError):
                mode.selection(crates, args)

    def test_refusals(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "main.rt", Path(tmp) / "app"
            src.write_text("fn main() {}")
            for flags, message in [
                    ("-g quick --unproved --functions", "checked native build"),
                    ("-g quick --unproved --replay-generation .", "checked Quick"),
                    ("-g o3 --replay-generation .", "checked Quick"),
                    ("-g mixed --unproved --functions", "checked native build"),
                    ("--strict", "checked Quick or O3"),
                    ("-g llvm", "no proof path"),
                    ("-g mixed", "no proof path"),
                    ("-g quick -g o3", "single generator"),
                    ("-g o3 --unproved", "checked O3"),
                    ("-g quick --crate helper=o3", "needs --generator mixed"),
                    ("", "new output file")]:
                if not flags:
                    out.write_bytes(b"keep")
                test = subprocess.run([sys.executable, "-IB", mode.__file__, src, "-o", out, *flags.split()],
                                      text=True, capture_output=True)
                self.assertEqual(test.returncode, 2, test.stderr)
                self.assertIn(message, test.stderr)
                self.assertEqual(test.stdout, "")
                if flags:
                    self.assertFalse(out.exists())
            self.assertEqual(out.read_bytes(), b"keep")


if __name__ == "__main__":
    unittest.main()
