#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate a Rattle module and a C adapter for fixed, by-value calls. Compile the C with
-include PROVIDER.h so Clang checks each prototype against the provider's own declarations."""
import argparse
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "library"))
from build import SCALARS, STRUCT  # noqa: E402

FUNCTION = re.compile(r'(?:pub\s+)?safe\s+fn\s+(\w+)\s*\(([^()]*)\)\s*->\s*(\w+)\s*;')
RESERVED = {"main", "mmap", "munmap", "pthread_create"}


def fields(text, types):
    found = {}
    for item in text.strip().removesuffix(",").split(","):
        match = re.fullmatch(r"\s*(?:pub\s+)?(\w+)\s*:\s*(\w+)\s*", item)
        if not match or match[1] in found or match[2] not in types:
            raise ValueError(f"unsupported or repeated field {item!r}")
        found[match[1]] = match[2]
    return found


def generate(source):
    text = re.sub(r"//[^\n]*", "", source).strip()
    if "..." in text:
        raise ValueError("variadic calls are unsupported")
    if not text.isascii():
        raise ValueError("expected ASCII declarations")
    types = {k: v for k, v in SCALARS.items() if k != "char"}
    zero = {k: "false" if k == "bool" else "0.0" if k.startswith("f") else "0" for k in types}
    rt = []
    c = ["#include <stdint.h>", "#include <stdbool.h>", "#include <stddef.h>"]
    while record := STRUCT.match(text):
        name, body = record.groups()
        if name in types:
            raise ValueError(f"duplicate type {name}")
        members = fields(body, types)
        rt += ["#[repr(C)]", "#[derive(Clone, Copy)]", f"pub struct {name} {{",
               *(f"    pub {f}: {t}," for f, t in members.items()), "}", ""]
        zero[name] = name + " { " + ", ".join(f"{f}: {zero[t]}" for f, t in members.items()) + " }"
        types[name] = f"struct {name}"
        # Check the layout implied by the input against the real C tag, including internal padding.
        shadow = f"struct darwin_layout_{name}"
        c += [shadow + " { " + " ".join(f"{types[t]} {f};" for f, t in members.items()) + " };",
              f'_Static_assert(sizeof({shadow}) == sizeof(struct {name}) && '
              f'_Alignof({shadow}) == _Alignof(struct {name}), "{name} layout");']
        for field, t in members.items():
            c += [f'_Static_assert(offsetof({shadow}, {field}) == offsetof(struct {name}, {field}) && '
                  f'__builtin_types_compatible_p(__typeof__(((struct {name} *)0)->{field}), {types[t]}), '
                  f'"{name}.{field} layout");']
        text = text[record.end():].strip()
    block = re.fullmatch(r'unsafe\s+extern\s+"C"\s*\{([^{}]*)\}', text)
    if not block:
        raise ValueError('expected structs followed by one unsafe extern "C" block')
    text = block[1].strip()
    names = set()
    while text:
        match = FUNCTION.match(text)
        if not match:
            raise ValueError(f"unsupported declaration at {text[:50]!r}")
        name, listed, result = match.groups()
        if name in RESERVED or name.startswith(("rat_", "darwin_call_")):
            raise ValueError(f"reserved name {name}")
        if name in names or result not in types:
            raise ValueError(f"duplicate name or unsupported result for {name}")
        names.add(name)
        args = fields(listed, types)
        # One pointer to the addresses of live local values. Only the C side makes a Darwin
        # call with the original signature. No structure padding crosses as an integer.
        params = ", ".join(f"a{i}: {t}" for i, t in enumerate(args.values()))
        addresses = ", ".join(f"&a{i} as *const {t} as usize" for i, t in enumerate(args.values()))
        wrapper = "darwin_call_" + name
        rt += [f'unsafe extern "C" {{ fn {wrapper}(addresses: usize); }}',
               f"pub unsafe fn {name}({params}) -> {result} {{",
               f"    let mut reply: {result} = {zero[result]};",
               f"    let slots = [&mut reply as *mut {result} as usize, {addresses}];",
               f"    unsafe {{ {wrapper}(slots.as_ptr() as usize); }}", "    reply", "}", ""]
        expected = ", ".join(types[t] for t in args.values())
        actual = ", ".join(f"*(const {types[t]} *)slots[{i + 1}]" for i, t in enumerate(args.values()))
        c += [f'_Static_assert(__builtin_types_compatible_p(__typeof__({name}), {types[result]}({expected})), '
              f'"{name} signature");',
              f"void {wrapper}(uintptr_t addresses) {{",
              "    const uintptr_t *slots = (const uintptr_t *)addresses;",
              f"    *({types[result]} *)slots[0] = {name}({actual});", "}", ""]
        text = text[match.end():].strip()
    if not names:
        raise ValueError("no declared functions")
    return "\n".join(rt), "\n".join(c)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("declarations", type=Path)
    parser.add_argument("-o", type=Path, required=True, help="new directory for values.rt and values.c")
    args = parser.parse_args()
    try:
        rt, c = generate(args.declarations.read_text())
        args.o.mkdir()
        (args.o / "values.rt").write_text(rt)
        (args.o / "values.c").write_text(c)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
