#!/bin/bash
# Temporary: what a free Mac runs.
set -x
kit=$1
out=$RUNNER_TEMP/report.json
time python3 -B macos/latency/latency.py "$kit/bin/rattle-host" --library "$kit/share/rattle/library" -o "$out"
status=$?
echo BEGIN-REPORT; xz -9 < "$out" | base64; echo END-REPORT
exit $status
