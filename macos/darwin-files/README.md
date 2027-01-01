# Files and directories through Darwin's own calls

[main.rt](main.rt) compares `std::fs` with functions it [declares](../declared/README.md)
and calls directly in libSystem. Run on Apple Silicon with a built Mac compiler prefix.
For example, with the Homebrew package installed, run

```sh
python3 -B macos/darwin-files/check.py "$(brew --prefix rattle-arm64)/libexec"
```

The check uses fresh temporary directories. It checks 40 sizes, offsets and constants against
the SDK headers, follows each of 18 adapters to its imported function and compares the run with
[expected.txt](expected.txt). Three controls must fail. They change a size, remove the call
from the `opendir` adapter and compare file size with Darwin's `st_blocks`.

## What the two paths compare

* Open, read, write, close, reuse and drop a descriptor. Compare `stat` and `fstat` results.
  Try a closed descriptor, missing path, existing directory, regular file used as a directory
  and nonempty directory removal.
* Compare `read_dir` with `opendir`, `readdir` and `closedir`. Sort the raw names and types,
  excluding `.` and `..`. The second directory has 24 entries including a link. Its 20 long
  names alone exceed the library's 4096 byte buffer. The native loop checks `errno` at EOF.
* Copy `δοκιμή files/猫 data` over two longer files with `fs::copy` and
  `copyfile(COPYFILE_DATA | COPYFILE_STAT)`. Check binary contents, length, byte count and mode.
  Replace existing destinations with `fs::rename` and `rename`. Both old names must disappear
  and each file must keep its own inode and data.
* Compare owner, group, link count, block count and block size with `stat`. Set distinct
  access and modification times, then compare both, change time and birth time to nanoseconds.
* Check a relative symbolic link with `readlink`, `lstat` and `stat`. Remove its target,
  check the dangling link, then create a loop and compare the open errors.
* Test ASCII component lengths 255 and 256 and relative path lengths 1023 and 1024 bytes.
  Repeated `./` isolates the path limit from the component limit. Both paths accept the last
  legal length and reject the next byte. Unicode names and spaces are exercised separately.

[calls.c](calls.c) observes `openat`, `fstatat`, `mkdirat`, `unlinkat`, `fdopendir`, `renameat`,
`symlinkat`, `readlinkat` and `futimens` during the file run. The layout run must reach none.

## Where the Linux interface differs

The declared functions return Darwin errors. The [runtime](../../rattle/compiler/backend/aarch64/macos/linux-error.h)
translates these for `raw_os_error()`. The differing numbers in this check are

| Error | Darwin | Library | Library kind |
| --- | ---: | ---: | --- |
| `ENOTEMPTY` | 66 | 39 | `DirectoryNotEmpty` |
| `ELOOP` | 62 | 40 | `Uncategorized` |
| `ENAMETOOLONG` | 63 | 36 | `InvalidFilename` |

`ENOENT`, `EEXIST` and `ENOTDIR` keep 2, 17 and 20. The closed descriptor check reads Darwin's
`EBADF` directly. Darwin enforces its own path limits even though the library reserves up to
4096 bytes for a link target.

The [file runtime](../../rattle/compiler/backend/aarch64/macos/fs.h) translates Linux directory
descriptors, flags and timestamp sentinels. It repacks directory entries as `linux_dirent64`
with sequential offsets, and translates `stat` fields into Linux layouts with Linux device
number encoding. The check compares names and kinds independently of order, and compares
inode numbers on the same volume. It makes no claim about raw directory offsets or device bits.
The library reads birth time through `statx` and uses `utimensat` with an empty path for
descriptor timestamps, which reaches `futimens`.

The runtime returns Linux `ENOSYS` (38) for `copy_file_range`, so
[`fs::copy`](../../rattle/library/third_party/rust/std/src/fs/control.rt) uses reads and writes
and sets permissions. It promises contents and permissions only. Darwin's `COPYFILE_STAT`
also requests metadata such as times. The independent time check sets its own values.
This test covers regular files on one volume and leaves ACLs, extended attributes and clones out.

Run on macOS 27.3, Apple M2 Max, Homebrew 0.4.2. The declared bindings belong to the program
and use one thread without `-O3`. The two argument declaration of `open` is used only with
`O_RDONLY`. Standard output uses the runtime. No theorem covers this build or the C contracts.
