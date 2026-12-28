# SPDX-License-Identifier: Apache-2.0
"""Check the recorded results, README.md's tables and the lines that the counting build adds. This compiles nothing."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import reuse

RECORD = json.loads((reuse.HERE / "results.json").read_text())


class ReuseTests(unittest.TestCase):
    def test_readme_has_the_recorded_tables(self):
        readme = (reuse.HERE / "README.md").read_text()
        for table in reuse.tables(RECORD):
            self.assertIn(table, readme)

    def test_engines_agree(self):
        runs, stacks = RECORD["check"]["runs"], RECORD["stack"]
        for workload in reuse.WORKLOADS:
            self.assertEqual(len({runs[f"{workload} {engine}"]["digest"] for engine in reuse.OURS}), 1)
            for engine in reuse.ENGINES:
                for program in ("O3", "baseline"):
                    self.assertEqual(stacks[f"{program} {engine} {workload}"]["digest"],
                                     runs[f"{workload} {engine}"]["digest"])

    def test_no_edit_left_a_stale_layout(self):
        edits = [edit for found in RECORD["check"]["edits"].values() for edit in found]
        self.assertEqual(len(edits), 18)
        self.assertEqual([edit for edit in edits if edit["stale"]], [])

    def test_ours_uses_the_same_stack_at_any_depth(self):
        for program in ("O3", "baseline"):
            for shape in ("deep", "nested"):
                used = {RECORD["stack"][f"{program} both {shape}-{depth}"]["asking"]
                        for depth in reuse.DEPTHS if 4 <= depth <= 128}
                self.assertEqual(len(used), 1)

    def test_counts_go_into_todays_sources(self):
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / "layout"
            shutil.copytree(reuse.RATTLE / "compiler/backend/abi/layout/src", copy)
            reuse.count_ours(copy)

    def test_crates_come_after_their_dependencies(self):
        for counting in (False, True):
            seen = set()
            for name, _, deps in reuse.crates(Path("unused"), counting):
                self.assertLessEqual(set(deps), seen, name)
                seen.add(name)

    def test_guesses_are_counted(self):
        text = "".join(f"{line}\n" for line in (
            "if depth >= MAX_LAYOUT_DEPTH {", "    return Layout::new(16, 8);", "}",
            "None => Layout::new(8, 8),", "None => Layout::new(8, 8), // a tag", "let has_tag = true;",
            "pub fn field_ty(", "None => Layout::new(8, 8),"))
        expected = dict(reuse.GUESSED[False])
        try:
            reuse.GUESSED[False] = {"too_deep": 1, "guessed": 1}
            counted = reuse.count_peer(text, False)
        finally:
            reuse.GUESSED[False] = expected
        self.assertEqual(counted.count("counts::too_deep();"), 1)
        self.assertEqual(counted.count("counts::guessed();"), 1)
        self.assertTrue(counted.endswith("pub fn field_ty(\nNone => Layout::new(8, 8),\n"))


if __name__ == "__main__":
    unittest.main()
