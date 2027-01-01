# A SQLite callback that survives a guest panic

Run this from the checkout on Apple Silicon with Xcode command line tools and a
Mac kit with Darwin stack adapters. The test uses the kit's native compiler
directly, so it works without the preview `staticlib` command.

```sh
python3 -B macos/library/test_callbacks.py --kit "$(brew --prefix rattle-arm64)/libexec"
```

[The C host](host.c) opens one in-memory SQLite connection. On its main thread
it starts two distinct copies of a Rattle dylib and registers an SQL function
and a destructor with `sqlite3_create_function_v2`. A new pthread prepares and
runs the statement. SQLite calls C, which passes an index and nine samples to
[the Rattle export](samples.rt). The last two samples exercise adjacent
16-bit stack slots in the [Darwin ABI](../../declared/README.md#fixed-calls-through-clang).

```sql
SELECT sample_at(?1, 0, 1, 2, 3, 4, 5, 6, 32769, 65535)
```

| Bound index or condition | Result of `sqlite3_step` |
| --- | --- |
| 7 or 8 | `SQLITE_ROW` with integer 32769 or 65535 |
| Negative index or a sample outside 0 through 65535 | `SQLITE_ERROR` with `invalid sample argument` |
| Any noninteger argument | `SQLITE_ERROR` with `expected integer samples` |
| 9 or greater | The Rust dialect bounds check panics. The host returns `SQLITE_ERROR` with `sample guest panicked` |
| Both copies already retired | `SQLITE_ERROR` with `no guest available` |

The host never retries a failed call. It advances to the spare for the next
invocation. The test binds 9, resets the statement and binds 8 on the same
pthread. It checks the error, the untouched result slot and the next answer.
It also exhausts the spare. Both guest diagnostics on stderr are expected.
A contained stop without the expected diagnostic gives `sample guest stopped`.

The main thread joins each worker before starting another. It checks a
thread-local destructor counter in each healthy copy, then unregisters the
function. SQLite must call the registration destructor once and refuse a new
prepare. Closing the connection must leave the count at one.

## Limits

This example uses the checkout's [panic containment](../README.md#a-panic-that-the-host-survives)
and named startup, with one caller at a time. The driver uses the kit compiler
and the checkout's linker scripts. No proof covers this path. The retired
copy loses its state for subsequent calls. There is no unwinding, resource
reclamation or thread-local cleanup in that copy. Both dylibs stay loaded
until process exit because the runtime installs signal handlers and thread keys.
A crash, process exit or panic on a guest-created thread can still end the host.
