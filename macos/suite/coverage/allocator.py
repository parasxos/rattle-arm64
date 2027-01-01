#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Exercise the 0.4.2 bootstrap allocator directly, with Rust's harness on System."""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
import tempfile

# Verify the constants against the selected SDK before adapting the private mapping flag.
FLAGS = """
#include <sys/mman.h>
_Static_assert((PROT_READ | PROT_WRITE) == 3, "protection");
_Static_assert((MAP_PRIVATE | MAP_ANON) == 0x1002, "mapping");
_Static_assert(MADV_DONTNEED == 4, "advice");
"""

# The upstream span test uses vec! for the blocks. Allocate those blocks directly
# or only System would see them. The outer collection still belongs to System.
SPANS = """
#[test]
fn direct_spans() {
    for size in [1000, 3000] {
        let layout = Layout::from_size_align(size, 1).unwrap();
        let blocks: Vec<_> = (0..2 * CHUNK / size).map(|at| {
            let block = unsafe { Allocator.alloc(layout) };
            assert!(!block.is_null());
            unsafe { block.write_bytes(at as u8, size) };
            block
        }).collect();
        if std::env::var_os("RATTLE_CHANGE_BYTE").is_some() {
            unsafe { blocks[0].write(1) };
        }
        for (at, block) in blocks.into_iter().enumerate() {
            assert_eq!(unsafe { *block }, at as u8, "wrong first byte");
            assert_eq!(unsafe { *block.add(size - 1) }, at as u8, "wrong last byte");
            unsafe { Allocator.dealloc(block, layout) };
        }
        let span = span_size(size_of_class(class_of(layout).unwrap()));
        assert!(!lock(&POOLS[pool_of(span)]).released.is_null());
    }
}
"""


def pinned(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"expected unmodified 0.4.2 source: {path}")
    return data.decode()


def check(src, work):
    code = pinned(src / "allocator.rs", "e0fdb28e5fbc98b28a1fc543e58d9a2d5a1b66052756acff8ce20709493a0a44")
    tests = pinned(src / "allocator/tests.rs", "a8b7cba0301b6f7eeccd853d6bf031d6fe060e2935707418806d7ecf53a0916d")
    subprocess.run(["xcrun", "clang", "-x", "c", "-fsyntax-only", "-"], input=FLAGS, text=True, check=True)
    (work / "allocator.rs").write_text(code.replace("PRIVATE_ANONYMOUS: i32 = 0x22", "PRIVATE_ANONYMOUS: i32 = 0x1002"))
    (work / "allocator").mkdir()
    tests = tests.replace("static ALLOCATOR: Allocator = Allocator;", "static SYSTEM: System = System;")
    tests = tests.split("#[test]\nfn a_span_is_whole_after_its_pages_went_back()")[0] + SPANS
    (work / "allocator/tests.rs").write_text(tests)
    binary = work / "direct"
    subprocess.run(["rustc", "--edition", "2024", "--test", "-O", "-Cllvm-args=-opt-disable=ipsccp,argpromotion",
                    "-Cllvm-args=-opt-bisect-verbose=false", work / "allocator.rs", "-o", binary], check=True)
    env = os.environ.copy()
    env.pop("RATTLE_CHANGE_BYTE", None)
    subprocess.run([binary, "--test-threads=1"], env=env, timeout=60, check=True)
    control = subprocess.run([binary, "--exact", "tests::direct_spans"], env=env | {"RATTLE_CHANGE_BYTE": "1"},
                             capture_output=True, text=True, timeout=60)
    if control.returncode != 101 or "wrong first byte" not in control.stdout + control.stderr:
        raise ValueError(f"expected the changed byte to fail the span check: {control}")
    print("PASS control: the span check refused a changed first byte")


if __name__ == "__main__":
    if sys.platform != "darwin" or len(sys.argv) != 2:
        sys.exit("On macOS run python3 -B allocator.py RELEASE_ARCHIVE_DIRECTORY")
    with tempfile.TemporaryDirectory() as work:
        check(Path(sys.argv[1]) / "rattle/bootstrap/image", Path(work))
