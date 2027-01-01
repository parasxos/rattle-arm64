# Break on a Rattle call in LLDB

Use the Mac kit with checked builds, Node, Python 3.13 and Apple command
line tools. Start at the checkout root. The following commands build and
run the example under LLDB. Use only a trusted program, build record,
script and map. The map contains an absolute source path.

```sh
out=$(mktemp -d)
src=macos/debug/example/nested.rt
app="$out/program"
rattle-mac "$src" --prove -o "$app" --keep-image "$app.elf" \
    --keep-mir "$app.mir" --record "$app.json"
python3.13 -IB macos/debug/lines.py "$src" "$app"
lldb --no-lldbinit --batch -o 'command script import macos/debug/rattle_lldb.py' \
    -o 'rtbreak 10' -o run -o rtframes -o continue "$app"
```

On an M2 Max with macOS 27.3 and the 0.4.2 Homebrew kit on 1 January
2027, LLDB stopped on the `bl` to `app::leaf`. The top frame was
`app::adjust` on line 10, at `let value = leaf(next);`. The two callers
were `app::outer` on line 15 and `app::main` on line 20. The example
printed 31 and exited with status 0.

For an interactive session, omit `--batch` and everything after the import
except the program path. Use `rtbreak LINE`, `run` and `rtframes`.
The breakpoint is on the call instruction, after argument evaluation.
LLDB resolves addresses in the executable module, accounting for its
runtime slide. For caller frames the display looks one instruction before
the return address. Only app frames LLDB unwinds are shown.

## Where the lines come from

[lines.py](lines.py) checks the source, executable, retained ELF and
verdict MIR against the record, then writes a new `PROGRAM.lines.json`.
Both LLDB commands recheck the executable and source hashes. Regenerate
the map in a new build folder after edits. The record and map cannot
authenticate themselves.

The [ELF check](../validate.py) compares linked function bytes with the
Mac image. The map matches direct ARM64 calls to simple unqualified calls
in the source and [direct edges in the verdict MIR](calls.mjs). It skips
repeated targets, ambiguous paths and missing evidence. The source
scanner skips comments and strings. Use a single standalone app with
simple top level functions. Aliases, macros, conditional code, modules,
shadowing, indirect calls and generics are outside this model.

At Quick and O3 a direct branch can skip intermediate MIR callers. A
unique incoming call chain supplies context labelled `inlined (inferred)`
within the physical frame. Only its innermost surviving call is a
breakpoint location. A missing symbol on its own means the function may
have been inlined or removed. Quick kept only `app::main` for the
example, leaving no mapped calls. Builds with fallbacks are refused.

To reproduce an inferred frame, keep the leaf call in the Quick build.

```sh
sed 's/^fn leaf/#[inline(never)] fn leaf/' "$src" > "$out/inline.rt"
app="$out/inline"
rattle-mac "$out/inline.rt" --prove --quick -o "$app" --keep-image "$app.elf" \
    --keep-mir "$app.mir" --record "$app.json"
python3.13 -IB macos/debug/lines.py "$out/inline.rt" "$app"
```

With this edit, the Quick disassembly showed a direct call from
`app::outer` to `app::leaf`. The map placed the physical caller on
line 15 and the inferred inline frame `app::adjust` on line 10.
This check used the linked bytes without launching a second LLDB session.

These are sparse associations. There are no compiler line tables or
variable locations. The commands report unavailable values and leave
other instructions without a line. The MIR verdict establishes no
debugging or line mapping claim.

Run `python3.13 -B macos/debug/test_lines.py` for the offline tests.
