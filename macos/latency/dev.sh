#!/bin/bash
# Temporary probe.
set -x
kit=$1
sysctl -n machdep.cpu.brand_string hw.ncpu hw.memsize; sw_vers
cd "$RUNNER_TEMP"; mkdir probe; cd probe
lib=$kit/share/rattle/library
L="core,os,access,heap,global,alloc,std"
crates=(core=$lib/core/src/lib.rt os=$lib/os/src/lib.rt,core access=$lib/access/src/lib.rt,core,os global=$lib/global/src/lib.rt,core alloc=$lib/alloc/src/lib.rt,core,global heap=$lib/heap/src/lib.rt,core,access,os std=$lib/std/src/lib.rt,core,access,alloc,global,heap,os)
here=$OLDPWD
src=$GITHUB_WORKSPACE/macos/latency
for level in "" --baseline; do
  time $kit/bin/rattle-host build --unproved $level --library-crates $L --crate-name app --output router$level "${crates[@]}" routes=$src/router/routes.rs,core,std app=$src/router/main.rs,core,std,routes
done
ls -l
exit 0
