"""Run five stress checks for the skill's command-line scripts."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import perf_counter


SCRIPTS = Path(__file__).resolve().parent


def require(condition, message):
    if not condition:
        raise AssertionError(message)


class Fixture:
    def __init__(self, root):
        self.root = root
        self.scratch = root / '.scratch'
        self.scratch.mkdir(parents=True)
        self.env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
        self.env.update(TMP=str(self.scratch), TEMP=str(self.scratch), TMPDIR=str(self.scratch))
        self.git('init', '--quiet')
        self.git('config', 'core.autocrlf', 'false')
        (root / '.gitignore').write_bytes(b'/.scratch/\n')
        (root / 'allowed.py').write_bytes(b'value = 1\n')
        (root / 'outside.py').write_bytes(b'value = 1\n')
        self.git('add', '.gitignore', 'allowed.py', 'outside.py')
        self.git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                 '-c', 'commit.gpgsign=false', '-c', 'core.hooksPath=.scratch/no-hooks',
                 'commit', '--quiet', '-m', 'Baseline')

    def run(self, *argv):
        return subprocess.run(argv, cwd=self.root, env=self.env, stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=30, check=False)

    def git(self, *args):
        result = self.run('git', *args)
        result.check_returncode()
        return result.stdout

    def script(self, name, *args):
        return self.run(sys.executable, '-B', str(SCRIPTS / name), *args)

    def gate(self, code):
        return self.script('diff_gate.py', '--root', str(self.root), '--allow', 'allowed.py',
                           '--verify-json', json.dumps([sys.executable, '-B', '-c', code]))


def require_success(result):
    require(result.returncode == 0,
            f'exit {result.returncode}: {(result.stderr or result.stdout)[:300]!r}')


def extract(fixture, path):
    result = fixture.script('extract_errors.py', str(path))
    require_success(result)
    return json.loads(result.stdout), len(result.stdout)


def large_log(fixture):
    path = fixture.scratch / 'passing.log'
    errors = [f'AssertionError: exact failure {index:02}' for index in range(10)]
    expected = []
    with path.open('wb') as stream:
        for index, error in enumerate(errors):
            for line in range(index * 10_000, (index + 1) * 10_000):
                stream.write(f'PASS test_{line:06}: ordinary passing diagnostic\n'.encode('ascii'))
            stream.write((error + '\n').encode('ascii'))
            expected.append({'line': (index + 1) * 10_001, 'text': error})

    started = perf_counter()
    report, output_bytes = extract(fixture, path)
    elapsed = perf_counter() - started
    input_bytes = path.stat().st_size
    require(report['input_lines'] == 100_010 and report['input_chars'] == input_bytes,
            'input count mismatch')
    require(report['errors'] == expected and report['matched_lines'] == 10,
            'exact error text or line numbers differ')
    require(report['omitted_lines'] == 0 and not report['truncated'], 'errors were truncated')
    require(output_bytes < input_bytes / 100, 'compression was below 99%')
    return f'{input_bytes:,} to {output_bytes:,} bytes, {elapsed:.3f}s extraction'


def long_line(fixture):
    path = fixture.scratch / 'long.log'
    marker = 'AssertionError: assertion passed before the late failure'
    path.write_bytes(b'PASS padded ' + b'x' * 70_000 + b' ' * 200 + marker.encode('ascii') + b'\n')
    report, output_bytes = extract(fixture, path)
    require(report['input_lines'] == 1 and report['input_chars'] == path.stat().st_size,
            'physical line was split or miscounted')
    require(report['truncated'] and report['omitted_lines'] == 0, 'expected clipped preview')
    require(len(report['errors']) == 1 and report['errors'][0]['line'] == 1
            and marker in report['errors'][0]['text'], 'late explicit error missing')
    return f'{path.stat().st_size:,} bytes on one line, {output_bytes:,}-byte report'


def unicode_paths(fixture):
    folder = fixture.scratch / 'répertoire 東京'
    folder.mkdir()
    path = folder / 'budget notes.md'
    payload = 'café\r\n東京\r\n'.encode('utf-8')
    path.write_bytes(payload)
    relative = path.relative_to(fixture.root).as_posix()
    audit = fixture.script('context_budget.py', '--root', str(fixture.root), relative)
    require_success(audit)
    report = json.loads(audit.stdout)
    require(report['files'] == [{'path': relative, 'bytes': len(payload), 'lines': 2,
                                 'estimated_tokens': (len(payload) + 3) // 4,
                                 'oversized': False, 'truncated': False}], 'audit counts or path differ')

    home = folder / 'codex home'
    fixture.env['CODEX_HOME'] = str(home)
    destination = home / 'agents'
    profiles = {'explorer.toml', 'worker.toml', 'reviewer.toml'}
    first = fixture.script('install_agents.py')
    require_success(first)
    require(first.stdout.count(b'INSTALLED ') == 3
            and {item.name for item in destination.iterdir()} == profiles, 'installed profiles differ')
    before = {name: ((destination / name).read_bytes(), (destination / name).stat().st_mtime_ns)
              for name in profiles}
    second = fixture.script('install_agents.py')
    require_success(second)
    require(second.stdout.count(b'UNCHANGED ') == 3 and all(
        (destination / name).read_bytes() == content and (destination / name).stat().st_mtime_ns == mtime
        for name, (content, mtime) in before.items()
    ) and {item.name for item in destination.iterdir()} == profiles, 'reinstall modified profiles')
    return f'{len(payload)} bytes, 2 CRLF lines, 3 unchanged profiles'


def canceled_staged_change(fixture):
    path = fixture.root / 'outside.py'
    baseline = path.read_bytes()
    path.write_bytes(b'value = 2\n')
    fixture.git('add', 'outside.py')
    path.write_bytes(baseline)
    require(not fixture.git('diff', 'HEAD', '--', 'outside.py')
            and fixture.git('diff', '--cached', '--name-only') == b'outside.py\n',
            'fixture did not isolate a canceled staged change')
    result = fixture.gate('raise SystemExit(91)')
    require(result.returncode != 0 and b'outside.py:1 Changed path is outside the allowlist' in result.stdout
            and b'Verification exited' not in result.stdout,
            'gate did not reject the staged path before verification')
    return 'outside.py rejected with an empty working-tree diff against HEAD'


def noisy_failure(fixture):
    count = 20_000
    line = b'passing verification detail ' + b'x' * 100 + b'\n'
    error_line = b'AssertionError: final verification failure\n'
    verify = (f'import sys; sys.stdout.buffer.write({line!r} * {count}); '
              f'sys.stdout.flush(); sys.stderr.buffer.write({error_line!r}); '
              'raise SystemExit(23)')
    result = fixture.gate(verify)
    output = result.stdout + result.stderr
    emitted = len(line) * count + len(error_line)
    require(result.returncode != 0 and b'Verification exited with status 23' in output
            and error_line.rstrip() in output, 'failed command status or last error missing')
    require(len(output) <= 1_024 and len(output.splitlines()) == 1, 'gate response was unbounded')
    return f'{emitted:,} command bytes, {len(output):,} gate bytes'


def main():
    checks = (('100,000 passing lines and 10 exact errors', large_log),
              ('Late root error on a long physical line', long_line),
              ('Unicode and space paths for CRLF audit and reinstall', unicode_paths),
              ('Canceled staged change outside the allowlist', canceled_staged_change),
              ('Bounded output from a noisy failing command', noisy_failure))
    passed = 0
    with tempfile.TemporaryDirectory(prefix='lean-codex-extra-') as directory:
        for number, (label, check) in enumerate(checks, 1):
            started = perf_counter()
            try:
                detail = check(Fixture(Path(directory) / f'case-{number}'))
            except (AssertionError, OSError, subprocess.SubprocessError, ValueError) as error:
                print(f'FAIL {label} ({perf_counter() - started:.3f}s) - {error}')
            else:
                passed += 1
                print(f'PASS {label} ({perf_counter() - started:.3f}s) - {detail}')
    print(f'RESULT {passed}/{len(checks)} stress tests passed')
    return int(passed != len(checks))


if __name__ == '__main__':
    raise SystemExit(main())
