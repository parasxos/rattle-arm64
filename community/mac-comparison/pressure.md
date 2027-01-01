# Observe memory pressure on the installed Mac scenarios

This is optional. On an Apple Silicon Mac, the following command only
reads the current system pressure level. It starts no build.

```sh
python3 -IB community/mac-comparison/pressure.py
```

To include pressure in a volunteer run, use this **once** in place of
the [installed scenario command](../../macos/package/dev/INSTALL-TEST.md#compare-the-same-work-across-macs).
Use a trusted installation, with your usual workload. Do not induce pressure.

```sh
python3 -IB community/mac-comparison/pressure.py \
  --scenarios "$(brew --prefix rattle-arm64)" > mac-pressure.json
```

[The observer](pressure.py) calls the existing
[checked example and scenarios](../../macos/package/dev/first_result.py)
in a temporary home. It times the checked hello, checks the multiply
library and tests one click of the live AppKit counter. It runs each
once and leaves the installation alone. It records pressure separately
during `checked_hello` and `library_and_live`. The latter includes setup
and both operations. It cannot locate a pressure event within that group.

Every half second a thread reads `kern.memorystatus_vm_pressure_level`
using a read-only sysctl call. [Apple's kernel](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/kern/kern_memorystatus_notify.c)
maps the result to [normal, warning or critical](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/sys/event_private.h).
This kernel interface can be unavailable. An unsupported initial reading
stops the run before any build. Later missed reads count as `unavailable`.

* A warning or critical sample shows system pressure during that window.
  It cannot identify the cause, demonstrate a per-process memory limit
  or show that the compiler was slowed by pressure.
* Counts are observations, not durations. A normal-only window can miss
  brief events. Zero valid samples give no evidence. The largest gap
  includes both edges of each window and any missed readings.
* Record physical, virtual, hosted and unknown trials separately. RAM
  capacity alone doesn't establish pressure. The sampler adds some work,
  so keep these timings separate from uninstrumented first-result runs.

The local JSON contains chip, environment class, hosted job flag, OS
version, architecture, page and RAM sizes, kit version and source revision,
scenario results, times and aggregate counts. It contains no paths,
process list, program output or user identifiers. Nothing is uploaded.
Review it before sharing. A failed scenario gives no report.

`python3 -IB community/mac-comparison/test_pressure.py` exercises the
sampler during a short sleep, checks window boundaries with synthetic
readings and checks a missing installation. It runs no compiler and
provides no evidence of a volunteer trial.
