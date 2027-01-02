# Browser examples

## Bit Loom

[Open the live demo](https://parasxos.github.io/rattle-arm64/#demo) or open `index.html` in a browser with WebAssembly enabled. No server, npm
dependencies or network connection are required. Edit the expression in
`pattern`, compile, and choose a row. The slider picks the input and every
square shows one bit of the result. The first example gives 4128831 for 42.
The download link saves the actual WebAssembly binary.

**Copy row link** shares a preset and its input, such as
[Weave for 42](https://parasxos.github.io/rattle-arm64/?preset=weave&x=42#demo).
It disappears when the function differs from the built-in examples.
**Copy pair link** points to one [recorded pair](https://parasxos.github.io/rattle-arm64/?pair=max-max#contribute).
Neither link includes editor text.

For native programs, read [Hello](../hello.rt) or the [scorekeeper](../live/main.rt)
and [run the examples on Apple Silicon](../package/dev/README.md).

The independent JavaScript compiler accepts one pure Rust-dialect function
called `pattern` taking and returning a `u32`. It emits a module with one
export and no imports. It handles integer bit operations, fixed shifts,
wrapping addition, subtraction and multiplication, and rotations. It rejects
ordinary addition, loops, memory, imports and contracts. This is a separate
experiment with a small subset of source syntax. It does not use the ARM64
compiler, implement its full diagnostics or establish any proof.

Test with Node.js 20 or later and Rust with the 2024 edition.

```sh
node macos/web/test.js
```

The check compares 469 results with separately compiled Rust functions,
including the three examples, and checks ten unsupported inputs. The
[workflow](../../.github/workflows/wasm.yml) also runs the page in Chrome.

[Watch the captioned introduction](https://parasxos.github.io/rattle-arm64/bit-loom.mp4)
or [rebuild the walkthrough](../walkthrough/README.md).

Click a row or use the slider. Press **−** or **+** to move one row at a time.
The digits under the slider show the result in four groups of eight bits.
Choose **Show source** to select the expression that produced
the output. The compiler records the first and last tokens of the expression,
including line numbers. Editing clears the selection report and invalidates the
compiled module until the next successful build. This language subset has one
expression, so all rows trace back to the same source span.

## Run a whole program

[Open the Rattle playground](https://parasxos.github.io/rattle-arm64/editor.html).
Run the program, change five to six and run again. The helper computes the
area of a square. The grid draws whatever small integer the program prints.
Use `tiles(true)` to see the compiler's type diagnostic.

The menu has six programs. Try the tile counter, read an in-memory file,
reverse standard input, overflow a byte, reuse a moved string or
[check a promise](https://parasxos.github.io/rattle-arm64/editor.html#proof).
In the last example, change only the return value to 43. The browser
prints 43. Save the source and build it in a fresh directory with
`rattle-mac app.rt --prove -o answer`. On Apple Silicon with version 0.4.2 or newer
the original passes and the edit fails. The check covers the program's
intermediate representation. The download contains only the source.

**Compile and run** (Command or Control + Enter) downloads 9.4 MB of compiler
and library data on first use. Later runs reuse those assets in the tab. A worker
checks the source, generates WebAssembly and runs the result. Editing clears
the previous result and interrupts a running worker. Save the current file
with **Save app.rt**. The browser sends no source, output or diagnostics.
Use one file. See the [compiler's limits](../mir/README.md#the-compiler-in-a-browser).
The playground skips proofs. Bit Loom stays a separate offline example.

On 1 January 2027 the staged page ran locally in Chrome 159 and Safari
27.3 on Apple Silicon. Both compiled the edit to six and printed 36,
showed distinct type and syntax diagnostics, then printed 25 on recovery.
The Safari WebDriver session activated the buttons through the DOM after
the page module loaded. The Chrome test runs on every Pages build.

### Serve the editor

Use a fresh directory. An HTTP origin on localhost or HTTPS is required
for workers and Web Crypto. The offline meetup archive links to the hosted
editor and avoids bundling the compiler.

```sh
site="$(mktemp -d)"
python3 -B macos/web/editor-assets.py "$site"
cp macos/web/{style.css,rattle.svg,space-grotesk.woff2} "$site"
node macos/web/test-editor.mjs "$site"
python3 -m http.server 8000 --bind 127.0.0.1 --directory "$site"
```

Open [the local editor](http://127.0.0.1:8000/editor.html). The Chrome test starts
a separate loopback server and a temporary profile. Set `CHROME` to the browser
executable if it is outside the standard Mac location. Pages uses the same
staging script and checks each deployed file against the build.

### Refresh the compiler

[The manifest](editor.json) records the source revision, compiler seed
identity, compressed length, SHA256 and each embedded file's length.
[The notices archive](editor-notices.zip) contains the project license and
the license and attribution files from the release source. The compiler
payload consists of a gzip stream containing the front end and the
interfaces, code generation interfaces and MIR of seven library crates
in [worker input order](../mir/front/session.mjs). No Mac executable
travels to the browser.

Use a full clean source checkout and the 0.4.2 Homebrew kit on Apple Silicon.
Use Node 20.19 or newer, Python 3.13 or newer and a new build folder. The
first command group builds the assets from the checkout using the kit's
installed compiler. The final command regenerates the manifest, notices
and payload. Run the staging and Chrome checks above before publishing.

```sh
export RATTLE_KIT="$(brew --prefix rattle-arm64)/libexec"
build="$(mktemp -d)"
export RATTLE_MIR_CACHE="$build/cache"
node --stack-size=8000 --max-old-space-size=4096 --input-type=module \
  -e "import { build } from './macos/mir/front/testing.mjs'; build(process.argv[1])" "$build"
python3 -B macos/web/editor-assets.py "$build" --pack "$RATTLE_KIT"
```

## Page assets

The homepage and Bit Loom share this directory. The [Pages workflow](../../.github/workflows/wasm.yml)
publishes the files in [the public list](public.txt) and the separate
[editor stage](editor-assets.py) from `main`.

The self-hosted Latin variable font is [Space Grotesk](https://github.com/floriankarsten/space-grotesk)
from [Fontsource 6.0.1](https://www.npmjs.com/package/@fontsource-variable/space-grotesk/v/6.0.1).
It is distributed under the [SIL Open Font License 1.1](OFL.txt).

For a project link, use the [landscape graphic](https://parasxos.github.io/rattle-arm64/rattle-arm64.png)
at 1280 by 640 pixels or the [website card](https://parasxos.github.io/rattle-arm64/share.png)
at 1200 by 630 pixels. Both show the Rattle ARM64 mark.

## Give a demo offline

Download the [meetup kit](https://parasxos.github.io/rattle-arm64/meetup.zip),
extract it and open `meetup.html`. Ask the audience to choose between two
sevens. Reveal the branches, then [compare seven pairs](../../community/maximum/README.md)
with a compiler of their choice. The archive includes the browser compiler,
two illustrated examples, the captioned movie and a foldable A4 sheet.

The Pages workflow builds the ZIP from the public list plus the project
license and notices. To create it locally, run
`python3 -B macos/web/pack.py meetup.zip` at the repository root with a
fresh output path. See the [print source](../walkthrough/handout.html).

The train scene is the [ray tracer’s town](../raytracer/README.md#two-larger-pictures-and-their-speed).
From this folder, `cwebp -lossless -m 6 ../raytracer/town.png -o town.webp`
reproduces the smaller web file with the same RGB pixels.

[Eight bytes too far](https://parasxos.github.io/rattle-arm64/slots.html)
uses JavaScript to encode a store at 40 aligned distances below X29.
The two sample offsets come from the [Linux experiment](../../community/stack).
The browser displays the encodings without executing ARM64 code.

[Which 7 wins?](https://parasxos.github.io/rattle-arm64/seven.html)
models reference binding in JavaScript. **Copy pair link** shares
only the two digits after binding. For example, [lower a to 6](https://parasxos.github.io/rattle-arm64/seven.html?a=6&b=7).
Both references were bound at 7 before the change. Compare the output with
[the C++ source](../../community/maximum/which-seven.cpp). The source
and recorded instructions work offline. The [Compiler Explorer link](https://github.com/compiler-explorer/compiler-explorer/blob/main/docs/API.md#get-clientstatebase64---opens-the-website-in-a-given-state)
opens just the two reference functions with ARM64 GCC 15.2 and
`-std=c++17 -O2`. Change `>` to `>=` in `via_gt` to see `gt` become
`ge`. The link needs an internet connection and includes no visitor input.

The [C challenge](seven.html#compare) opens [maximum.c](../../community/maximum/maximum.c)
with ARM64 GCC 15.2 and `-std=c99 -O2`. The two assembly listings come from
Compiler Explorer with `carm64g1520` and `armv8-cclang2110`. Reading the
assembly tells us which input register wins. Checking just the returned
integer would miss the difference.

[Where will it return?](https://parasxos.github.io/rattle-arm64/return.html)
uses row 23 of the [two Mac recordings](../../community/m4-max/README.md).
The button shifts X30 in a copy, keeping the destination fixed. The
[comparison page](compare.html) links each experiment to its original data.
The [Pi check](compare.html#hardware) reads kernel flags with a pinned copy of
[linux.c](../../community/flags/linux.c). The [two thread counts](compare.html#ordering)
come from a single [M2 Max guest run](../../community/flags/README.md#can-both-threads-read-zero).
The CPU table and [CSV](cpu-results.csv)
show [Punnerud’s original trial](https://github.com/punnerud/rattle-mpe/issues/12#issuecomment-8222165707).
Keep the counts for each CPU separate from later compiler revisions.

The [experiment feed](https://parasxos.github.io/rattle-arm64/feed.xml)
links to the standalone demonstrations. To add an entry, give it the
canonical page URL as its permanent ID, include a short summary and
update the feed date. The [host card](host.html) can be printed directly.

When you add a public page, include its canonical URL in [the sitemap](sitemap.xml).
The [IndexNow file](indexnow.txt) is a public ownership marker scoped to
`/rattle-arm64/`. Use its full URL as [keyLocation](https://www.indexnow.org/documentation)
when notifying search engines of changed pages. Both files stay out of the offline kit.
