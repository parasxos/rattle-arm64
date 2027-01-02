# SPDX-License-Identifier: Apache-2.0
import csv
from collections import defaultdict
from statistics import median

groups = defaultdict(list)
with open('results.csv') as f:
    for row in csv.DictReader(f):
        groups[row['case'], int(row['bytes']), row['event']].append(row)
cases = ('fresh', 'series', 'clear', 'release', 'trim', 'heap_release')
expected = {(name, size, event) for name in cases for size in (64,4096)
            for event in ('start','held','drop','released')
            if size == 4096 or (name != 'fresh' and event != 'released')}
assert groups.keys() == expected
print('case size event median_MiB min_MiB max_MiB states(count,limit,given_up,spare)')
medians = {}
for group, rows in groups.items():
    assert sorted(int(r['trial']) for r in rows) == [1,2,3,4,5]
    states = sorted({tuple(int(r[k]) for k in ('count','limit','given_up','spare')) for r in rows})
    rss = [int(r['rss_KiB']) / 1024 for r in rows]
    print(*group, *(f'{stat(rss):.2f}' for stat in (median,min,max)), *states)
    if group[1:] == (4096, 'drop'):
        medians[group[0]] = median(rss)
for case in cases:
    print('series minus', case, f"{medians['series'] - medians[case]:.2f} MiB")
for case in cases:
    first = groups[case, 4096 if case == 'fresh' else 64, 'start']
    last = groups[case, 4096, 'drop']
    assert [r['trial'] for r in first] == [r['trial'] for r in last]
    print('drop minus initial RSS in KiB', case, [int(b['rss_KiB']) - int(a['rss_KiB']) for a,b in zip(first,last)])
