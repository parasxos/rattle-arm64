# SPDX-License-Identifier: Apache-2.0
import csv
from statistics import median

with open('results.csv') as file:
    rows = list(csv.DictReader(file))
assert len(rows) == 30
for mode in ('alone', 'series'):
    for size in (64,4096,1048576):
        group = [r for r in rows if r['sequence']==mode and int(r['bytes'])==size]
        assert [int(r['run']) for r in group] == list(range(1,6))
        def report(k):
            values = [int(r[k]) for r in group if r[k]]
            if not values:
                return 'n/a'
            assert len(values)==5
            return f"{median(values)/(1024 if k.endswith('KiB') else 1000000):.2f}"
        print(mode, size, *(report(k) for k in list(rows[0])[3:]))
