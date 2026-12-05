#!/usr/bin/env python3
"""Build a source zip from explicit public paths, never from the working tree wholesale."""
import argparse
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FILES = ('README.md', 'README.zh.md', 'LICENSE', 'CHANGELOG.md', 'CONTRIBUTING.md',
         'CHANGELOG.zh.md', 'SECURITY.md', 'SECURITY.zh.md', 'SUPPORT.md', 'SUPPORT.zh.md', 'HIGH_RISK.md', 'HIGH_RISK.zh.md')
DIRECTORIES = {'.claude-plugin': {'.json'}, '.codex-plugin': {'.json'}, 'hooks': {'.json'}, 'scripts': {'.py', '.sh'},
               'skills': {'.md'}, 'templates': {'.txt', '.md'}, 'docs': {'.md'},
               'tests': {'.py'}, '.github': {'.yml', '.yaml', '.md'}}


def public_files():
    paths = [ROOT / name for name in FILES]
    for name, suffixes in DIRECTORIES.items():
        paths.extend(p for p in (ROOT / name).rglob('*') if p.is_file() and p.suffix in suffixes
                     and '__pycache__' not in p.parts)
    for path in sorted(paths):
        if path.is_symlink() or not path.is_file():
            raise ValueError('missing or symlinked public file: %s' % path)
        yield path


def release_files():
    """Select the installable distribution from the public source tree."""
    top = set(FILES) - {'CONTRIBUTING.md'}
    runtime = {'scripts/launcher.sh', 'scripts/inject.py', 'scripts/manage_rules.py', 'scripts/rulelib.py'}
    guides = {'docs/usage.md', 'docs/usage.zh.md', 'docs/costs.md', 'docs/costs.zh.md'}
    for path in public_files():
        rel = path.relative_to(ROOT)
        if (rel.as_posix() in top | runtime | guides or
                rel.parts[0] in {'.claude-plugin', '.codex-plugin', 'hooks', 'templates', 'skills'}):
            yield path


def build(output):
    version = json.loads((ROOT / '.claude-plugin/plugin.json').read_text(encoding="utf-8"))['version']
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for path in release_files():
            archive.write(path, "rule-anchor-%s/%s" % (version, path.relative_to(ROOT).as_posix()))
    print('BUILT %s (version %s, %d files)' % (output, version, len(list(release_files()))))
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'dist/rule-anchor-0.1.0.zip')
    build(parser.parse_args().output)
