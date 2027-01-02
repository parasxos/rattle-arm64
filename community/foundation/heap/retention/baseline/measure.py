# SPDX-License-Identifier: Apache-2.0
import csv, subprocess, sys
from pathlib import Path

sizes = [0, 64, 4096, 1048576]
writer = csv.writer(sys.stdout, lineterminator="\n")
writer.writerow("run sequence bytes start_KiB held_KiB dropped_KiB final_release_KiB fill_ns drop_ns".split())

def run(tags):
    with subprocess.Popen(["./rss"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0) as p:
        def rss():
            lines = Path(f"/proc/{p.pid}/smaps_rollup").read_text().splitlines()
            return next(int(line.split()[1]) for line in lines if line.startswith("Rss:"))
        def read(tag, event):
            p.stdin.write(bytes([tag]))
            result = p.stdout.readline().decode().split()
            if not result or result[0] != event:
                raise RuntimeError((event, result))
            return list(map(int, result[1:]))
        rows = []
        for tag in tags:
            size, = read(tag, "start")
            assert size == sizes[tag]
            start = rss()
            count, fill = read(1, "held")
            assert count * size == 268435456
            held = rss()
            free, = read(1, "drop")
            rows.append([size, start, held, rss(), "", fill, free])
            p.stdin.write(b"\x01")
        read(0, "released")
        rows[-1][4] = rss()
        p.stdin.write(b"\x01")
        assert p.wait(timeout=5) == 0
        return rows

for trial in range(1, 6):
    for tags in [[1],[2],[3],[1,2,3]]:
        for row in run(tags):
            writer.writerow([trial, "alone" if len(tags)==1 else "series", *row])
        sys.stdout.flush()
