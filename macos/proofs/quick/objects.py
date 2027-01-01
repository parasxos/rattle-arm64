# SPDX-License-Identifier: Apache-2.0
"""Capture actual object inputs of a matching one-worker replay of the release."""
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "modes"))
import replay

REVISION = "5682cfff3f6e0c4182c35f7bc048be98712c1c17"
GENERATION = "f176cd174134e778c371f6a6e0aab58f5310cf7f3d97a1f1cfabfac52890054a"


def traced_link(sources, work, record):
    base = "compiler/backend/aarch64/link/src/"
    folder = work / "link-src"
    for name, sha in record["sources"].items():
        if not name.startswith(base) or not name.endswith(".rt"):
            continue
        dest = folder / name.removeprefix(base)
        dest.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(sources / name, dest)
        if replay.digest(dest) != sha:
            raise ValueError(f"release source mismatch: {name}")
    source = folder / "lib.rt"
    text = source.read_text()
    point = "    let layout = Layout::new_in(objects, pool)?;"
    if text.count(point) != 1:
        raise ValueError("unexpected link entry")
    source.write_text(text.replace(point, "    capture(objects, pool);\n" + point)
                      + "\n" + (HERE / "capture.rt").read_text())
    return source


def capture(kit, generation, work, record):
    if replay.digest(generation / "generation.json") != GENERATION:
        raise ValueError("use the second generation recorded for 0.4.2")
    sources = generation.parent / "sources"
    result = replay.trace(kit, generation, work, record, sources=sources,
                          traced_link=lambda w, r: traced_link(sources, w, r))
    sizes = [int(s[7:]) for s in result["log"] if s.startswith("Inputs ")]
    if len(sizes) != 1 or sizes[0] < 1:
        raise ValueError("expected exactly one link with objects")
    result["log"] = [s for s in result["log"] if not s.startswith("Inputs ")]
    if replay.digest(work / "relinked.elf") != record["inputs"]["image"]:
        raise ValueError("link of decoded objects differs from the original verdict image")
    result["objects"] = [replay.digest(work / f"input-{i}.object") for i in range(sizes[0])]
    return result
