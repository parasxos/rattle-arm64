# Stop and run again in Safari

Run [the browser check](test-editor-safari.py) from the repository root
with Python 3, Node 20 or newer, the installed Mac kit and Safari already
configured for WebDriver.

```sh
RATTLE_KIT="$(brew --prefix rattle-arm64)/libexec" python3 -B macos/web/test-editor-safari.py
```

The check uses a private Safari session and a temporary directory. It stages
the editor on loopback and builds two HTML files with the checkout's
`rattle-wasm.mjs --html` exporter. An existing `RATTLE_MIR_CACHE` for the
same kit can be reused.

## 1 January 2027

Passed on Apple Silicon, macOS 27.3 (26C62), Safari 27.3
(22626.1.17.11.6), Node 20.19.6 and Rattle 0.4.2. The staged editor
included the input examples (`editor.mjs` blob `a504b16c3`) and the
browser compiler in [editor.json](editor.json).

| Action | Observed |
| --- | --- |
| Stop the editor after the loop prints `first` | Stopped. Unsaved source and standard input stayed in the editor. |
| Start again and stop during compilation | Stopped. Both edits stayed intact. |
| Replace the source and run again | `second 42`, exit 0. |
| Shut down the server and open the first HTML file directly | With `["loop"]`, Stop ended the running worker. Arguments and standard input stayed intact. |
| Change only the arguments to `[]` and rerun | `ready`, exit 0. Standard input stayed intact. |
| Open the second HTML file directly and run | `second 42`, exit 0. |

The check observes the real `Worker.terminate()` call during each Stop.
Both exports used `file:` URLs and reported no HTTP resources in the page
timing entries. The Mac's network stayed enabled. Each export contains a
compiled program. Only the editor compiles source. These WebAssembly
runs skip proofs.
