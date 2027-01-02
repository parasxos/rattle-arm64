# SPDX-License-Identifier: Apache-2.0
import csv
import subprocess
import sys
from pathlib import Path

cases = [('fresh', [2]), ('series', [1, 2]), ('clear', [1, 4]), ('release', [1, 5]),
         ('trim', [1, 6]), ('heap_release', [1, 7])]
out = csv.writer(sys.stdout, lineterminator='\n')
out.writerow('trial case bytes event rss_KiB count limit given_up spare'.split())

def run(trial, name, tags):
    with subprocess.Popen(['./rss'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0) as p:
        def barrier(tag, event):
            p.stdin.write(bytes([tag]))
            result = p.stdout.readline().decode().split()
            assert result[0] == event, result
            state = p.stdout.readline().decode().split()
            assert state[0] == 'state' and len(state) == 5, state
            lines = Path(f'/proc/{p.pid}/smaps_rollup').read_text().splitlines()
            rss = next(int(line.split()[1]) for line in lines if line.startswith('Rss:'))
            out.writerow([trial, name, size, event, rss, *map(int, state[1:])])
            return list(map(int, result[1:]))
        try:
            for tag in tags:
                size = 64 if tag == 1 else 4096
                reported, = barrier(tag, 'start')
                assert reported == size
                count, fill = barrier(1, 'held')
                assert count * size == 268435456
                barrier(1, 'drop')
                p.stdin.write(bytes([1]))
            barrier(0, 'released')
            p.stdin.write(bytes([1]))
            assert p.wait(timeout=5) == 0
        finally:
            if p.poll() is None:
                p.kill()

for i in range(5):
    offset = i % len(cases)
    for case, tags in cases[offset:] + cases[:offset]:
        run(i+1, case, tags)
        sys.stdout.flush()
