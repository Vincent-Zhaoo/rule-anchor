"""Codex adapter contracts and shared-core regressions; no model requests."""
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from contextlib import redirect_stdout, redirect_stderr
from unittest import mock

from tests.support import HomeTestCase, ROOT, SCRIPTS
import inject
import rulelib


def handler(client):
    filename = 'codex.json' if client == 'codex' else 'hooks.json'
    config = json.loads((ROOT / 'hooks' / filename).read_text(encoding='utf-8'))
    group, = config['hooks']['UserPromptSubmit']
    hook, = group['hooks']
    return hook


class CodexManifestTests(unittest.TestCase):
    def test_native_manifests_and_single_version(self):
        portable = json.loads((ROOT / '.codex-plugin/plugin.json').read_text())
        claude = json.loads((ROOT / '.claude-plugin/plugin.json').read_text())
        market = json.loads((ROOT / '.claude-plugin/marketplace.json').read_text())
        self.assertEqual(portable['name'], claude['name'])
        self.assertEqual(portable['version'], claude['version'])
        self.assertEqual(portable['version'], market['plugins'][0]['version'])
        self.assertEqual(portable['version'], '0.1.0')
        self.assertEqual(portable['hooks'], './hooks/codex.json')
        self.assertFalse((ROOT / 'plugin.json').exists())

    def test_declared_author_and_skill_directory_match_existing_project(self):
        codex = json.loads((ROOT / '.codex-plugin/plugin.json').read_text(encoding='utf-8'))
        claude = json.loads((ROOT / '.claude-plugin/plugin.json').read_text(encoding='utf-8'))
        self.assertIsInstance(codex['author'], dict)
        self.assertEqual(codex['author'], claude['author'])
        self.assertIn(codex['author']['name'], (ROOT / 'LICENSE').read_text(encoding='utf-8'))
        self.assertEqual(codex['skills'], './skills/')
        directory = ROOT / codex['skills']
        self.assertTrue(directory.is_dir())
        self.assertEqual({p.parent.name for p in directory.glob('*/SKILL.md')},
                         {'manage-rules', 'capture-deviation', 'review-rules'})

    def test_codex_hook_uses_native_root_and_own_budget(self):
        h = handler('codex')
        self.assertIn('${PLUGIN_ROOT}', h['command'])
        self.assertNotIn('${CLAUDE_PLUGIN_ROOT}', h['command'])
        self.assertNotIn('args', h)
        self.assertIn('--codex-hook', h['command'])
        self.assertEqual(h['additionalContextLimit'], 0)
        self.assertEqual(h['type'], 'command')

    def test_claude_hook_uses_compatible_complete_command(self):
        h = handler('claude')
        self.assertIn('${CLAUDE_PLUGIN_ROOT}', h['command'])
        self.assertIn('launcher.sh', h['command'])
        self.assertIn('--hook', h['command'])
        self.assertNotIn('args', h)
        self.assertNotIn('additionalContextLimit', h)


