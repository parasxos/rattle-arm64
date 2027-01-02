#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check a trusted project with a pinned Mac driver, without proof reuse."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import report

# The sparse reporter checkout omits community/mac-reproduction. Keep these
# pins independent of the installed kit and its own checksum inventories.
DEFAULT_VERSION = '0.4.2'
TOOLS = {
    'bin/rattle-mac': 'driver_sha256',
    'bin/rattle-host': 'compiler_sha256',
    'share/rattle/host/build.py': 'build_sha256',
    'share/rattle/host/tests/test_runner.py': 'test_runner_sha256',
}
PINS = {
    '0.4.2': {
        'source': '5682cfff3f6e0c4182c35f7bc048be98712c1c17',
        'driver_sha256': '47472a91352c4a73074be58121f341e780f65976d654ba3e1b7848f6930c81f0',
        'compiler_sha256': '6021289df967dd6fa3c72d20e9d9232014cf8805835367e63a300f18463784d8',
        'build_sha256': '10fa292b021513e7a2f55d73b189b9e18ef40434aab2ec532309c8364b649fbc',
        'test_runner_sha256': '4b55cfe18775fc4c2fc1f338ac9d8d0257478b975b7a54e3ba85f3dc2c2f4072',
    },
    '0.4.3': {
        'source': '0a3e4cdcfb40fb52dc8281f6078f86300806147a',
        'driver_sha256': 'c757d40252ebfe61ffe632f73a32d90c812a58865750fd2beb51dae57b098ca7',
        'compiler_sha256': '669dccaaeaa7df05dd8eb9c972bf0fc20a8bcd1e3d30ec8b3dd17d2cb71db182',
        'build_sha256': '864a4b80ff0b8e9f4be7d41d8352ff7f50cd11708165f2715dabedcadcc7d913',
        'test_runner_sha256': 'b95b6eecefb30e783585aae52c90c67a6a72766904e9b016f1a407ebf4cca47f',
    },
}


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def identity(kit, version=DEFAULT_VERSION):
    if version not in PINS:
        raise ValueError(f'No release pins for Rattle {version}')
    pins = PINS[version]
    kit = kit.resolve()
    source = kit / 'SOURCE'
    if source.is_symlink() or not source.is_file() or source.read_text().strip() != pins['source']:
        raise ValueError(f'Expected the Rattle {version} SOURCE revision')
    for path, key in TOOLS.items():
        tool = kit / path
        if tool.resolve() != tool or not tool.is_file() or digest(tool) != pins[key]:
            raise ValueError(f'Expected the Rattle {version} {path}')
    return {'kit': version, **pins}


def control(kit):
    # Use the release's empty-prelude fixture. A missing tool or syntax
    # error must never count as a rejected postcondition.
    script = HERE.parent / 'macos/package/dev/host/control.py'
    with tempfile.TemporaryDirectory() as work:
        status, log = report.run(kit / 'tools/python3', '-IB', script, kit, '--negative', work)
        return (status == 1 and 'goal returns' in log and 'result = 8' in log
                and not (Path(work) / 'checked').exists())


def check(kit, project, dest, version=DEFAULT_VERSION):
    if os.environ.get('RATTLE_PROOF_CACHE') != 'off':
        raise ValueError('Set RATTLE_PROOF_CACHE=off for the release check')
    kit = kit.resolve()
    verified = identity(kit, version)
    # Run the checked launcher directly with the same PATH as the Homebrew wrapper.
    driver = ('/usr/bin/env', f'PATH={kit / "tools"}:{os.environ.get("PATH", os.defpath)}',
              kit / 'bin/rattle-mac')
    xml = dest / 'rattle-junit.xml'
    receipt = {
        'commit': os.environ['GITHUB_SHA'],
        'project': str(project),
        'entry_sha256': digest(project),
        **verified,
        'proof_cache': 'off',
        'limits': {
            'executable': 'The program verdict covers MIR only.',
            'tests': 'The test command builds a separate unproved program for the last crate.',
            'control': 'The false postcondition uses a minimal prelude.',
        },
    }
    rejected = control(kit)
    receipt['rejected_false_contract'] = rejected
    source = str(project.resolve())
    with tempfile.TemporaryDirectory() as work:
        output = Path(work) / 'app'
        status, log = report.run(*driver, source, '--prove', '-o', output)
        if not status and (not output.is_file() or 'Proof cache hit ' in log):
            status, log = 1, 'error: missing output or unexpected cache reuse'
        if not status and report.VERDICT in log.splitlines():
            receipt['output_sha256'] = digest(output)
    tests = report.run(*driver, 'test', source)
    report.report(project, (status, log), tests, xml)
    suite = ET.parse(xml).getroot()
    case = ET.SubElement(suite, 'testcase', classname='control', name='Reject false postcondition')
    if not rejected:
        ET.SubElement(case, 'failure', message='False contract rejection was not established')
        print('::error::Expected a failed proof for result = 8 with no executable')
    failures = len(suite.findall('testcase/failure'))
    suite.set('tests', str(len(suite)))
    suite.set('failures', str(failures))
    for node in suite.findall('testcase/skipped'):
        node.set('message', 'The test runner marked this test ignored')
    ET.ElementTree(suite).write(xml, encoding='utf-8', xml_declaration=True)
    receipt['junit_sha256'] = digest(xml)
    receipt['counts'] = {k: int(suite.get(k)) for k in ('tests', 'failures', 'skipped')}
    (dest / 'rattle-receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')
    return int(bool(failures))


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--kit', type=Path, required=True)
    cli.add_argument('--version', choices=PINS, default=DEFAULT_VERSION,
                     help='Require this exact kit version (default: %(default)s)')
    cli.add_argument('--dest', type=Path, required=True)
    cli.add_argument('project', type=Path)
    args = cli.parse_args()
    project = report.local(args.project)
    if not project or project.suffix not in ('.rt', '.crates'):
        cli.error('Choose a local .rt or .crates project')
    try:
        raise SystemExit(check(args.kit, project, args.dest, args.version))
    except (OSError, ValueError) as error:
        cli.error(str(error))
