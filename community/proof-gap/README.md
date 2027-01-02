# Proof Gap Lab on Apple Silicon

With Homebrew Rattle 0.4.3 on your PATH, run `./repeat.sh /path/to/proof-gap-lab` against a trusted local clone of [cmdaniel/proof-gap-lab](https://github.com/cmdaniel/proof-gap-lab/tree/5fda5911529aeb8cef4c9203287e218d2725aa20). The script exports that commit to the printed scratch directory, adds only the `aarch64-linux` target beside x86 in each library and writes two manifests. Each case keeps its own `case.log`.

The earlier Mac run checked the baseline. For `compiler_ceil`, the transfer of 2 from a balance of 2 to a balance of 1 should be blocked by a fee of 1. The faulty calculation instead yields balances of 0 and 3 with no fee. The script expects this return goal to fail at line 18. These are library checks on MIR. They cover neither native execution nor the full lab.
