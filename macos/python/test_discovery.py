# SPDX-License-Identifier: Apache-2.0
"""Shipping test: python3 -B macos/python/test_discovery.py --installed"""
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from rattle_py import _kit

HERE = Path(__file__).resolve().parent


class Discovery(unittest.TestCase):
    def test_missing_command(self):
        with patch.dict(os.environ, {"PATH": ""}), self.assertRaisesRegex(ValueError, "brew install"):
            _kit.discover()

    def test_explicit_driver_needs_a_prefix(self):
        import rattle_py
        with patch.dict(os.environ, {"RATTLE_PY_NATIVE": ""}):
            with self.assertRaisesRegex(ValueError, "explicit driver"):
                rattle_py.load(HERE / "scoreops.rt", driver="somewhere")

    @patch("platform.system", return_value="Darwin")
    @patch("platform.machine", return_value="arm64")
    def test_mixed_kit_refused(self, *unused):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            driver = path / "libexec/macos/bootstrap/build.py"
            driver.parent.mkdir(parents=True)
            driver.touch()
            binary = path / "bin/rattle-mac"
            binary.parent.mkdir()
            binary.write_text('#!/bin/sh\necho \'{"mixed": true}\'\nexit 2\n')
            binary.chmod(0o755)
            (path / "SOURCE").write_text("1" * 40)
            (path / "BUILDINFO.json").write_text(json.dumps(dict(
                arch="arm64", commands=["rattle-mac"], source="1" * 40, version="1")))
            with patch.dict(os.environ, {"PATH": str(binary.parent)}), self.assertRaisesRegex(
                    ValueError, "mixed"):
                _kit.discover()


def live_command(py, work, env):
    """Run the wheel's CLI on a copy of the demo and use the loopback page it starts."""
    shutil.copytree(HERE.parent / "page/demo", work / "demo")
    cmd = [py, "-IB", "-m", "rattle_py", "live", "demo/app.crates"]
    with subprocess.Popen(cmd, cwd=work, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, text=True) as server:
        try:
            if not select.select([server.stdout], [], [], 660)[0]:
                raise TimeoutError("live did not print its address")
            line = server.stdout.readline()
            if not line:
                raise RuntimeError("live stopped before serving the project")
            url = urlsplit(json.loads(line)["url"])
            if url.scheme != "http" or url.hostname != "127.0.0.1" or not url.port or not url.fragment:
                raise ValueError("expected a local live page")
            conn = HTTPConnection("127.0.0.1", url.port, timeout=30)
            try:
                conn.request("GET", "/")
                page = conn.getresponse()
                if page.status != 200 or b"<title>Rattle live page</title>" not in page.read():
                    raise RuntimeError("the installed wheel did not serve its page")
                headers = {"Origin": f"http://127.0.0.1:{url.port}", "X-Rattle-Token": url.fragment}
                conn.request("POST", "/api/action", json.dumps({"action": "add"}), headers)
                result = conn.getresponse()
                if result.status != 200 or json.load(result)["view"]["elements"][0]["text"] != "count 10":
                    raise RuntimeError("unexpected page after add")
            finally:
                conn.close()
        finally:
            server.send_signal(signal.SIGINT)
            try:
                server.wait(timeout=20)
            except subprocess.TimeoutExpired:
                server.kill()
                raise
        if server.returncode:
            raise RuntimeError(f"live exited with {server.returncode}")
    print("live served the page and add showed count 10")


def installed(native_package=None):
    """Only PATH from the user's shell is needed to locate the compiler."""
    with tempfile.TemporaryDirectory(prefix="rattle wheel ") as tmp:
        tmp = Path(tmp)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "RATTLE_", "VIRTUAL_ENV"))}

        def run(*args):
            subprocess.run(args, cwd=tmp, env=env, stdin=subprocess.DEVNULL, check=True)

        env["PIP_CONFIG_FILE"] = os.devnull
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        run(sys.executable, "-I", "-m", "venv", "venv")
        py = tmp / "venv/bin/python"
        pip = [py, "-I", "-m", "pip", "--isolated", "--disable-pip-version-check", "--no-cache-dir"]
        run(*pip, "wheel", "--no-index", "--no-deps", "--no-build-isolation", "-w", "wheels", HERE)
        run(*pip, "install", "--no-index", "--no-deps", "--find-links", "wheels", "rattle-arm64-py==0.1.0")
        run(py, "-I", "-m", "rattle_py", "doctor")
        run(py, "-I", "-c", """
from importlib.metadata import version
from pathlib import Path
import platform, rattle_py, sys
assert version("rattle-arm64-py") == "0.1.0"
assert platform.machine() == "arm64"
assert Path(rattle_py.__file__).is_relative_to(sys.prefix)
with rattle_py.imports(Path(rattle_py.__file__).parent / "examples"):
    import scoreops
    result = scoreops.advance(7, 3)
    assert result == 10 and scoreops.accepted(result, True)
    print("advance(7, 3) =", result)
    if len(sys.argv) > 1:
        from unittest import TestCase
        from unittest.mock import patch
        from rattle_py import runtime
        test = TestCase()
        with test.assertRaises(rattle_py.RattlePanic):
            scoreops.require_nonzero(0)
        test.assertEqual(scoreops.require_nonzero(37), 37)
        print("Isolated panic caught, next result 37")
        repeated = rattle_py.Redundant(scoreops.advance, repeatable=True)
        execute = runtime.execute
        def changed(*args, **kwargs):
            reply = execute(*args, **kwargs)
            return reply.replace(b"10", b"11") if call.call_count == 2 else reply
        with patch.object(runtime, "execute", side_effect=changed) as call:
            with test.assertRaises(rattle_py.Disagreement):
                repeated(7, 3)
            test.assertEqual(call.call_count, 2)
        test.assertEqual(repeated(7, 3), 10)
        print("Injected mismatch caught, next result 10")
        with test.assertRaisesRegex(ValueError, "in_process=True"):
            rattle_py.load_native(sys.argv[1])
        native = rattle_py.load_native(sys.argv[1], in_process=True)
        test.assertIs(native.opposite(True), False)
        with test.assertRaises(TypeError):
            native.opposite(1)
        with test.assertRaises(TypeError):
            rattle_py.Redundant(native.opposite, repeatable=True)
        test.assertEqual(native.halved(5.0), 2.5)
        print("Direct dylib calls returned False and 2.5")
""", *([native_package] if native_package else []))
        if native_package is None:
            live_command(py, tmp, env)


if __name__ == "__main__":
    if sys.argv[1:] == ["--installed"]:
        installed()
    else:
        unittest.main()
