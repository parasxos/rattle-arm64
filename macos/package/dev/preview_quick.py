# SPDX-License-Identifier: Apache-2.0
"""Keep the pinned 0.4.2 driver and withhold Quick claims even on a retry."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build

# This driver chooses the message before it counts retries. Use the same
# conservative text on stderr and in the record. report.py checks eligibility.
build.COVERAGE["quick"] = "No generator theorem is reported for Quick in the 0.4.2 preview."
build.main(sys.argv[1:])
