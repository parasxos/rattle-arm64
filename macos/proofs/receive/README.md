# One recvfrom call from a checked Mac build

Run from the checkout root on Apple Silicon with the installed kit and
Apple's command line tools. LLDB must be able to launch a local child.

```sh
python3 -B macos/proofs/receive/check.py --kit "$(brew --prefix rattle-arm64)/libexec"
```

[check.txt](check.txt) records one run. The thread ID, port and stack
addresses can change on each run. The build in [record.json](record.json)
is pinned. The script checks the hashes of the source, verified MIR, ELF,
signed Mach-O and tools, verifies the signature and runs
`rattle-mac-check` again. [runtime.py](../runtime.py) checks the launcher
and matches the guest text to the ELF, including each patched call.
The unique `mov x8, #207` followed by `svc #0` locates this call.

[loop.c](loop.c) binds both UDP sockets to 127.0.0.1, sends ABC to the
receiver, leaves it on descriptor 7 and executes [main.rt](main.rt)'s
binary. LLDB stops the same thread at guest entry, at the branch replacing
the call and at the next word. The check requires the unslid addresses and
compares both instruction words with the signed file. It reads the six
arguments, call number and all three buffers before and after the call.
The guest exits with 42.

[Trace.antt](Trace.antt) takes that run's observations as constants.
`matches` checks the entry, thread identity, call and return PCs, result
and buffers independently of any processor or host. The port comes from
the sender. AB and the 16 byte IPv4 address follow from the three byte
datagram and that port. The length changes from 128 to 16. The check
covers the entire source buffer, including the remaining 112 bytes.
The length word ends where the address begins in this build.

`checked` uses the existing `receive_turns` proof. Given a live process
with model thread 0 ready at the observed PC and the recorded bytes, the
guest row for recvfrom, the service decoded from these arguments and the
return ABI at the observed next PC, it constructs nine consecutive
`MacIoSteps`. The two events show the old length in the request and all
three returned prefixes in the reply. The resumed thread sees the recorded
bytes. The standalone kernel checks the claim without axioms and must
refuse the same proof at a claim with CB in place of AB.

The file extraction, LLDB recording and mapping of the observed thread to
model thread 0 are trusted. Entry to the trap is measured. The proof does
not construct that prefix from `MacLaunch`, prove the register decoder,
verify the shim or Darwin, or extend the MIR verdict to the executable.
