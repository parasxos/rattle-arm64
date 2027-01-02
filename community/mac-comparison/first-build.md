# My proof passed. Why did my test fail?

The function promises 42 and returns 42. A test expects 43. Which mistake
will the compiler catch?

Try it on Apple Silicon with macOS 26 or newer and the Xcode Command Line
Tools. If you already use another Rattle port, skip the Homebrew command.
You can [install 0.4.2 in a private folder](README.md#try-042-without-changing-your-current-rattle-mac)
and use its full driver path below.

```sh
brew install parasxos/tap/rattle-arm64
```

## Give the same program two different expectations

In Terminal, create a small project in a temporary directory.

```sh
work="$(mktemp -d)"
cd "$work"
printf 'app main.rt std\n' > app.crates
cat > main.rt <<'RATTLE'
#[total]
fn answer() -> u8
    ensures { result ≡ 42 }
{
    42
}

fn main() -> u8 {
    answer()
}

#[test]
fn check_answer() {
    assert_eq!(answer(), 43);
}
RATTLE
```

With [0.4.3](https://github.com/parasxos/rattle-arm64/releases/tag/v0.4.3),
ask for both results at once.

```sh
rattle-mac report --json app.crates
```

Look for `"passed"` under `proof` and `"failed"` under `tests`. The command
exits with status 1. The proof checked the promise about `answer()`. The
test asked for a different number.

On 0.4.2 run the two steps separately. The first prints `Program MIR checked`.

```sh
rattle-mac app.crates -o answer
rattle-mac test app.crates
```

Both routes show `FAILED  app::check_answer: panicked`. Keep the contract
and implementation unchanged. Fix only the test.

```sh
sed -i '' 's/answer(), 43/answer(), 42/' main.rt
rattle-mac test app.crates
```

Now `app::check_answer` passes. The same issue came up in a real
[Maraca project](../maraca/README.md#run-both-on-the-same-starter).
The arithmetic was right. The test expected zero after an overflow that
should return `None`.

## Bring a project you already use

[Preview a .crates project](import.md) and try it on a copy. Then
[compare the two ports](comparison.md) with the same input. On the
two-crate example both programs printed 10. Only one default build
requested a proof check. Each trial keeps the other installation in place.

[What changes after twenty edits?](measured.md#twenty-edits-to-a-dependency)
On one M2 Max the default build reached 10 sooner with MPE. With checks
off on both kits, Rattle ARM64 had the shorter median after editing a
dependency.

| What you tried | Limit |
| --- | --- |
| Checked build | The verdict covers program MIR. It gives no theorem about the running Mac process. |
| Runtime tests | The test runner builds a separate unproved program. Use trusted code. |
| Moving a project | The checked importer handles local Rattle crates. It identifies unsupported foreign rows by line. |
| One combined report | [Try the reverse case](../../macos/package/dev/report-example/README.md) on 0.4.3. Keep the test at 42 and change the promise to 43. |
