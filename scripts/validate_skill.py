#!/usr/bin/env python3
"""Stdlib-only regression harness. Run from any directory with Python 3.11+."""
import ast
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import tomllib

SKILL = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL / 'scripts'
RESULTS = []
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', GIT_TERMINAL_PROMPT='0')


def run(argv, cwd=None, timeout=30):
    return subprocess.run([str(x) for x in argv], cwd=cwd, env=ENV,
                          capture_output=True, text=True, encoding='utf-8',
                          errors='replace', timeout=timeout)


def command(script, *args):
    return run([sys.executable, '-B', SCRIPTS / script, *args])


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def record(label, callback):
    try:
        callback()
        RESULTS.append((label, True, ''))
    except Exception as exc:
        RESULTS.append((label, False, str(exc).replace('\n', ' ')[:240]))


def git(root, *args):
    result = run(['git', '-C', root, *args])
    require(result.returncode == 0, result.stderr[:240])
    return result.stdout


def expect(result, ok=True, contains=None):
    output = result.stdout + result.stderr
    require((result.returncode == 0) == ok, f'exit={result.returncode}: {output[:200]}')
    if contains:
        require(contains in output, f'missing {contains!r}: {output[:200]}')
    return output


def data(result, ok=True):
    expect(result, ok)
    require(len(result.stdout.splitlines()) < 25, 'JSON output exceeds 24 lines')
    return json.loads(result.stdout)


