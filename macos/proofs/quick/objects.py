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


def traced_worker(folder):
    for name, point, code in (
        ("worker.rt", "        let (item, compiled) = self.compile(written, is_offered);",
         (HERE / "worker.rt").read_text()),
        ("lib.rt", "    executable_beside(crates, main, limits, &linked)?;",
         "    capture_versions(&linked, &fallbacks);"),
    ):
        path = folder / name
        text = path.read_text()
        if text.count(point) != 1:
            raise ValueError(f"unexpected {name} trace site")
        text = text.replace(point, point + "\n" + code)
        if name == "lib.rt":
            text += "\n" + (HERE / "versions.rt").read_text()
        path.write_text(text)


def capture(kit, generation, work, record):
    if replay.digest(generation / "generation.json") != GENERATION:
        raise ValueError("use the second generation recorded for 0.4.2")
    sources = generation.parent / "sources"
    result = replay.trace(kit, generation, work, record, sources=sources,
                          traced_worker=traced_worker,
                          traced_link=lambda w, r: traced_link(sources, w, r))
    sizes = [int(s[7:]) for s in result["log"] if s.startswith("Inputs ")]
    if len(sizes) != 1 or sizes[0] < 1:
        raise ValueError("expected exactly one link with objects")
    if result["log"][-2:] != [f"Inputs {sizes[0]}", "Accepted"]:
        raise ValueError("expected successful specialization verdict after the captured link")
    result["log"] = result["log"][:-2]
    for name in ("relinked.elf", "accepted.elf"):
        if replay.digest(work / name) != record["inputs"]["image"]:
            raise ValueError(f"{name} differs from the original verdict image")
    result["objects"] = [replay.digest(work / f"input-{i}.object") for i in range(sizes[0])]
    return result