class CodexCoreTests(HomeTestCase):
    def hook(self, client='codex', payload=None, root=None, env=None):
        selected = dict(self.env if env is None else env)
        selected['PLUGIN_ROOT'] = Path(root or ROOT).as_posix()
        selected['CLAUDE_PLUGIN_ROOT'] = Path(root or ROOT).as_posix()
        body = payload or {'hook_event_name': 'UserPromptSubmit', 'session_id': 'codex-thread-one',
                           'turn_id': 'turn-one', 'prompt': 'PRIVATE_PROMPT_NOT_TO_BE_RECORDED'}
        result = subprocess.run([shutil.which('bash'), '-c', handler(client)['command']], cwd=self._tempdir,
                 env=selected, input=json.dumps(body), text=True, encoding='utf-8',
                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def test_codex_input_and_hook_output_format(self):
        self.write_rules('[R001] shared rule\n')
        result = self.hook()
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), 1)
        output = json.loads(lines[0])['hookSpecificOutput']
        self.assertEqual(output['hookEventName'], 'UserPromptSubmit')
        self.assertIn('shared rule', output['additionalContext'])

    def test_clients_emit_identical_rule_content(self):
        self.write_rules('; private comment\n## Rules\n[R001] shared rule\n')
        self.assertEqual(self.hook().stdout, self.hook('claude').stdout)

    def test_codex_session_id_and_client_record(self):
        self.write_rules('[R001] shared rule\n')
        self.hook()
        state = self.last_state()
        self.assertEqual(state['session_id'], 'codex-thread-one')
        self.assertEqual(state['client'], 'codex')
        self.assertEqual(rulelib.read_state('codex-thread-one')['client'], 'codex')
        self.assertIn('record client:    codex', self.manage('status').stdout)

    def test_client_records_do_not_replace_each_other(self):
        self.write_rules('[R001] shared rule\n')
        self.hook(payload={'session_id':'codex-one'})
        self.hook('claude', payload={'session_id':'claude-two'})
        self.assertEqual(rulelib.read_state('codex-one')['client'], 'codex')
        self.assertEqual(rulelib.read_state('claude-two')['client'], 'claude')

    def test_prompt_and_rule_body_are_not_persisted_in_state(self):
        self.write_rules('[R001] PRIVATE_RULE_TEXT\n')
        self.hook()
        states = [self.home/'last_inject.json'] + list((self.home/'sessions').glob('*.json'))
        for p in states:
            text = p.read_text()
            self.assertNotIn('PRIVATE_PROMPT_NOT_TO_BE_RECORDED', text)
            self.assertNotIn('PRIVATE_RULE_TEXT', text)

    def test_empty_rules_and_disabled_hook_emit_nothing(self):
        self.write_rules('; empty\n')
        self.assertEqual(self.hook().stdout, '')
        self.write_rules('[R001] shared rule\n')
        self.manage('off')
        self.assertEqual(self.hook().stdout, '')
        self.manage('on')
        self.assertIn('shared rule', self.hook().stdout)

    def test_bad_json_input_does_not_block_or_leak(self):
        self.write_rules('[R001] shared rule\n')
        result = self.inject(payload='{PRIVATE_PROMPT_NOT_TO_BE_RECORDED')
        self.assertIn('shared rule', result.stdout)
        self.assertNotIn('PRIVATE_PROMPT_NOT_TO_BE_RECORDED', result.stdout)
        self.assertNotIn('PRIVATE_PROMPT_NOT_TO_BE_RECORDED', json.dumps(self.last_state()))

    def test_native_root_used_when_compatibility_root_is_wrong(self):
        self.write_rules('[R001] shared rule\n')
        selected=dict(self.env, PLUGIN_ROOT=ROOT.as_posix(), CLAUDE_PLUGIN_ROOT='/missing/compat-root')
        result=subprocess.run([shutil.which('bash'), '-c', handler('codex')['command']],cwd=self._tempdir,env=selected,
                  input='{"session_id":"native-root"}',capture_output=True,text=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('shared rule',result.stdout)

    def test_plugin_path_with_spaces_and_non_ascii(self):
        copied=Path(self._tempdir)/'插件 source with spaces'
        shutil.copytree(SCRIPTS,copied/'scripts',ignore=shutil.ignore_patterns('__pycache__'))
        self.write_rules('[R001] shared rule\n')
        self.assertIn('shared rule',self.hook(root=copied).stdout)

    def test_rules_not_written_under_plugin_root_or_plugin_data(self):
        copied=Path(self._tempdir)/'plugin'
        shutil.copytree(SCRIPTS,copied/'scripts',ignore=shutil.ignore_patterns('__pycache__'))
        data=Path(self._tempdir)/'plugin-data'; data.mkdir()
        self.write_rules('[R001] shared rule\n')
        self.hook(root=copied,env=dict(self.env,PLUGIN_DATA=str(data)))
        self.assertEqual(list(data.iterdir()),[])
        for filename in ('rules.txt','config.json','last_inject.json'):
            self.assertFalse(list(copied.rglob(filename)))

    def test_shared_file_updates_and_proposals_across_clients(self):
        self.write_rules('[R001] original shared rule\n')
        self.assertIn('original shared rule',self.hook().stdout)
        proposal=Path(self.manage('proposal').stdout.strip())
        proposal.write_text('updated shared rule')
        self.manage('edit','R001','--proposal',str(proposal))
        self.assertIn('updated shared rule',self.hook('claude').stdout)
        self.assertIn('updated shared rule',self.hook().stdout)
        self.manage('rollback')
        self.assertIn('original shared rule',self.hook().stdout)

    def test_over_budget_selection_respects_both_limits(self):
        self.write_rules(''.join('[R%03d] sentence %s\n'%(i,'x'*60) for i in range(1,30)))
        self.write_json('config.json',{'max_chars':800,'max_tokens':220})
        context=json.loads(self.hook().stdout)['hookSpecificOutput']['additionalContext']
        self.assertLessEqual(len(context),800)
        self.assertLessEqual(rulelib.measure_tokens(context)[0],220)
        self.assertGreater(self.last_state()['rules_omitted'],0)

    def test_user_can_allow_more_than_native_default(self):
        self.write_rules('[R001] '+'规则'*3000+' TAIL_REACHES_MODEL\n')
        self.write_json('config.json',{'max_tokens':4000,'max_chars':10000})
        context=json.loads(self.hook().stdout)['hookSpecificOutput']['additionalContext']
        self.assertIn('TAIL_REACHES_MODEL',context)
        self.assertGreater(rulelib.measure_tokens(context)[0],2500)
        self.assertLessEqual(rulelib.measure_tokens(context)[0],4000)
        self.assertLessEqual(len(context),10000)

    def test_missing_file_diagnostic_obeys_final_budget(self):
        self.write_json('config.json',{'max_chars':1,'max_tokens':1})
        self.assertEqual(self.inject().stdout,'')
        self.assertFalse(self.last_state()['ok'])
        self.assertEqual(self.last_state()['chars'],0)

    def test_invalid_utf8_diagnostic_obeys_final_budget(self):
        self.rules_file.write_bytes(b'\xff')
        self.write_json('config.json',{'max_chars':1,'max_tokens':1})
        self.assertEqual(self.inject().stdout,'')
        self.assertEqual(self.last_state()['chars'],0)
        self.assertEqual(self.rules_file.read_bytes(),b'\xff')

    def test_config_diagnostic_without_rules_obeys_final_budget(self):
        self.write_rules('; empty\n')
        self.write_json('config.json',{'max_chars':1,'max_tokens':1,'enabled':'invalid'})
        self.assertEqual(self.inject().stdout,'')
        self.assertEqual(self.last_state()['chars'],0)

    def test_unexpected_error_diagnostic_obeys_final_budget(self):
        self.write_rules('[R001] rule\n')
        self.write_json('config.json',{'max_chars':1,'max_tokens':1})
        output=io.StringIO()
        with mock.patch.object(inject,'build_context',side_effect=RuntimeError('synthetic failure')), \
             mock.patch.object(sys,'stdin',io.StringIO('{}')),redirect_stdout(output),redirect_stderr(io.StringIO()):
            inject.main()
        self.assertEqual(output.getvalue(),'')
        self.assertEqual(self.last_state()['chars'],0)

    def test_state_failure_never_emits_second_context(self):
        self.write_rules('[R001] rule\n')
        output=io.StringIO();errors=io.StringIO()
        with mock.patch.object(rulelib,'write_state',side_effect=RuntimeError('synthetic state failure')), \
             mock.patch.object(sys,'stdin',io.StringIO('{}')),redirect_stdout(output),redirect_stderr(errors):
            inject.main()
        self.assertEqual(len(output.getvalue().splitlines()),1)
        self.assertIn('state',errors.getvalue())

    def test_state_and_stderr_failure_never_emit_second_context(self):
        self.write_rules('[R001] rule\n')
        output = io.StringIO()
        errors = mock.Mock()
        errors.write.side_effect = OSError('synthetic closed stderr')
        with mock.patch.object(rulelib, 'write_state', return_value='cannot record injection state'), \
             mock.patch.object(sys, 'stdin', io.StringIO('{}')), \
             redirect_stdout(output), redirect_stderr(errors):
            inject.main()
        self.assertEqual(len(output.getvalue().splitlines()), 1)

    def test_codex_missing_script_reports_error_without_blocking_prompt(self):
        result = subprocess.run([shutil.which('bash'), str(SCRIPTS/'launcher.sh'),
                 '--codex-hook', str(Path(self._tempdir)/'missing-script.py')],
                 env=self.env, input='{}', text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertTrue(result.stderr)

    def test_codex_missing_python_reports_stderr_with_no_context(self):
        if os.name=='nt':self.skipTest('POSIX executable fixture')
        bins=Path(self._tempdir)/'bin';bins.mkdir()
        result=subprocess.run([shutil.which('bash'),str(SCRIPTS/'launcher.sh'),'--codex-hook',str(SCRIPTS/'inject.py')],
                 env=dict(self.env,PATH=str(bins)),input='{}',text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0)
        self.assertEqual(result.stdout,'')
        self.assertIn('Python',result.stderr)
