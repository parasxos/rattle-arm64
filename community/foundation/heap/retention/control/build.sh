#!/bin/bash
set -euo pipefail
ulimit -c 0
cc=${RATTLE:?Specify the ARM64 Linux compiler}
date -u
uname -smr
getconf PAGE_SIZE
cat /sys/kernel/mm/transparent_hugepage/enabled || true
sha256sum "$cc" main.rt build.sh
"$cc" build --unproved --threads 2 -O3 --crate-name rss --output "$PWD/rss" \
 --library-crates core,os,access,global,alloc,heap,std \
 core=rattle/library/core/src/lib.rt \
 os=rattle/library/os/src/lib.rt,core \
 access=rattle/library/access/src/lib.rt,core,os \
 global=rattle/library/global/src/lib.rt,core \
 alloc=rattle/library/alloc/src/lib.rt,core,global \
 heap=source/rattle/library/heap/src/lib.rt,core,access,os \
 std=rattle/library/std/src/lib.rt,core,access,alloc,global,heap,os \
 rss=main.rt,core,heap,std
chmod +x rss
readelf -h rss | grep Machine
sha256sum rss
