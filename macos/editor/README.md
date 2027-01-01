# Rattle for Apple Silicon

Use VS Code 1.85 or newer on an Apple Silicon Mac with Apple's Command
Line Tools and the Homebrew rattle-arm64 kit 0.4.2. In Extensions, choose
Install from VSIX and select `rattle-arm64-0.1.0.vsix`. The extension uses
`rattle-mac` on PATH, also looking in `/opt/homebrew/bin`. It only runs
in trusted local workspaces. Tests and the debugger run native code.

## Fix a broken promise

1. Open a trusted empty folder. Run **Rattle: Create Contract Exercise**
   from the Command Palette. A fresh subfolder contains a small program.
2. Put the cursor on `answer` in the call in `main.rt`. Choose Go to
   Definition (F12). The declaration in `result.rt` promises 42.
3. Choose **Rattle: Check Contracts** from the editor context menu.
   Open the error in Problems. The goal says `result ≡ 42` and the
   function returns 43. The Rattle output has the full compiler report.
4. Change the body from `43` to `42`, keep the promise and save.
   Run **Rattle: Check Contracts** again. The error clears when you
   recheck and a successful build reports a program MIR verdict.
5. Choose **Rattle: Run One Test (Unproved)** and select
   `app::exact_answer`. Check the Rattle output for one pass.
6. Choose **Rattle: Check and Launch LLDB**. After a successful checked
   build the integrated terminal opens LLDB and runs to the native
   `main` breakpoint. Type `continue` to see 42, then `quit`.

## What gets checked

Commands work on saved files. Open a `.crates` file or any `.rt` or
`.antt` under it. The nearest folder with a manifest wins, with a choice
if several are present. Otherwise a single `.rt` is the input. Check and
debug expect a binary project. Tests use the last crate in the manifest
and the exact ID returned by the kit. Tests do not check proofs. A MIR
verdict concerns the program model. The executable, debugger and runtime
remain outside that claim. Keep project files unchanged during builds.
The first check can take a long time without matching library records.

Go to Definition finds declarations by spelling in up to 500 project
source files. It may show several candidates and does no type or import
resolution. Diagnostics use compiler source arrows and the first open
goal per error. Errors without source positions stay in Output. LLDB
opens at the native entry wrapper. There is no source stepping or VS Code
debug adapter. Close the terminal to discard its temporary executable.

## Build from a checkout

From the repository root, run `python3 -B macos/editor/package.py /tmp/out`.
The version comes from package.json. Only Python's standard library is
needed. The package includes the exercise, source and license files.

## Repeat the editor test

With VS Code in Applications, run
`sh macos/editor/check.sh /tmp` in a Mac login session. This builds twice,
compares the archives, installs the VSIX in a private extensions folder
and opens a separate hidden VS Code test instance with a fresh profile.
The trust prompt is disabled for this empty temporary workspace. The
test creates the exercise, jumps to its declaration, checks the failing
goal, changes only the body through the editor, saves, checks again,
selects the first test and launches LLDB. The script prints the directory
containing the VSIX, temporary profile, host.log and LLDB transcript.
