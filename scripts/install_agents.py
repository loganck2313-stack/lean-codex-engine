#!/usr/bin/env python3
"""Offline-only role installation; no network, DNS, downloads, or subprocesses."""
import argparse
import os
from pathlib import Path
import sys
import tempfile
import tomllib

REQUIRED = {'name', 'description', 'developer_instructions', 'sandbox_mode',
            'model_reasoning_effort', 'model_verbosity'}


def install(destination):
    source = Path(__file__).resolve().parents[1] / 'references' / 'subagents'
    profiles = []
    for path in sorted(source.glob('*.toml')):
        text = path.read_text(encoding='utf-8', errors='replace')
        item = tomllib.loads(text)
        if not REQUIRED <= item.keys() or item['name'] != path.stem:
            raise ValueError(f'Invalid role profile: {path.name}')
        profiles.append((path.name, text))
    if {name for name, _ in profiles} != {'explorer.toml', 'worker.toml', 'reviewer.toml'}:
        raise ValueError('Expected exactly three role profiles')
    destination = destination.expanduser().absolute()
    if destination.is_symlink():
        raise ValueError('Refusing a symlink destination')
    destination.mkdir(parents=True, exist_ok=True)
    # Validate all targets before making changes.
    for name, _ in profiles:
        target = destination / name
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise ValueError(f'Refusing non-regular target: {target}')
    for name, text in profiles:
        target = destination / name
        if target.exists():
            if target.read_text(encoding='utf-8', errors='replace') == text:
                print(f'UNCHANGED {target}')
                continue
            backup = target.with_name(target.name + '.bak')
            number = 0
            while backup.exists() or backup.is_symlink():
                number += 1
                backup = target.with_name(target.name + f'.bak.{number}')
            # Preserve original bytes exactly, including non-UTF-8 files.
            with backup.open('xb') as stream:
                stream.write(target.read_bytes())
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', errors='replace',
                                             newline='', dir=destination, delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(text)
            os.replace(temporary, target)
            print(f'INSTALLED {target}')
        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dest', type=Path,
                        default=Path(os.environ.get('CODEX_HOME', Path.home() / '.codex')) / 'agents')
    args = parser.parse_args()
    try:
        install(args.dest)
        return 0
    except PermissionError as exc:
        blocked = exc.filename or args.dest.expanduser().absolute()
        print(f'ERROR: Permission denied: {blocked}; destination: {args.dest.expanduser().absolute()}. '
              'Use --dest with a writable directory. Installation did not complete.', file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    raise SystemExit(main())
