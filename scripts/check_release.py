#!/usr/bin/env python3
"""Offline release checks shared by contributors and CI. No third-party dependencies."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    from build_release import public_files
    files = list(public_files())
    for path in files:
        if path.suffix == '.py':
            compile(path.read_text(encoding='utf-8'), str(path), 'exec')
        elif path.suffix == '.json':
            json.loads(path.read_text(encoding='utf-8'))
    print('PASS Python compile and all public JSON files')
    plugin = json.loads((ROOT / '.claude-plugin/plugin.json').read_text(encoding="utf-8"))
    marketplace = json.loads((ROOT / '.claude-plugin/marketplace.json').read_text(encoding="utf-8"))
    assert plugin['version'] == '0.1.0', 'unexpected release version'
    entry, = marketplace['plugins']
    assert entry['name'] == plugin['name'] == 'rule-anchor'
    assert entry['version'] == plugin['version'] and entry['source'] == './'
    portable = json.loads((ROOT / '.codex-plugin/plugin.json').read_text(encoding='utf-8'))
    assert portable['name'] == plugin['name']
    assert portable['version'] == plugin['version']
    assert portable['hooks'] == './hooks/codex.json'
    assert isinstance(portable['author'], dict)
    assert portable['author'] == plugin['author']
    assert portable['author']['name'] in (ROOT / 'LICENSE').read_text(encoding='utf-8')
    assert portable['skills'] == './skills/' and (ROOT / portable['skills']).is_dir()
    assert {p.parent.name for p in (ROOT / portable['skills']).glob('*/SKILL.md')} == {
        'manage-rules', 'capture-deviation', 'review-rules'}
    assert not (ROOT / 'plugin.json').exists(), 'root manifest hides hooks in tested Codex versions'
    for filename, variable, mode in (('hooks.json', 'CLAUDE_PLUGIN_ROOT', '--hook'),
                                     ('codex.json', 'PLUGIN_ROOT', '--codex-hook')):
        hooks = json.loads((ROOT / 'hooks' / filename).read_text(encoding='utf-8'))
        assert set(hooks['hooks']) == {'UserPromptSubmit'}
        group, = hooks['hooks']['UserPromptSubmit']
        hook, = group['hooks']
        expected = 'bash "${%s}/scripts/launcher.sh" %s "${%s}/scripts/inject.py"' % (variable, mode, variable)
        assert hook['type'] == 'command' and hook['command'] == expected
        assert 'args' not in hook, 'Codex ignores separate hook args'
        if filename == 'codex.json':
            assert hook['additionalContextLimit'] == 0
        else:
            assert 'additionalContextLimit' not in hook
    print('PASS Codex/Claude/marketplace versions and single-hook client adapters')
    bash = shutil.which('bash')
    if not bash:
        raise RuntimeError('Bash unavailable; syntax check cannot be skipped')
    for path in files:
        if path.suffix == '.sh':
            subprocess.run([bash, '-n', str(path)], check=True)
    print('PASS Bash syntax')
    for pack in ('starter', 'coding', 'writing'):
        ids = []
        for lang in ('en', 'zh'):
            path = ROOT / 'templates' / lang / (pack + '.txt')
            current = re.findall(r'^\[(R\d+)\] (.+)$', path.read_text(encoding="utf-8"), re.M)
            assert current, 'empty template'
            ids.append([i for i, _ in current])
            assert len(set(ids[-1])) == len(ids[-1]), 'duplicate canonical IDs'
        assert ids[0] == ids[1], 'bilingual template IDs differ'
    assert len(re.findall(r'^\[R\d+\]', (ROOT / 'templates/en/starter.txt').read_text(encoding="utf-8"), re.M)) == 9
    for name in ('capture-deviation', 'manage-rules', 'review-rules'):
        path = ROOT / 'skills' / name / 'SKILL.md'
        assert path.read_text(encoding="utf-8").startswith('---\nname: ' + name + '\n')
        assert '${CLAUDE_PLUGIN_ROOT}/scripts/launcher.sh' in path.read_text(encoding="utf-8")
    print('PASS bilingual canonical IDs and three shared-launcher skill entrypoints')
    for path in files:
        if path.suffix != '.md':
            continue
        for target in re.findall(r'\]\(([^\s)]+)\)', path.read_text(encoding='utf-8')):
            if '://' in target or target.startswith(('#', 'mailto:')):
                continue
            destination = (path.parent / target.split('#')[0]).resolve()
            assert destination.exists(), 'broken local link in %s: %s' % (path, target)
    print('PASS local Markdown links and explicit package file allowlist (%d files)' % len(files))
    return 0


if __name__ == '__main__':
    sys.exit(main())
