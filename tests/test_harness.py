"""Per-harness paths and management flows use disposable user homes."""
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from tests.support import ROOT, SCRIPTS, MANAGE
import rulelib


class HarnessTestCase(unittest.TestCase):
    def setUp(self):
        self._tempdir = tempfile.mkdtemp(prefix='rule-anchor-harness-')
        self.addCleanup(shutil.rmtree, self._tempdir, True)
        self.base = Path(self._tempdir)
        self.profile = self.base / '用户 home with spaces'
        self.profile.mkdir()
        self.env = dict(os.environ)
        self.env.pop('RULE_ANCHOR_HOME', None)
        self.env.pop('RULE_ANCHOR_CLIENT', None)
        self.env.update({'HOME': self.profile.as_posix(),
                         'USERPROFILE': str(self.profile),
                         'CODEX_HOME': str(self.profile / '.codex'),
                         'CLAUDE_CONFIG_DIR': str(self.profile / '.claude')})
        self.bash = shutil.which('bash')
        self.assertTrue(self.bash, 'Bash is required for launcher tests')

    def rule_home(self, client):
        return self.profile / ('.codex' if client == 'codex' else '.claude') / 'rule-anchor'

    def rules(self, client):
        return self.rule_home(client) / 'rules.txt'

    def tree(self, directory):
        return {p.relative_to(directory).as_posix(): p.read_bytes()
                for p in directory.rglob('*') if p.is_file()}

    def launch(self, arguments, env=None, expect=0):
        selected = dict(self.env)
        if env:
            selected.update(env)
        result = subprocess.run([self.bash, (SCRIPTS / 'launcher.sh').as_posix()] + list(arguments),
                                cwd=self.base, env=selected, input='', capture_output=True,
                                text=True, encoding='utf-8', timeout=20)
        self.assertEqual(result.returncode, expect, result.stderr + '\n' + result.stdout)
        return result

    def manage(self, client, *arguments, env=None, expect=0):
        return self.launch(['--client', client, MANAGE.as_posix()] + list(arguments),
                           env=env, expect=expect)

    def status(self, client, env=None):
        return json.loads(self.manage(client, 'status', '--json', env=env).stdout)

    def initialize(self, client, text=None):
        self.manage(client, 'init', '--empty')
        if text is not None:
            self.manage(client, 'add', text)

    def proposal(self, client, text):
        result = self.manage(client, 'proposal')
        path = Path(result.stdout.strip().splitlines()[-1])
        self.assertEqual(path.parent, self.rule_home(client) / 'proposals')
        path.write_text(text, encoding='utf-8')
        return path

    def hook(self, client, env=None, session='same-session-in-both-clients'):
        selected = dict(self.env, PLUGIN_ROOT=ROOT.as_posix(), CLAUDE_PLUGIN_ROOT=ROOT.as_posix())
        if env:
            selected.update(env)
        filename = 'codex.json' if client == 'codex' else 'hooks.json'
        config = json.loads((ROOT / 'hooks' / filename).read_text(encoding='utf-8'))
        group, = config['hooks']['UserPromptSubmit']
        handler, = group['hooks']
        result = subprocess.run([self.bash, '-c', handler['command']], cwd=self.base, env=selected,
                                input=json.dumps({'session_id': session,
                                                  'hook_event_name': 'UserPromptSubmit',
                                                  'prompt': 'SYNTHETIC_PRIVATE_PROMPT'}),
                                capture_output=True, text=True, encoding='utf-8', timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result


class HarnessHomeTests(HarnessTestCase):
    def resolved_home(self, additions=None):
        selected = dict(self.env)
        if additions:
            selected.update(additions)
        with mock.patch.dict(os.environ, selected, clear=True), \
             mock.patch.object(Path, 'home', return_value=self.profile):
            return rulelib.home()

    def test_unselected_client_preserves_claude_default(self):
        self.assertEqual(self.resolved_home(), self.rule_home('claude'))

    def test_explicit_claude_default(self):
        self.assertEqual(self.resolved_home({'RULE_ANCHOR_CLIENT': 'claude'}), self.rule_home('claude'))

    def test_explicit_codex_default(self):
        self.assertEqual(self.resolved_home({'RULE_ANCHOR_CLIENT': 'codex'}), self.rule_home('codex'))

    def test_explicit_home_overrides_both_clients(self):
        shared = self.base / '共同 rules with spaces'
        for client in ('claude', 'codex'):
            with self.subTest(client=client):
                self.assertEqual(self.resolved_home({'RULE_ANCHOR_CLIENT': client,
                                                     'RULE_ANCHOR_HOME': str(shared)}), shared)
        self.assertFalse(shared.exists())
        self.assertFalse(self.rule_home('claude').exists())
        self.assertFalse(self.rule_home('codex').exists())

    def test_path_lookup_does_not_create_or_copy_files(self):
        claude = self.rule_home('claude')
        claude.mkdir(parents=True)
        (claude / 'rules.txt').write_text('[R017] CLAUDE_EXISTING\n', encoding='utf-8')
        before = self.tree(claude)
        self.assertEqual(self.resolved_home({'RULE_ANCHOR_CLIENT': 'codex'}), self.rule_home('codex'))
        self.assertFalse(self.rule_home('codex').exists())
        self.assertEqual(self.tree(claude), before)


class HarnessFlowTests(HarnessTestCase):
    def test_legacy_launcher_without_client_keeps_claude_home(self):
        self.launch([MANAGE.as_posix(), 'init', '--empty'])
        self.assertTrue(self.rules('claude').is_file())
        self.assertFalse(self.rule_home('codex').exists())

    def test_codex_initialization_keeps_existing_claude_files_without_copying(self):
        self.initialize('claude', 'CLAUDE_EXISTING')
        before = self.tree(self.rule_home('claude'))
        missing = self.status('codex')
        self.assertFalse(missing['rules_file_exists'])
        self.assertEqual(missing['rule_count'], 0)
        self.assertFalse(self.rule_home('codex').exists())
        self.manage('codex', 'init', '--empty')
        self.assertEqual(self.status('codex')['rule_count'], 0)
        self.assertNotIn('CLAUDE_EXISTING', self.rules('codex').read_text(encoding='utf-8'))
        self.assertEqual(self.tree(self.rule_home('claude')), before)

    def test_add_and_edit_leave_the_other_clients_files_unchanged(self):
        self.initialize('claude', 'CLAUDE_FIRST')
        self.initialize('codex', 'CODEX_FIRST')
        for client, other in (('claude', 'codex'), ('codex', 'claude')):
            with self.subTest(client=client):
                before = self.tree(self.rule_home(other))
                self.manage(client, 'add', client.upper() + '_SECOND')
                self.manage(client, 'edit', 'R001', client.upper() + '_EDITED')
                self.assertIn(client.upper() + '_SECOND', self.rules(client).read_text(encoding='utf-8'))
                self.assertIn(client.upper() + '_EDITED', self.rules(client).read_text(encoding='utf-8'))
                self.assertEqual(self.tree(self.rule_home(other)), before)

    def test_off_on_and_budgets_are_independent(self):
        self.initialize('claude', 'CLAUDE_VISIBLE')
        self.initialize('codex', 'CODEX_VISIBLE')
        self.manage('codex', 'off')
        self.assertFalse(self.status('codex')['enabled'])
        self.assertTrue(self.status('claude')['enabled'])
        self.assertEqual(self.hook('codex').stdout, '')
        self.assertIn('CLAUDE_VISIBLE', self.hook('claude').stdout)
        self.manage('codex', 'on')
        self.assertIn('CODEX_VISIBLE', self.hook('codex').stdout)
        claude_before = self.tree(self.rule_home('claude'))
        path = self.rule_home('codex') / 'config.json'
        config = json.loads(path.read_text(encoding='utf-8'))
        config.update(max_chars=1, max_tokens=1)
        path.write_text(json.dumps(config), encoding='utf-8')
        self.assertEqual(self.hook('codex').stdout, '')
        self.assertEqual(self.status('codex')['injected_tokens'], 0)
        self.assertGreater(self.status('claude')['injected_tokens'], 0)
        self.assertEqual(self.tree(self.rule_home('claude')), claude_before)
        self.manage('claude', 'off')
        self.assertTrue(self.status('codex')['enabled'])
        self.manage('claude', 'on')
        self.assertTrue(self.status('claude')['enabled'])

    def test_other_clients_edit_does_not_expire_a_proposal(self):
        self.initialize('claude', 'CLAUDE_FIRST')
        self.initialize('codex', 'CODEX_FIRST')
        proposal = self.proposal('codex', 'CODEX_PROPOSED')
        revision = proposal.with_suffix('.rev').read_bytes()
        self.manage('claude', 'edit', 'R001', 'CLAUDE_EDITED')
        self.assertEqual(proposal.with_suffix('.rev').read_bytes(), revision)
        claude_before = self.tree(self.rule_home('claude'))
        self.manage('codex', 'add', '--proposal', str(proposal))
        self.assertIn('CODEX_PROPOSED', self.rules('codex').read_text(encoding='utf-8'))
        self.assertFalse(proposal.exists())
        self.assertFalse(proposal.with_suffix('.rev').exists())
        self.assertEqual(self.tree(self.rule_home('claude')), claude_before)

    def test_same_clients_edit_still_expires_its_proposal(self):
        self.initialize('claude', 'CLAUDE_FIRST')
        self.initialize('codex', 'CODEX_FIRST')
        proposal = self.proposal('codex', 'CODEX_PROPOSED')
        self.manage('codex', 'edit', 'R001', 'CODEX_EDITED')
        before = self.rules('codex').read_bytes()
        claude_before = self.tree(self.rule_home('claude'))
        result = self.manage('codex', 'add', '--proposal', str(proposal), expect=1)
        self.assertIn('changed after this proposal', result.stderr)
        self.assertEqual(self.rules('codex').read_bytes(), before)
        self.assertTrue(proposal.exists())
        self.assertTrue(proposal.with_suffix('.rev').exists())
        self.assertEqual(self.tree(self.rule_home('claude')), claude_before)

    def test_other_clients_proposal_cannot_be_applied_or_consumed(self):
        self.initialize('claude', 'CLAUDE_FIRST')
        self.initialize('codex', 'CODEX_FIRST')
        proposal = self.proposal('claude', 'CLAUDE_PROPOSED')
        before = {client: self.tree(self.rule_home(client)) for client in ('claude', 'codex')}
        result = self.manage('codex', 'add', '--proposal', str(proposal), expect=1)
        self.assertIn('proposal must live inside', result.stderr)
        for client in ('claude', 'codex'):
            self.assertEqual(self.tree(self.rule_home(client)), before[client])

    def test_snapshot_rollback_and_id_allocation_are_independent(self):
        self.initialize('claude', 'CLAUDE_FIRST')
        self.initialize('codex', 'CODEX_FIRST')
        self.manage('claude', 'add', 'CLAUDE_SECOND')
        self.manage('claude', 'remove', 'R002')
        self.manage('claude', 'add', 'CLAUDE_THIRD')
        self.assertIn('[R003] CLAUDE_THIRD', self.rules('claude').read_text(encoding='utf-8'))
        codex_before_edit = self.rules('codex').read_bytes()
        self.manage('codex', 'edit', 'R001', 'CODEX_EDITED')
        snapshots = [p for p in (self.rule_home('codex') / 'history').glob('*.txt')
                     if p.read_bytes() == codex_before_edit]
        self.assertTrue(snapshots, 'edit must snapshot this clients original rules')
        claude_before = self.tree(self.rule_home('claude'))
        self.manage('codex', 'rollback', '--to', snapshots[0].name)
        self.assertEqual(self.rules('codex').read_bytes(), codex_before_edit)
        self.manage('codex', 'add', 'CODEX_SECOND')
        self.assertIn('[R002] CODEX_SECOND', self.rules('codex').read_text(encoding='utf-8'))
        self.assertEqual(self.tree(self.rule_home('claude')), claude_before)
        for client, forbidden in (('claude', 'CODEX_'), ('codex', 'CLAUDE_')):
            history = list((self.rule_home(client) / 'history').glob('*.txt'))
            self.assertTrue(history)
            for path in history:
                self.assertNotIn(forbidden, path.read_text(encoding='utf-8'))

    def test_configured_hooks_and_manager_use_each_clients_directory(self):
        self.initialize('claude', 'CLAUDE_ONLY')
        self.initialize('codex', 'CODEX_ONLY')
        for client, other in (('claude', 'codex'), ('codex', 'claude')):
            with self.subTest(client=client):
                before = self.tree(self.rule_home(other))
                result = self.hook(client, env={'RULE_ANCHOR_CLIENT': other})
                self.assertIn(client.upper() + '_ONLY', result.stdout)
                self.assertNotIn(other.upper() + '_ONLY', result.stdout)
                state = self.status(client)['last_inject']
                self.assertEqual(state['client'], client)
                self.assertEqual(state['session_id'], 'same-session-in-both-clients')
                self.assertEqual(self.tree(self.rule_home(other)), before)
        self.assertTrue((self.rule_home('claude') / 'sessions').is_dir())
        self.assertTrue((self.rule_home('codex') / 'sessions').is_dir())

    def test_explicit_client_overrides_inherited_wrong_client(self):
        self.manage('codex', 'init', '--empty', env={'RULE_ANCHOR_CLIENT': 'claude'})
        self.manage('codex', 'add', 'CODEX_ONLY', env={'RULE_ANCHOR_CLIENT': 'claude'})
        self.assertTrue(self.rules('codex').is_file())
        self.assertFalse(self.rule_home('claude').exists())
        self.manage('claude', 'init', '--empty', env={'RULE_ANCHOR_CLIENT': 'codex'})
        self.manage('claude', 'add', 'CLAUDE_ONLY', env={'RULE_ANCHOR_CLIENT': 'codex'})
        self.assertEqual(self.status('codex')['rule_count'], 1)
        self.assertEqual(self.status('claude')['rule_count'], 1)
        self.assertNotEqual(self.rules('codex').read_bytes(), self.rules('claude').read_bytes())

    def test_explicit_home_can_still_share_rules_between_clients(self):
        shared = self.base / 'shared rules 规则'
        override = {'RULE_ANCHOR_HOME': str(shared)}
        self.manage('claude', 'init', '--empty', env=override)
        self.manage('claude', 'add', 'EXPLICITLY_SHARED', env=override)
        self.assertEqual(self.status('codex', env=override)['rule_count'], 1)
        self.manage('codex', 'edit', 'R001', 'SHARED_EDIT', env=override)
        self.assertIn('SHARED_EDIT', self.hook('claude', env=override).stdout)
        self.assertIn('SHARED_EDIT', self.hook('codex', env=override).stdout)
        self.assertFalse(self.rule_home('claude').exists())
        self.assertFalse(self.rule_home('codex').exists())

    def test_skill_management_examples_route_to_the_selected_client(self):
        for name in ('manage-rules', 'capture-deviation', 'review-rules'):
            text = (ROOT / 'skills' / name / 'SKILL.md').read_text(encoding='utf-8')
            blocks = re.findall(r'^```bash\s*\n(.*?)^```', text, re.M | re.S)
            prefixes = []
            marker = '"${CLAUDE_PLUGIN_ROOT}/scripts/manage_rules.py"'
            for block in blocks:
                for line in block.replace('\\\n', ' ').splitlines():
                    if 'launcher.sh' not in line:
                        continue
                    self.assertIn(marker, line, name + ': management path must remain quoted')
                    prefix = line.split(marker, 1)[0] + marker
                    self.assertIn('"${CLAUDE_PLUGIN_ROOT}/scripts/launcher.sh"', prefix)
                    self.assertIn('--client CLIENT', prefix, name + ': client selection is required')
                    prefixes.append(prefix)
            self.assertTrue(prefixes, name + ': expected a management command example')
            for index, prefix in enumerate(prefixes):
                for client, other in (('claude', 'codex'), ('codex', 'claude')):
                    with self.subTest(skill=name, example=index, client=client):
                        # Bash expands the quoted root variable as one argument,
                        # including when the checkout path contains spaces.
                        env = dict(self.env, CLAUDE_PLUGIN_ROOT=ROOT.as_posix(),
                                   RULE_ANCHOR_CLIENT=other)
                        command = prefix.replace('--client CLIENT', '--client ' + client)
                        result = subprocess.run([self.bash, '-c', command + ' status --json'],
                                  cwd=self.base, env=env, input='', capture_output=True,
                                  text=True, encoding='utf-8', timeout=20)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(Path(json.loads(result.stdout)['home']),
                                         self.rule_home(client))
        self.assertFalse(self.rule_home('claude').exists())
        self.assertFalse(self.rule_home('codex').exists())

    def test_invalid_client_or_missing_arguments_never_write(self):
        cases = [(['--client'], None),
                 (['--client', ''], None),
                 (['--client', 'invalid', MANAGE.as_posix(), 'init', '--empty'], None),
                 (['--client', 'Codex', MANAGE.as_posix(), 'add', 'WRONG'], None),
                 (['--client', 'codex'], None),
                 (['--client', 'invalid', MANAGE.as_posix(), 'init', '--empty'],
                  {'RULE_ANCHOR_HOME': str(self.base / 'override must not exist')})]
        before = self.tree(self.profile)
        for args, env in cases:
            with self.subTest(arguments=args):
                result = self.launch(args, env=env, expect=2)
                self.assertEqual(result.stdout, '')
                self.assertTrue(result.stderr)
                self.assertEqual(self.tree(self.profile), before)
                self.assertFalse((self.base / 'override must not exist').exists())
