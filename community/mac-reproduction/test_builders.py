# SPDX-License-Identifier: Apache-2.0
"""Exercise the comparison in memory. No second build is recorded."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import builders


class MacReceipts(unittest.TestCase):
    def setUp(self):
        self.first = builders.read(builders.HERE / "builder-m2-max-20270101.json")
        self.fixture = deepcopy(self.first)
        self.fixture["stage_seconds"]["02-generation"] += 1

    def test_incomplete_or_extra_fields(self):
        for key in ("chip", "hardware_model", "hypervisor", "arch", "github_actions"):
            with self.subTest(key=key), self.assertRaisesRegex(SystemExit, "receipt fields"):
                builders.validate({k: v for k, v in self.fixture.items() if k != key})
        with self.assertRaisesRegex(SystemExit, "receipt fields"):
            builders.validate(dict(self.fixture, unexpected=True))

    def test_ineligible_machine(self):
        for key, value in (("hardware_model", "VirtualMac2,1"), ("chip", ""),
                           ("arch", "x86_64"), ("github_actions", True), ("hypervisor", 1),
                           ("page_bytes", 0), ("page_bytes", True), ("macos", "15.5")):
            with self.subTest(key=key, value=value), self.assertRaises(SystemExit):
                builders.validate(dict(self.fixture, **{key: value}))

    def test_duplicate_or_only_relabelled(self):
        with self.assertRaisesRegex(SystemExit, "Same receipt"):
            builders.compare(self.first, deepcopy(self.first))
        with self.assertRaisesRegex(SystemExit, "build times"):
            builders.compare(self.first, dict(self.first, hardware_model="Mac16,1"))

    def test_payload_difference_takes_priority(self):
        changed = deepcopy(self.first)
        changed["payload"]["bin/rattle-host"] = "0" * 64
        with self.assertRaisesRegex(SystemExit, "Different outputs.*bin/rattle-host"):
            builders.compare(self.first, changed)

    def test_same_model_still_requires_operator_confirmation(self):
        with redirect_stdout(StringIO()) as output:
            builders.compare(self.first, self.fixture)
        self.assertIn("Confirm separate physical Macs", output.getvalue())


if __name__ == "__main__":
    unittest.main()
