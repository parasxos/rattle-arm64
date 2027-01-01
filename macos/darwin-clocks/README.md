# Processes, clocks and signals through Darwin calls

[main.rt](main.rt) declares libSystem functions using the
[C interface](../declared/README.md). [control.c](control.c) runs the
same cases with the Mac SDK. Both executables must match
[expected.txt](expected.txt) exactly. The [reference](REFERENCE.md)
lists the calls, observed results and unsupported cases.

```sh
python3 -B macos/darwin-clocks/check.py "$(brew --prefix rattle-arm64)/libexec"
```

The check links [alarm.c](alarm.c) into both programs to install the C
handler for `SIGALRM`. Run the check script to include it. Each executable
arms its own timer, spawns itself with a new environment, and forks two
children that signal themselves. The check compares elapsed time bounds
and entropy buffer properties without recording timestamps or random bytes.

The [shared checker](../darwin-files/check.py) also compares layouts and
constants with SDK headers and follows the branch of each adapter to its
libSystem function. It rejects a copy with the `sigwait` call removed and
a changed size for `struct timespec`. These are runtime and binary checks
on Apple Silicon. No theorem covers the executable.
