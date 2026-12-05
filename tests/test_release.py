"""Release regressions: data protection, stale approvals and concurrent writers."""
import json
import io
from contextlib import redirect_stderr
import subprocess
import sys
from pathlib import Path
from unittest import mock

from tests.support import HomeTestCase, MANAGE
import manage_rules
import rulelib


class ReleaseRegressions(HomeTestCase):
    def proposal(self, text='new rule'):
        path = Path(self.manage('proposal').stdout.strip())
        path.write_text(text, encoding='utf-8')
        return path

    def test_missing_revision_refuses_write(self):
        self.write_rules('[R001] original\n')
        path = self.proposal()
        path.with_suffix('.rev').unlink()
        self.assertIn('revision', self.manage('add', '--proposal', str(path), expect=1).stderr)
        self.assertEqual(self.rules_text(), '[R001] original\n')
        self.assertTrue(path.exists())

    def test_preview_refuses_stale_proposal(self):
        self.write_rules('[R001] original\n')
        path = self.proposal()
        self.write_rules('[R001] changed\n')
        self.assertIn('changed after', self.manage('preview', 'add', '--proposal', str(path), expect=1).stderr)

    def test_rule_shaped_literal_round_trips_as_one_rule(self):
        for text in ('; do not run', '## use headings', '[R099] preserve this literal'):
            self.manage('add', text)
        parsed = rulelib.rule_entries(rulelib.parse_rules(self.rules_text()))
        self.assertEqual([e.text for e in parsed], ['; do not run', '## use headings', '[R099] preserve this literal'])
        self.manage('edit', 'R001', '; changed')
        self.assertEqual(rulelib.rule_entries(rulelib.parse_rules(self.rules_text()))[0].text, '; changed')

    def test_corrupt_config_is_not_overwritten_by_writes(self):
        self.write_rules('[R001] original\n')
        self.write_json('config.json', '{broken')
        for command in [('init',), ('off',), ('add', 'new')]:
            self.manage(*command, expect=1)
            self.assertEqual(self.config_file.read_text(encoding="utf-8"), '{broken')
            self.assertEqual(self.rules_text(), '[R001] original\n')

    def test_status_disabled_reports_zero_actual_injection(self):
        self.write_rules('[R001] original\n')
        self.write_json('config.json', {'enabled': False, 'input_price': 3})
        status = json.loads(self.manage('status', '--json').stdout)
        self.assertEqual(status['injected_tokens'], 0)
        self.assertEqual(status['injected_chars'], 0)
        self.assertGreater(status['full_tokens'], 0)
        self.assertEqual(status['cost']['per_turn'], 0)

    def test_state_json_array_does_not_crash_status(self):
        self.write_json('last_inject.json', [1, 2])
        self.manage('status')

    def test_snapshot_failure_keeps_original_and_proposal(self):
        self.write_rules('[R001] original\n')
        path = self.proposal()
        args = manage_rules.build_parser().parse_args(['add', '--proposal', str(path)])
        with mock.patch.object(rulelib, 'snapshot', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                args.func(args)
        self.assertEqual(self.rules_text(), '[R001] original\n')
        self.assertTrue(path.exists())

    def test_failed_atomic_replace_keeps_original_and_cleans_temp(self):
        self.write_rules('[R001] original\n')
        with mock.patch.object(rulelib.os, 'replace', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                rulelib.write_text_atomic(self.rules_file, 'changed')
        self.assertEqual(self.rules_text(), '[R001] original\n')
        self.assertEqual(list(self.home.glob('*.tmp')), [])

    def test_rollback_does_not_reuse_manually_added_high_id(self):
        self.write_rules('[R001] original\n')
        self.manage('add', 'second')
        self.write_rules('[R001] original\n[R900] manual\n')
        self.manage('rollback')
        self.manage('add', 'after rollback')
        self.assertIn('[R901] after rollback', self.rules_text())

    def test_concurrent_additions_preserve_all_rules_and_unique_ids(self):
        self.manage('init')
        workers = [subprocess.Popen([sys.executable, str(MANAGE), 'add', 'worker-%s' % i],
                   env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for i in range(12)]
        results = [(worker, worker.communicate(timeout=30)) for worker in workers]
        for worker, (out, err) in results:
            self.assertEqual(worker.returncode, 0, out + err)
        entries = rulelib.rule_entries(rulelib.parse_rules(self.rules_text()))
        self.assertEqual(len(entries), 12)
        self.assertEqual(len({e.rule_id for e in entries}), 12)
        self.assertEqual({e.text for e in entries}, {'worker-%s' % i for i in range(12)})


class BatchAndBudgetTests(HomeTestCase):
    def test_invalid_batch_leaves_all_rules_unchanged(self):
        self.write_rules('[R001] original\n')
        self.write_json('batch.json', {'operations': [{'action': 'edit', 'id': 'R001', 'text': 'changed'},
                                                     {'action': 'remove', 'ids': ['R999']}]})
        self.manage('batch', '--file', 'batch.json', expect=1)
        self.assertEqual(self.rules_text(), '[R001] original\n')
        self.assertFalse(self.history_dir.exists())

    def test_batch_one_snapshot_and_preview_exact_delta(self):
        self.write_rules('[R001] original\n[R002] delete me\n')
        before = json.loads(self.manage('status', '--json').stdout)
        self.write_json('batch.json', {'operations': [{'action': 'edit', 'id': 'R001', 'text': 'changed'},
                   {'action': 'remove', 'ids': ['R002']}, {'action': 'add', 'text': 'third'}]})
        preview = self.manage('preview', 'batch', '--file', 'batch.json').stdout
        self.assertEqual(self.rules_text(), '[R001] original\n[R002] delete me\n')
        self.manage('batch', '--file', 'batch.json')
        self.assertEqual(self.rules_text(), '[R001] changed\n[R003] third\n')
        after = json.loads(self.manage('status', '--json').stdout)
        self.assertIn('%+d tokens per turn' % (after['injected_tokens'] - before['injected_tokens']), preview)
        self.assertEqual(len(list(self.history_dir.glob('*.txt'))), 1)
        self.assertTrue((self.home / 'batch.json').exists())

    def test_batch_proposal_revision_and_deleted_intermediate_id(self):
        path = Path(self.manage('proposal').stdout.strip())
        path.write_text(json.dumps([{'action': 'add', 'text': 'temporary'}, {'action': 'remove', 'ids': ['R001']}]))
        self.manage('batch', '--proposal', str(path))
        self.manage('add', 'permanent')
        self.assertIn('[R002] permanent', self.rules_text())
        self.assertFalse(path.exists())

    def test_import_remaps_ids_and_preserves_source(self):
        self.write_rules('[R001] original\n')
        source = self.home / 'input.txt'
        source.write_text('; note\n## Heading\n[R001] imported\nplain rule\n')
        self.manage('import', '--file', str(source))
        self.assertEqual(self.rules_text(), '[R001] original\n[R002] imported\n[R003] plain rule\n')
        self.assertTrue(source.exists())

    def test_session_records_are_independent(self):
        self.write_rules('[R001] original\n')
        self.inject(payload=json.dumps({'session_id': 'one'}))
        self.manage('off')
        self.inject(payload=json.dumps({'session_id': 'two'}))
        one = json.loads(self.manage('status', '--json', '--session', 'one').stdout)
        two = json.loads(self.manage('status', '--json', '--session', 'two').stdout)
        self.assertEqual(one['last_inject']['rules'], 1)
        self.assertEqual(two['last_inject']['skipped'], 'disabled')
        self.assertEqual(one['state_scope'], 'session')

    def test_tiny_budget_never_emits_over_limit_notice(self):
        self.write_rules('[R001] original\n')
        self.write_json('config.json', {'max_chars': 1, 'max_tokens': 1})
        self.assertEqual(self.inject().stdout, '')
        self.assertEqual(self.last_state()['skipped'], 'budget')
        self.assertEqual(self.last_state()['rules_omitted'], 1)

    def test_raised_max_chars_is_honored(self):
        self.write_rules('[R001] ' + 'a' * 12000 + '\n')
        self.write_json('config.json', {'max_chars': 20000, 'max_tokens': 20000})
        self.assertGreater(len(self.injected_context()), 10000)
        status = json.loads(self.manage('status', '--json').stdout)
        self.assertEqual(status['max_chars'], 20000)
        self.assertEqual(status['rules_omitted'], 0)

    def test_unreadable_and_invalid_utf8_inputs_report_without_traceback(self):
        bad = self.home / 'bad.txt'
        bad.write_bytes(b'\xff')
        result = self.manage('add', '--file', str(bad), expect=1)
        self.assertNotIn('Traceback', result.stderr)
        self.write_rules('[R001] original\n')
        with mock.patch.object(rulelib.Path, 'read_text', side_effect=PermissionError('permission denied')):
            text, error = rulelib.read_rules_text()
        self.assertEqual(text, '')
        self.assertIn('permission denied', error)

    def test_replace_failure_keeps_proposal_for_retry(self):
        self.write_rules('[R001] original\n')
        path = Path(self.manage('proposal').stdout.strip())
        path.write_text('new rule')
        original = rulelib.write_text_atomic
        def write(target, text):
            if Path(target) == self.rules_file:
                raise OSError('disk full')
            return original(target, text)
        errors = io.StringIO()
        with mock.patch.object(rulelib, 'write_text_atomic', side_effect=write), redirect_stderr(errors):
            self.assertEqual(manage_rules.main(['add', '--proposal', str(path)]), 1)
        self.assertIn('disk full', errors.getvalue())
        self.assertEqual(self.rules_text(), '[R001] original\n')
        self.assertTrue(path.exists())


class RuntimeAndSafetyTests(HomeTestCase):
    def test_all_line_separators_are_folded_into_one_rule(self):
        self.manage('add', '-', input='first\rsecond\u2028third\u0085fourth')
        self.assertEqual(self.rules_text(), '[R001] first second third fourth\n')

    def test_multiple_text_sources_are_refused(self):
        self.write_json('note.txt', 'file text')
        result = self.manage('add', 'literal', '--file', 'note.txt', expect=1)
        self.assertIn('one text source', result.stderr)
        self.assertFalse(self.rules_file.exists())

    def test_proposal_cannot_consume_another_file_inside_directory(self):
        directory = self.home / 'proposals'
        directory.mkdir()
        ordinary = directory / 'user-notes.txt'
        ordinary.write_text('keep this')
        self.manage('add', '--proposal', str(ordinary), expect=1)
        self.assertTrue(ordinary.exists())

    def test_two_sessions_confirming_same_revision_only_one_can_apply(self):
        paths = []
        for i in range(2):
            path = Path(self.manage('proposal').stdout.strip())
            path.write_text('session-%d' % i)
            paths.append(path)
        workers = [subprocess.Popen([sys.executable, str(MANAGE), 'add', '--proposal', str(p)],
                   env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for p in paths]
        results = [(p, p.communicate(timeout=30)) for p in workers]
        self.assertEqual(sorted(p.returncode for p, _ in results), [0, 1])
        self.assertEqual(len(rulelib.rule_entries(rulelib.parse_rules(self.rules_text()))), 1)
        self.assertEqual(sum(p.exists() for p in paths), 1)
        self.assertTrue(any('changed after' in err for _, (_, err) in results))

    def test_snapshots_and_rules_survive_permission_failure(self):
        import os
        if os.name == 'nt' or (hasattr(os, 'geteuid') and os.geteuid() == 0):
            self.skipTest('POSIX permission semantics require non-root')
        self.write_rules('[R001] original\n')
        self.history_dir.mkdir()
        self.history_dir.chmod(0o500)
        self.addCleanup(self.history_dir.chmod, 0o700)
        result = self.manage('add', 'changed', expect=1)
        self.assertIn('Permission denied', result.stderr)
        self.assertEqual(self.rules_text(), '[R001] original\n')
        self.assertEqual(list(self.history_dir.glob('*.txt')), [])

    def test_missing_and_old_python_launcher_branches(self):
        import os
        import shutil
        if os.name == 'nt':
            self.skipTest('POSIX fake executable fixture')
        bash = shutil.which('bash')
        from tests.support import SCRIPTS
        bins = self.home / 'bin'
        bins.mkdir()
        old = bins / 'python3'
        old.write_text('#!/bin/sh\nexit 1\n')
        old.chmod(0o755)
        env = dict(self.env, PATH=str(bins))
        launcher = str(SCRIPTS / 'launcher.sh')
        result = subprocess.run([bash, launcher, '--hook', 'unused.py'], input='', env=env,
                                 capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertIn('No working Python', json.loads(result.stdout)['hookSpecificOutput']['additionalContext'])
        result = subprocess.run([bash, launcher, 'unused.py'], input='', env=env,
                                 capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn('no working Python', result.stderr)
        # Probe must explicitly reject a working but pre-3.8 interpreter.
        source = (SCRIPTS / 'launcher.sh').read_text(encoding="utf-8")
        self.assertIn('sys.version_info >= (3, 8)', source)
        # A working second candidate must be tried after the failed first one.
        (bins / 'python').symlink_to(sys.executable)
        result = subprocess.run([bash, launcher, str(MANAGE), 'status', '--json'], input='', env=env,
                                 capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('injected_tokens', json.loads(result.stdout))

    def test_optional_tiktoken_cannot_download_missing_vocabulary(self):
        import types
        fake = types.ModuleType('tiktoken')
        fake.get_encoding = mock.Mock(side_effect=AssertionError('unexpected vocabulary access'))
        with mock.patch.dict(sys.modules, {'tiktoken': fake}), \
             mock.patch.dict(rulelib.os.environ, {'TIKTOKEN_CACHE_DIR': str(self.home / 'no-cache')}), \
             mock.patch.object(rulelib, '_TIKTOKEN_LOADED', False), \
             mock.patch.object(rulelib, '_TIKTOKEN_ENCODER', None):
            self.assertEqual(rulelib.measure_tokens('sample')[1], 'estimate')
            fake.get_encoding.assert_not_called()

    def test_explicit_template_initialization_and_empty_default(self):
        self.manage('init', '--template', 'starter', '--lang', 'zh')
        entries = rulelib.rule_entries(rulelib.parse_rules(self.rules_text()))
        self.assertEqual(len(entries), 9)
        self.assertEqual([e.rule_id for e in entries], ['R%03d' % i for i in range(1, 10)])
        before = self.rules_text()
        self.manage('init', '--template', 'writing', expect=1)
        self.assertEqual(self.rules_text(), before)

    def test_lock_exclusion_is_measured_across_processes(self):
        from tests.support import SCRIPTS
        code = ('import sys; sys.path.insert(0, sys.argv[1]); import rulelib; '
                '\nwith rulelib.write_lock(timeout=0.15): print("unexpected acquired")')
        with rulelib.write_lock():
            result = subprocess.run([sys.executable, '-c', code, str(SCRIPTS)], env=self.env,
                                    capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('another RuleAnchor writer holds the lock', result.stderr)
        self.assertNotIn('unexpected acquired', result.stdout)

    def test_corrupt_rules_utf8_is_reported_without_rewriting_file(self):
        self.rules_file.write_bytes(b'[R001] bad \xff\n')
        context = self.injected_context()
        self.assertIn('not valid UTF-8', context)
        self.assertFalse(self.last_state()['ok'])
        self.manage('add', 'new', expect=1)
        self.assertEqual(self.rules_file.read_bytes(), b'[R001] bad \xff\n')

    def test_status_matches_the_actual_budget_selected_hook_block(self):
        self.write_rules(''.join('[R%03d] unique-body-%03d %s\n' % (i, i, 'x' * 30) for i in range(1, 21)))
        self.write_json('config.json', {'max_chars': 800, 'max_tokens': 500})
        status = json.loads(self.manage('status', '--json').stdout)
        context = self.injected_context()
        self.assertGreater(status['rules_omitted'], 0)
        self.assertEqual(status['injected_chars'], len(context))
        self.assertEqual(status['injected_tokens'], rulelib.measure_tokens(context)[0])
        actual = [line for line in context.splitlines() if line.startswith('unique-body-')]
        self.assertEqual(len(actual), status['injected_rule_count'])
        self.assertEqual(status['rule_count'], status['injected_rule_count'] + status['rules_omitted'])