def structure():
    text = (SKILL / 'SKILL.md').read_text(encoding='utf-8')
    parts = text.split('---', 2)
    require(len(parts) == 3 and parts[0] == '', 'missing frontmatter')
    pairs = {}
    for line in parts[1].strip().splitlines():
        match = re.fullmatch(r'(name|description): ([^\n]+)', line)
        require(match is not None, 'frontmatter must use simple YAML scalars')
        key, value = match.groups()
        require(key not in pairs, 'duplicate frontmatter key')
        require(': ' not in value and ' #' not in value and value[0] not in '{}[]&*!|>@`\"\'', 'unsafe YAML scalar')
        pairs[key] = value
    require(pairs.get('name') == 'lean-codex-engine', 'incorrect name')
    require(0 < len(pairs.get('description', '')) < 300, 'description length')
    require(len(text.splitlines()) < 220, 'line budget exceeded')
    require(len(text.split()) < 1800, 'word budget exceeded')
    for md in [SKILL / 'SKILL.md', *SKILL.glob('references/*.md')]:
        for link in re.findall(r'\]\(([^)]+)\)', md.read_text(encoding='utf-8')):
            if '://' in link or link.startswith('#'):
                continue
            target = (md.parent / link.split('#')[0]).resolve()
            require(target.is_relative_to(SKILL) and target.exists(), f'dead/escaping link: {link}')
    for script in SCRIPTS.glob('*.py'):
        tree = ast.parse(script.read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            names = [x.name for x in node.names] if isinstance(node, ast.Import) else [node.module] if isinstance(node, ast.ImportFrom) else []
            for name in names:
                require(name.split('.')[0] in sys.stdlib_module_names, f'nonstdlib import: {name}')


def profiles():
    for role, effort in [('explorer', 'low'), ('worker', 'medium'), ('reviewer', 'high')]:
        item = tomllib.loads((SKILL / 'references/subagents' / f'{role}.toml').read_text(encoding='utf-8'))
        required = {'name', 'description', 'developer_instructions', 'sandbox_mode', 'model_reasoning_effort', 'model_verbosity'}
        require(required <= item.keys(), 'missing required profile keys')
        require(item['name'] == role and item['description'] and item['developer_instructions'], 'missing profile fields')
        require(item['model_reasoning_effort'] == effort and item['model_verbosity'] == 'low', 'profile budgets')
        require(item['sandbox_mode'] == ('workspace-write' if role == 'worker' else 'read-only'), 'sandbox intent')
        if role == 'explorer':
            require('<= 15 lines' in item['developer_instructions'] and 'zero raw code blocks' in item['developer_instructions'], 'explorer cap')
        if role == 'reviewer':
            require('<= 10 lines' in item['developer_instructions'] and 'items only' in item['developer_instructions'], 'reviewer cap')
    config = tomllib.loads((SKILL / 'references/agents-config.toml').read_text(encoding='utf-8'))
    require(config['agents']['enabled'] and config['agents']['max_concurrent_threads_per_session'] == 2, 'config defaults')


def main():
    record('metadata, links, limits, stdlib syntax', structure)
    record('three profiles and config TOML', profiles)
    def platform_policy():
        for name in ['context_budget.py', 'extract_errors.py', 'diff_gate.py', 'install_agents.py']:
            code = (SCRIPTS / name).read_text(encoding='utf-8', errors='replace')
            require('from pathlib import ' in code, f'{name}: pathlib missing')
            for node in ast.walk(ast.parse(code)):
                if not isinstance(node, ast.Call):
                    continue
                kwargs = {k.arg: k.value.value for k in node.keywords if isinstance(k.value, ast.Constant)}
                require(kwargs.get('shell') is not True, f'{name}: shell=True')
                attr = getattr(node.func, 'attr', '')
                if attr in {'read_text', 'write_text', 'open'}:
                    mode = kwargs.get('mode', node.args[0].value if attr == 'open' and node.args and isinstance(node.args[0], ast.Constant) else 'r')
                    if attr != 'open' or 'b' not in mode:
                        require(kwargs.get('encoding') == 'utf-8' and kwargs.get('errors') == 'replace', f'{name}: text I/O encoding')
            require(not re.search(r'\[\s*[\"\x27](?:sed|grep|awk)[\"\x27]', code), f'{name}: Unix-only executable')
    record('cross-platform pathlib, UTF-8 text I/O, no shell-only tools', platform_policy)
    temporary_path = None
    try:
        with tempfile.TemporaryDirectory(prefix='test-lean-codex-engine-') as temp:
            temporary_path = Path(temp)
            root = temporary_path / 'repo'
            root.mkdir()
            git(root, 'init', '-q')
            git(root, 'config', 'user.name', 'Skill Harness')
            git(root, 'config', 'user.email', 'harness@example.invalid')
            baseline = {
                'calc.py': 'def add(a, b):\n    return a - b\n',
                'main.py': 'from calc import add\ndef total():\n    return add(2, 3) * 2\n',
                'test_app.py': 'from calc import add\nfrom main import total\nassert add(2, 3) == 5\nassert total() == 5\n',
                'other.py': 'value = 1\n',
                '.gitignore': '__pycache__/\n',
                'AGENTS.md': 'Respect the target contract. ' * 6000 + '\n',
            }
            for name, content in baseline.items():
                (root / name).write_text(content, encoding='utf-8')
            git(root, 'add', '.')
            git(root, 'commit', '-qm', 'deliberate two-file regression fixture')
            verify = json.dumps([sys.executable, '-B', 'test_app.py'])

            def gate(*extra, allowed=('calc.py', 'main.py'), verification=verify):
                args = ['--root', str(root), '--verify-json', verification]
                for path in allowed:
                    args += ['--allow', path]
                return command('diff_gate.py', *args, *extra)

            def audit():
                result = command('context_budget.py', '--root', root, 'calc.py')
                value = data(result)
                require('AGENTS.md' in result.stdout, 'default instructions omitted')
                require('estimated_tokens' in result.stdout, 'token estimate unlabeled')
                require(len(result.stdout.encode()) < len(baseline['AGENTS.md'].encode()) * .15, 'audit compression <=85%')
                require(value is not None, 'empty audit')
                data(command('context_budget.py', '--root', root, '--max-bytes', '32', 'calc.py'))
                data(command('context_budget.py', '--root', root, 'missing.txt'), False)
                data(command('context_budget.py', '--root', root, '../outside.txt'), False)
            record('context budget, compression, missing and escape paths', audit)

            log = temporary_path / 'ci.log'
            noisy = '\n'.join(f'PASS test_{i}: ordinary passing diagnostic output' for i in range(500))
            noisy += '\nTraceback (most recent call last):\n  File "calc.py", line 2, in add\n    assert actual == 5\nAssertionError: expected 5, got -1\n'
            log.write_text(noisy, encoding='utf-8')

            def errors():
                result = command('extract_errors.py', log)
                value = data(result)
                require('expected 5' in result.stdout and 'calc.py' in result.stdout, 'root/frame lost')
                require('PASS test_' not in result.stdout, 'passing noise leaked')
                require(len(result.stdout.encode()) < len(noisy.encode()) * .10, 'log compression <=90%')
                require(value['input_lines'] >= 500, 'input measurement')
                empty = temporary_path / 'empty.log'
                empty.write_text('', encoding='utf-8')
                require(data(command('extract_errors.py', empty))['errors'] == [], 'empty log')
                data(command('extract_errors.py', temporary_path / 'absent.log'), False)
            record('500-line log, traceback, >90% compression and empty input', errors)

            def log_limits():
                huge = temporary_path / 'huge.log'
                huge.write_text(''.join(f'ERROR: root problem {i}\n' for i in range(120)), encoding='utf-8')
                value = data(command('extract_errors.py', huge, '--max-lines', '4', '--max-chars', '100'))
                require(len(value['errors']) <= 4 and value['truncated'], 'truncation not disclosed')
                huge.write_bytes(b'\x1b[31mERROR: bad encoding \xff\x1b[0m\n')
                require('ERROR' in command('extract_errors.py', huge).stdout, 'ANSI/encoding error lost')
            record('log budget, ANSI and malformed encoding', log_limits)

            def crlf():
                windows_log = temporary_path / 'windows.log'
                windows_log.write_bytes(b'PASS ordinary\r\nAssertionError: assertion passed when rejection was expected\r\n  at run (app.js:2:1)\r\n')
                result = data(command('extract_errors.py', windows_log))
                require(result['input_lines'] == 3 and any('AssertionError:' in x['text'] for x in result['errors']), 'explicit error suppressed by passing message')
                text_path = root / 'crlf.txt'
                text_path.write_bytes(b'alpha\r\nbeta\r\n')
                result = data(command('context_budget.py', '--root', root, 'crlf.txt'))
                require(next(x for x in result['files'] if x['path'] == 'crlf.txt')['lines'] == 2, 'CRLF count')
                text_path.unlink()
            record('CRLF files/logs and exception-vs-passing-message regression', crlf)

            def installer():
                destination = temporary_path / 'config with spaces' / 'agents'
                expect(command('install_agents.py', '--dest', destination), True, 'INSTALLED')
                require(len(list(destination.glob('*.toml'))) == 3, 'role count/config copied as role')
                expect(command('install_agents.py', '--dest', destination), True, 'UNCHANGED')
                require(not list(destination.glob('*.bak*')), 'idempotence created backups')
                target = destination / 'explorer.toml'
                previous = b'# user bytes\r\n\xff\r\n'
                target.write_bytes(previous)
                expect(command('install_agents.py', '--dest', destination))
                require((destination / 'explorer.toml.bak').read_bytes() == previous, 'backup was not lossless')
                target.write_bytes(b'second version\r\n')
                expect(command('install_agents.py', '--dest', destination))
                require((destination / 'explorer.toml.bak.1').read_bytes() == b'second version\r\n', 'backup collision')
                require((destination / 'explorer.toml.bak').read_bytes() == previous, 'original backup overwritten')
                expect(command('install_agents.py', '--dest', destination), True, 'UNCHANGED')
                target.unlink()
                target.mkdir()
                expect(command('install_agents.py', '--dest', destination), False, 'non-regular')
            record('installer creation, idempotence, lossless backups and invalid target', installer)

            def offline_installer():
                script = SCRIPTS / 'install_agents.py'
                tree = ast.parse(script.read_text(encoding='utf-8', errors='replace'))
                allowed = {'argparse', 'os', 'pathlib', 'sys', 'tempfile', 'tomllib'}
                for node in ast.walk(tree):
                    names = [x.name for x in node.names] if isinstance(node, ast.Import) else [node.module] if isinstance(node, ast.ImportFrom) else []
                    require(all(name in allowed for name in names), 'installer gained a network/process dependency')
                home = temporary_path / 'offline codex home'
                probe = (
                    'import os,sys,runpy; '
                    f'os.environ["CODEX_HOME"]={str(home)!r}; '
                    'blocked=[]\n'
                    'def guard(event,args):\n'
                    ' if event.startswith(("socket.","subprocess.","os.exec","os.spawn")) or event=="os.system":\n'
                    '  blocked.append(event); raise RuntimeError("Offline violation: "+event)\n'
                    'sys.addaudithook(guard)\n'
                    f'sys.argv=[{str(script)!r}]\n'
                    f'runpy.run_path({str(script)!r},run_name="__main__")\n'
                )
                expect(run([sys.executable, '-B', '-c', probe]), True, str(home / 'agents'))
                require(len(list((home / 'agents').glob('*.toml'))) == 3, 'CODEX_HOME ignored')
                # Exercise the unset-variable fallback without writing to the real home.
                fallback = temporary_path / 'mock user home'
                probe = (
                    'import os,sys,runpy; from unittest.mock import patch; '
                    'from pathlib import Path; os.environ.pop("CODEX_HOME",None)\n'
                    f'sys.argv=[{str(script)!r}]\n'
                    f'with patch.object(Path,"home",return_value=Path({str(fallback)!r})):\n'
                    f' runpy.run_path({str(script)!r},run_name="__main__")\n'
                )
                expect(run([sys.executable, '-B', '-c', probe]), True, str(fallback / '.codex' / 'agents'))
            record('installer offline network guard, CODEX_HOME and home fallback', offline_installer)

            def denied_installer():
                script = SCRIPTS / 'install_agents.py'
                destination = temporary_path / 'denied agents'
                probe = (
                    'import sys,runpy; from unittest.mock import patch; from pathlib import Path\n'
                    f'sys.argv=[{str(script)!r},"--dest",{str(destination)!r}]\n'
                    f'with patch.object(Path,"mkdir",side_effect=PermissionError(13,"Permission denied",{str(destination)!r})):\n'
                    f' runpy.run_path({str(script)!r},run_name="__main__")\n'
                )
                result = run([sys.executable, '-B', '-c', probe])
                output = expect(result, False, str(destination))
                require(result.returncode == 1 and 'Permission denied' in output and '--dest' in output, 'permission diagnostic')
                require('Traceback' not in output and not destination.exists(), 'unclean permission exit')
            record('installer permission failure: path, exit 1, no traceback', denied_installer)

            record('deliberate multi-file bug fails verification', lambda: expect(gate(), False))
            fixed = {'calc.py': 'def add(a, b):\n    return a + b\n', 'main.py': 'from calc import add\ndef total():\n    return add(2, 3)\n'}
            for name, content in fixed.items():
                (root / name).write_text(content, encoding='utf-8')

            def passes():
                result = gate()
                expect(result, True, 'PASS')
                diff = git(root, 'diff', 'HEAD')
                require(len(result.stdout.encode()) < len(diff.encode()) * .15, 'PASS compression <=85%')
            record('minimal two-file repair passes and compresses >85%', passes)
            def crlf_gate():
                (root / 'calc.py').write_bytes(fixed['calc.py'].replace('\n', '\r\n').encode('utf-8'))
                expect(gate(), True, 'PASS')
                (root / 'calc.py').write_text(fixed['calc.py'], encoding='utf-8', errors='replace')
            record('diff gate accepts Windows CRLF sources', crlf_gate)

            def scope():
                (root / 'other.py').write_text('value = 2\n', encoding='utf-8')
                expect(gate(), False, 'other.py')
                git(root, 'add', 'other.py')
                expect(gate(), False, 'other.py')
                (root / 'other.py').write_text(baseline['other.py'], encoding='utf-8')
                git(root, 'add', 'other.py')
                (root / 'untracked file.py').write_text('value = 2\n', encoding='utf-8')
                expect(gate(), False, 'untracked file.py')
                (root / 'untracked file.py').unlink()
            record('scope-creep trap: unstaged, staged and untracked', scope)

            def rename_delete():
                git(root, 'mv', 'other.py', 'renamed file.py')
                expect(gate(), False)
                git(root, 'mv', 'renamed file.py', 'other.py')
                (root / 'other.py').unlink()
                expect(gate(), False, 'other.py')
                (root / 'other.py').write_text(baseline['other.py'], encoding='utf-8')
            record('rename endpoints and deletions cannot evade scope', rename_delete)

            def debug():
                (root / 'calc.py').write_text(fixed['calc.py'] + 'print("debug")\n', encoding='utf-8')
                expect(gate(), False, 'calc.py:3')
                expect(gate('--allow-debug', 'calc.py:3'), True, 'PASS')
                (root / 'calc.py').write_text(fixed['calc.py'], encoding='utf-8')
                expect(gate('--max-lines', '1'), False)
                expect(gate(allowed=('../calc.py',)), False)
                expect(gate(allowed=(str(root / 'calc.py'),)), False)
            record('debug line, explicit exception, diff limit and path escapes', debug)

            def verification_failures():
                expect(gate(verification='[]'), False)
                expect(gate(verification=json.dumps(['nonexistent-lean-command-123'])), False)
                expect(gate(verification=json.dumps([sys.executable, '-c', 'raise SystemExit(2)'])), False)
                expect(gate('--timeout', '1', verification=json.dumps([sys.executable, '-c', 'import time; time.sleep(5)'])), False)
                mutate = 'from pathlib import Path; Path("calc.py").write_text("changed = True\\n")'
                expect(gate(verification=json.dumps([sys.executable, '-c', mutate])), False)
                (root / 'calc.py').write_text(fixed['calc.py'], encoding='utf-8')
            record('empty/missing/failed/timed-out/mutating verification', verification_failures)

            def binary():
                path = root / 'image.bin'
                path.write_bytes(b'\x00\x01\x02')
                expect(gate(allowed=('calc.py', 'main.py', 'image.bin')), False)
                expect(gate('--allow-binary', 'image.bin', allowed=('calc.py', 'main.py', 'image.bin')), True, 'PASS')
                path.unlink()
            record('binary changes require explicit allowance', binary)

            def worktrees():
                owned = temporary_path / 'owned-worktree'
                git(root, 'worktree', 'add', '--detach', str(owned), 'HEAD')
                (owned / 'other.py').write_text('user_data = 7\n', encoding='utf-8')
                git(root, 'worktree', 'lock', str(owned))
                before = git(root, 'worktree', 'list', '--porcelain')
                result = command('context_budget.py', '--root', root)
                data(result)
                require('locked' in result.stdout, 'locked worktree not reported')
                require(git(root, 'worktree', 'list', '--porcelain') == before, 'audit mutated worktrees')
                require((owned / 'other.py').read_text() == 'user_data = 7\n', 'dirty data lost')
                git(root, 'worktree', 'unlock', str(owned))
                (owned / 'other.py').write_text(baseline['other.py'], encoding='utf-8')
                git(root, 'worktree', 'remove', str(owned))
            record('orphan trap: report locked/dirty worktree without deletion', worktrees)

            def policy():
                text = (SKILL / 'SKILL.md').read_text(encoding='utf-8')
                for fragment in ['request approval before expanding edit scope', 'Empty extraction does not prove success', 'finally-style', 'close_agent', 'tool is unavailable', 'pre-existing worktrees']:
                    require(fragment in text, f'missing guard: {fragment}')
                for fragment in ['Call `close_agent` for every owned subagent if that tool exists', 'verify zero running/active subagents remain', "runtime's status/list tool", 'Note completed thread IDs concisely', 'If status cannot be verified']:
                    require(fragment in text, f'missing cleanup fallback: {fragment}')
                for fragment in ['1–2 files', '30 changed lines', 'spawn no explorer, worker, or reviewer', '3+ files or high-complexity', 'four-line contract', '`scripts/diff_gate.py` at the end', '<= 15 lines', '<= 10 lines', 'zero raw code blocks', 'On Windows use built-in file/search tools or Python one-liners', 'verification command or `diff_gate.py` fails twice with the exact same root error', 'STOP immediately', 'Do not spawn more subagents or retry blindly', '`Blocker`, `Error Span`, `Tried`, `Needed Decision`', 'Ask the user in `Needed Decision`', 'Never reset this counter by switching agents']:
                    require(fragment in text, f'missing hardening rule: {fragment}')
            record('adversarial guards, fast path, return caps and 2-strike breaker', policy)
            record('final corrected fixture still passes', lambda: expect(gate(), True, 'PASS'))
    except Exception as exc:
        RESULTS.append(('fixture setup/cleanup', False, str(exc).replace('\n', ' ')[:240]))
    record('temporary sandbox removed', lambda: require(temporary_path is not None and not temporary_path.exists(), 'sandbox retained'))
    for label, passed, detail in RESULTS:
        print(f'{"PASS" if passed else "FAIL"} {label}' + (f': {detail}' if detail else ''))
    passed = sum(item[1] for item in RESULTS)
    text = (SKILL / 'SKILL.md').read_text(encoding='utf-8')
    print(f'SKILL.md: {len(text.splitlines())} lines; {len(text.split())} words; {len(text.encode())} UTF-8 bytes; ~{math.ceil(len(text.encode()) / 4)} tokens (estimate)')
    print(f'RESULT: {passed}/{len(RESULTS)} groups passed ({100 * passed / len(RESULTS):.0f}%). Fixture score only.')
    return 0 if passed == len(RESULTS) else 1


if __name__ == '__main__':
    sys.exit(main())
