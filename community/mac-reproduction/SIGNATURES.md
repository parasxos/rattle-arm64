# Offline signature inventory for the Mac kits

## Homebrew 0.4.3

The [2 January inventory](signatures-0.4.3-20270102.json) found six
native binaries on arm64 macOS 27.3. All six had valid ad hoc signatures.
None met the Developer ID requirement or had the hardened runtime flag.
The installed kit remains a development build.

The public `rattle` command now goes through a Homebrew script and the
kit's `bin/rattle` script. The earlier version used a link to the host
compiler. The 0.4.3 scan found 11 executable scripts and three links.

The [command pins](0.4.3-commands.json) come from `rattle/BUILDINFO.json`
inside [the base package](https://github.com/parasxos/rattle-arm64/tree/54497727b3e513f06901be9ea3fd3a996b5cf7c8).
We checked its archive digest against the [pinned formula](https://github.com/parasxos/homebrew-tap/blob/baad3874d3328e970dba17a0eb750dc01abae6ab/Formula/rattle-arm64.rb).
The installed metadata and all 15 listed files matched, including both
native helpers. This checks selected files. It does not authenticate
the whole installation or assess notarization.

```sh
root="$(brew --prefix rattle-arm64)"
python3 -IB community/mac-reproduction/signatures.py "$root"
python3 -IB community/mac-reproduction/check_signatures.py "$root"
```

Expect exit 1 from the inventory for this ad hoc kit. The second command
checks the refusal and the controls below.

## Homebrew 0.4.2

**Local development build.** On January 2, 2027 the installed kit on
arm64 macOS 27.3 had six valid **ad hoc** signatures. Every executable
failed Apple's Developer ID Application requirement. No executable had
the hardened runtime flag. The [observed inventory](signatures-2027-01-02.json)
includes both helpers under `share/rattle/host`, including `rattle-mac-check`.

Use the installation root above `libexec`. These commands use the system
Python environment you select and never run a kit program.

```sh
root=/opt/homebrew/Cellar/rattle-arm64/0.4.2
python3 -IB community/mac-reproduction/signatures.py "$root"
python3 -IB community/mac-reproduction/check_signatures.py "$root"
```

The [inventory](signatures.py) exits 1 on this kit. The
[negative control](check_signatures.py) exits 0. It also checks a
nonexecutable copy in a nested directory and requires signature failure
after a byte changes in a private copy.

The scan checks file headers throughout the installation regardless of
permissions. It lists nine executable scripts, 28 other script sources,
four generated Python bytecode files and four links separately. It
doesn't follow the command aliases or the two external Homebrew tool
links. All [recorded delivery hashes](0.4.2-delivery.json) matched.
The bytecode files account for the difference between 8,243 files in
`libexec` and the [earlier archive comparison](README.md#compare-every-installed-file-with-the-published-archives).
This scan doesn't authenticate every script or compare every data file.

[Static validation](darwin_signatures.py) uses Security.framework with
strict checks, all architectures and `kSecCSNoNetworkAccess`. The external
requirement uses the Apple anchor and both Developer ID extension checks
from [Apple TN3127](https://developer.apple.com/documentation/technotes/tn3127-inside-code-signing-requirements).
No signing identity or keychain search is requested. There is no online
revocation check. Provide `--team TEAM_ID` to require the release owner's
public Team ID. Exit 0 requires that option, matching delivery pins,
the expected executable layout and valid Developer ID signatures with hardened runtime on all
six executable files. Exit 2 indicates a usage or inspection failure.
This check only addresses native signatures. A newly signed kit will
need new delivery hashes and proof records tied to its signed compiler.

## Still required for a download

* An authorised release owner must select the distribution format,
  review the complete payload, sign the code and container with the
  appropriate identities, and check timestamps, entitlements and hashes.
* The owner must complete [Apple notarization](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution),
  inspect the result and staple and validate a real ticket for the final
  supported container. The macOS 27.3 `stapler(1)` manual says even
  `validate` contacts the ticket service. This offline scan makes no ticket
  assessment. The Homebrew directory is not a stapled container.
* Distribution and a normal download of the final bytes remain untested.
  On a clean supported Mac, preserve download quarantine and normal
  Gatekeeper settings. Record the downloaded hash, first launch and a
  successful checked program with no bypass. No such result is claimed here.
