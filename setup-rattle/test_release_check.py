# SPDX-License-Identifier: Apache-2.0
"""Exercise release receipt handling with fixture logs, without a compiler."""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

import release_check as release

NEGATIVE = (1, 'goal returns\nresult = 8')
PASS = (0, release.report.VERDICT)
TESTS = (0, 'ok app::check\nignored app::later')


class Release(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.entry = self.root / 'app.crates'
        self.entry.write_text('app main.rt std')
        self.kits = {}
        pins = {}
        for version in ('0.4.2', '0.4.3'):
            kit = self.kits[version] = (self.root / version / 'libexec').resolve()
            kit.mkdir(parents=True)
            pins[version] = {'source': release.PINS[version]['source']}
            (kit / 'SOURCE').write_text(pins[version]['source'] + '\n')
            for path, key in release.TOOLS.items():
                tool = kit / path
                tool.parent.mkdir(parents=True, exist_ok=True)
                tool.write_text(version + '/' + path)
                pins[version][key] = release.digest(tool)
        fixtures = patch.object(release, 'PINS', pins)
        fixtures.start()
        self.addCleanup(fixtures.stop)

    def check(self, negative=NEGATIVE, proof=PASS, tests=TESTS, version='0.4.2'):
        kit = self.kits[version]

        def run(*cmd):
            if '--negative' in cmd:
                return negative
            self.assertEqual(cmd[2], kit / 'bin/rattle-mac')
            self.assertTrue(cmd[1].startswith(f'PATH={kit}/tools:'))
            if '--prove' in cmd:
                cmd[-1].write_bytes(b'image')
                return proof
            return tests
        with patch.dict(os.environ, RATTLE_PROOF_CACHE='off', GITHUB_SHA='abc'), \
                patch.object(release.report, 'run', run), contextlib.redirect_stdout(io.StringIO()):
            code = release.check(kit, self.entry, self.root, version)
        receipt = json.loads((self.root / 'rattle-receipt.json').read_text())
        xml = self.root / 'rattle-junit.xml'
        self.assertEqual(receipt['junit_sha256'], release.digest(xml))
        self.assertEqual(code, int(bool(receipt['counts']['failures'])))
        return code, receipt, ET.parse(xml).getroot()

    def test_receipt(self):
        for version, kit in self.kits.items():
            with self.subTest(version=version):
                code, data, suite = self.check(version=version)
                self.assertEqual(code, 0)
                self.assertEqual(data['kit'], version)
                self.assertEqual(data['source'], (kit / 'SOURCE').read_text().strip())
                for path, key in release.TOOLS.items():
                    self.assertEqual(data[key], release.digest(kit / path))
                self.assertEqual(data['counts'], dict(tests=4, failures=0, skipped=1))
                self.assertTrue(data['rejected_false_contract'])
                self.assertTrue(suite.find('testcase/skipped').get('message'))

    def test_default_and_wrong_version(self):
        self.assertEqual(release.identity(self.kits['0.4.2'])['kit'], '0.4.2')
        with self.assertRaisesRegex(ValueError, '0.4.2 SOURCE'):
            release.identity(self.kits['0.4.3'])
        with self.assertRaisesRegex(ValueError, '0.4.3 SOURCE'):
            release.identity(self.kits['0.4.2'], '0.4.3')

    def test_missing_diagnostic_and_unexpected_reuse(self):
        self.assertEqual(self.check(negative=(1, 'missing compiler'))[0], 1)
        self.assertEqual(self.check(negative=(0, NEGATIVE[1]))[0], 1)
        code, data, _ = self.check(proof=(0, 'Proof cache hit helper\n' + PASS[1]))
        self.assertEqual(code, 1)
        self.assertNotIn('output_sha256', data)

    def test_unchecked_and_failed(self):
        code, data, _ = self.check(proof=(0, 'no verdict'), tests=(1, 'FAILED  app::check: panic'))
        self.assertEqual((code, data['counts']['failures']), (1, 2))

    def assert_refused(self, version, path):
        with patch.dict(os.environ, RATTLE_PROOF_CACHE='off', GITHUB_SHA='abc'), \
                patch.object(release.report, 'run') as run:
            with self.assertRaisesRegex(ValueError, version + ' ' + path):
                release.check(self.kits[version], self.entry, self.root, version)
            run.assert_not_called()
        self.assertFalse((self.root / 'rattle-receipt.json').exists())
        self.assertFalse((self.root / 'rattle-junit.xml').exists())

    def test_changed_source_or_tool_stops_before_control(self):
        for version, kit in self.kits.items():
            for path in ('SOURCE', *release.TOOLS):
                with self.subTest(version=version, path=path):
                    file = kit / path
                    original = file.read_bytes()
                    file.write_bytes(original + b'x')
                    self.assert_refused(version, path)
                    file.write_bytes(original)

    def test_redirected_driver(self):
        driver = self.kits['0.4.2'] / 'bin/rattle-mac'
        other = self.root / 'other'
        driver.rename(other)
        driver.symlink_to(other)
        self.assert_refused('0.4.2', 'bin/rattle-mac')

    def test_refuse_cache(self):
        with patch.dict(os.environ, RATTLE_PROOF_CACHE='on'), self.assertRaises(ValueError):
            release.check(self.kits['0.4.2'], self.entry, self.root)


if __name__ == '__main__':
    unittest.main()
