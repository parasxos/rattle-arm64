# SPDX-License-Identifier: Apache-2.0
"""LLDB callbacks for the private, freshly built threaded example."""
import json
from pathlib import Path

import lldb

held = None
ended = False


def sample(frame, location, args):
    global held, ended
    pc = frame.GetPCAddress().GetFileAddress()
    thread = frame.GetThread()

    def reg(name):
        value = frame.FindRegister(name)
        if not value.IsValid() or value.GetError().Fail():
            raise ValueError(f"missing {name}")
        return value.GetValueAsUnsigned()

    def load(address, size):
        error = lldb.SBError()
        data = thread.GetProcess().ReadMemory(address, size, error)
        if error.Fail() or len(data) != size:
            raise ValueError(f"cannot sample {address:#x}")
        return int.from_bytes(data, "little")

    row = {f"x{i}": reg(f"x{i}") for i in (0, 1, 2, 3, 4, 5, 8, 9, 16, 19, 21, 29, 30)}
    slide = frame.GetPC() - pc
    row.update(pc=pc, tid=thread.GetThreadID(), sp=reg("sp"), slide=slide)
    if pc == gate:
        row.update(back=load(row["x16"] + 152, 8) - slide, saved=load(row["x16"], 8))
        if row["x8"] == 220:
            row.update(target=load(row["x5"] - 8, 8), job=[load(row["x4"] + 8*i, 8) for i in range(6)])
        if row["x8"] == 64:
            if row["x2"] not in (1, 2):
                raise ValueError("unexpected write size")
            row["payload"] = load(row["x1"], row["x2"])
    with Path("samples").open("a") as out:
        print(json.dumps(row), file=out)

    # Choose one schedule. Suspend only the parent, and only on its
    # successful return from clone. The child may have finished already.
    if pc == continuation and row["x0"] and not ended:
        held = thread
        if not thread.Suspend():
            return True
    if pc == gate and row["x8"] == 93:
        ended = True
        if held is not None and not held.Resume():
            return True
    return False


def __lldb_init_module(debugger, internal):
    global gate, continuation
    target = debugger.GetSelectedTarget()
    module = target.GetModuleAtIndex(0)
    gate, continuation, *others = json.loads(Path("sites").read_text())
    for pc in (gate, continuation, *others):
        address = module.ResolveFileAddress(pc)
        bp = target.BreakpointCreateBySBAddress(address)
        if not address.IsValid() or not bp.IsValid() or bp.GetNumLocations() != 1:
            raise ValueError(f"bad breakpoint at {pc:#x}")
        bp.SetScriptCallbackFunction(f"{__name__}.sample")
