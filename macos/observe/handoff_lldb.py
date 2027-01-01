# SPDX-License-Identifier: Apache-2.0
"""LLDB callbacks for the private overlap.rt process launched by handoff.py."""

from pathlib import Path


held = None
woke = False


def sample(frame, location, internal_dict):
    pc = frame.GetPCAddress().GetFileAddress()
    registers = [frame.FindRegister(name) for name in
                 ("x0", "x1", "x2", "x3", "x4", "x5", "x8", "x9", "x16", "x17", "lr", "sp")]
    with Path("samples").open("a") as out:
        if any(not r.IsValid() or r.GetError().Fail() for r in registers):
            print("missing register", file=out)
            return True
        print(pc, frame.GetThread().GetThreadID(), frame.GetPC() - pc,
              *(r.GetValueAsUnsigned() for r in registers), file=out)

    # Concurrent stops in the shared copy loop can lose an LLDB callback.
    # After clone returns to the parent, let the child run to the wake.
    # If the child got there first, the parent can already continue.
    global held, woke
    if pc == continuation and registers[0].GetValueAsUnsigned() != 0 and not woke:
        held = frame.GetThread()
        if not held.Suspend():
            return True
    if pc == wake and not woke:
        woke = True
        if held is not None and not held.Resume():
            return True
    return False


def __lldb_init_module(debugger, internal_dict):
    target = debugger.GetSelectedTarget()
    module = target.GetModuleAtIndex(0)
    global continuation, wake
    continuation, wake, *others = map(int, Path("sites").read_text().split())
    for pc in (continuation, wake, *others):
        address = module.ResolveFileAddress(pc)
        bp = target.BreakpointCreateBySBAddress(address)
        if not address.IsValid() or not bp.IsValid() or bp.GetNumLocations() != 1:
            raise ValueError(f"unresolved breakpoint at {pc:#x}")
        bp.SetScriptCallbackFunction(f"{__name__}.sample")
