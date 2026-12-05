#!/usr/bin/env python3
"""Exercise the installed Codex client against a local Responses fixture.

The fixture trusts only its disposable plugin copy after checking the loaded hook
against that copy. It never changes the user's hook trust, rules, auth or model.
This checks transport and local operations, not real-model adherence or VS Code UI.
"""
from contextlib import ExitStack
import argparse
import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from build_release import ROOT, public_files


class ResponsesFixture:
    def __init__(self):
        self.requests = []
        fixture = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(b'{"data":[]}')

            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers.get('Content-Length', '0'))))
                fixture.requests.append(data)
                message = {'type': 'message', 'id': 'msg_fixture', 'status': 'completed',
                           'role': 'assistant', 'content': [{'type': 'output_text',
                           'text': 'LOCAL_FIXTURE_OK', 'annotations': []}]}
                response = {'id': 'resp_fixture', 'object': 'response', 'created_at': int(time.time()),
                            'model': data.get('model', 'ruleanchor-fixture'), 'status': 'completed',
                            'output': [message], 'usage': {'input_tokens': 100, 'output_tokens': 5,
                            'total_tokens': 105, 'input_tokens_details': {'cached_tokens': 0}}}
                events = [
                    {'type': 'response.created', 'response': dict(response, status='in_progress', output=[])},
                    {'type': 'response.output_item.added', 'output_index': 0,
                     'item': dict(message, status='in_progress', content=[])},
                    {'type': 'response.content_part.added', 'item_id': message['id'], 'output_index': 0,
                     'content_index': 0, 'part': {'type': 'output_text', 'text': '', 'annotations': []}},
                    {'type': 'response.output_text.delta', 'item_id': message['id'], 'output_index': 0,
                     'content_index': 0, 'delta': 'LOCAL_FIXTURE_OK'},
                    {'type': 'response.output_text.done', 'item_id': message['id'], 'output_index': 0,
                     'content_index': 0, 'text': 'LOCAL_FIXTURE_OK'},
                    {'type': 'response.output_item.done', 'output_index': 0, 'item': message},
                    {'type': 'response.completed', 'response': response},
                ]
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream')
                self.end_headers()
                for event in events:
                    self.wfile.write(('event: %s\ndata: %s\n\n' %
                                      (event['type'], json.dumps(event))).encode())

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


class Client:
    def __init__(self, binary, home, project, env):
        self.events = []
        self.serial = 0
        self.pending = queue.Queue()
        self.errors = []
        self.proc = subprocess.Popen([str(binary), 'app-server', '--stdio'], cwd=project, env=env,
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    text=True, encoding='utf-8', bufsize=1)

        def read():
            for line in self.proc.stdout:
                try:
                    self.pending.put(json.loads(line))
                except ValueError:
                    self.errors.append('non-JSON client output')

        def read_errors():
            for line in self.proc.stderr:
                # Synthetic test errors only; keep bounded diagnostics in memory.
                self.errors.append(line.strip())
                self.errors[:] = self.errors[-30:]

        self.readers = [threading.Thread(target=read, daemon=True),
                        threading.Thread(target=read_errors, daemon=True)]
        for reader in self.readers:
            reader.start()
        self.call('initialize', {'clientInfo': {'name': 'ruleanchor_fixture', 'version': '0.1.0'},
                                'capabilities': {'experimentalApi': True}})
        self.send({'method': 'initialized', 'params': {}})

    def send(self, data):
        self.proc.stdin.write(json.dumps(data) + '\n')
        self.proc.stdin.flush()

    def receive(self, timeout=30):
        try:
            event = self.pending.get(timeout=timeout)
        except queue.Empty:
            raise RuntimeError('client timed out: ' + '\n'.join(self.errors[-4:]))
        self.events.append(event)
        return event

    def call(self, method, params):
        self.serial += 1
        ident = self.serial
        self.send({'id': ident, 'method': method, 'params': params})
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            event = self.receive(max(.1, deadline - time.monotonic()))
            if event.get('id') == ident:
                if 'error' in event:
                    raise RuntimeError('%s: %s' % (method, event['error']))
                return event.get('result')
        raise RuntimeError('no response: ' + method)

    def turn(self, thread_id, text, skill=None):
        offset = len(self.events)
        inputs = [{'type': 'text', 'text': text, 'text_elements': []}]
        if skill:
            inputs.append({'type': 'skill', 'name': skill['name'], 'path': skill['path']})
        self.call('turn/start', {'threadId': thread_id, 'input': inputs})
        deadline = time.monotonic() + 30
        while not any(e.get('method') == 'turn/completed' for e in self.events[offset:]):
            self.receive(max(.1, deadline - time.monotonic()))
        events = self.events[offset:]
        completed = [e['params']['turn'] for e in events if e.get('method') == 'turn/completed']
        assert len(completed) == 1 and completed[0]['status'] == 'completed', completed
        assert not completed[0].get('error'), completed
        starts = [e for e in events if e.get('method') == 'hook/started'
                  and e['params']['run']['eventName'] == 'userPromptSubmit']
        ends = [e for e in events if e.get('method') == 'hook/completed'
                and e['params']['run']['eventName'] == 'userPromptSubmit']
        assert len(starts) == len(ends) == 1, 'expected exactly one hook invocation per turn'
        assert ends[0]['params']['run']['status'] == 'completed', ends[0]
        return events

    def close(self):
        if self.proc.poll() is None:
            self.proc.stdin.close()
            try:
                self.proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
                self.proc.wait(timeout=5)
        for reader in self.readers:
            reader.join(timeout=2)
        self.proc.stdout.close()
        self.proc.stderr.close()


def run(cli=None, output=None, probe_portable=False):
    binary = str(cli or shutil.which('codex') or '')
    if not binary:
        print('UNAVAILABLE: Codex is not installed')
        return 2
    report = {'version': subprocess.check_output([binary, '--version'], text=True).strip(),
              'fixture': 'local Responses API', 'paid_inference': False, 'cases': []}

    def passed(name):
        report['cases'].append(name)
        print('PASS ' + name, flush=True)

    fixture = ResponsesFixture()
    client = None
    def close_active_client():
        if client:
            client.close()

    try:
        with ExitStack() as stack:
            directory = stack.enter_context(tempfile.TemporaryDirectory(
                prefix='ruleanchor-codex-', dir=os.environ.get('RULEANCHOR_TEST_TMPDIR')))
            # Stop the last app-server before removing its writable home.
            stack.callback(close_active_client)
            base = Path(directory)
            source = base / 'plugin source 规则'
            for path in public_files():
                copied = source / path.relative_to(ROOT)
                copied.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, copied)
            project = base / 'project'
            project.mkdir()
            home = base / 'codex home 规则'
            home.mkdir()
            rules = base / 'shared rules 规则'
            env = dict(os.environ)
            for key in list(env):
                if key.startswith(('OPENAI_', 'ANTHROPIC_', 'CLAUDE_')) or key in ('CLAUDECODE', 'RULE_ANCHOR_CLIENT'):
                    env.pop(key)
            env.update({'HOME': str(base), 'USERPROFILE': str(base), 'CODEX_HOME': str(home), 'RULE_ANCHOR_HOME': str(rules),
                        'RULEANCHOR_TEST_API_KEY': 'local-fixture-not-a-secret'})
            config = home / 'config.toml'
            config.write_text('''model = "ruleanchor-fixture"
model_provider = "ruleanchor_fixture"
[model_providers.ruleanchor_fixture]
name = "Local fixture"
base_url = "http://127.0.0.1:%d/v1"
env_key = "RULEANCHOR_TEST_API_KEY"
wire_api = "responses"
requires_openai_auth = false
request_max_retries = 0
stream_max_retries = 0
stream_idle_timeout_ms = 5000
[features]
remote_plugin = false
enable_request_compression = false
''' % fixture.server.server_port, encoding='utf-8')

            def command(args):
                result = subprocess.run(args, cwd=project, env=env, input='', text=True,
                        encoding='utf-8', stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=45)
                if result.returncode:
                    raise RuntimeError('command failed: %s\n%s\n%s' %
                                       (args, result.stdout[-1000:], result.stderr[-1000:]))
                return result.stdout

            manage_script = source / 'scripts/manage_rules.py'

            def manage_for(client_name, *args):
                return command(['bash', str(source / 'scripts/launcher.sh'), '--client',
                                client_name, str(manage_script)] + list(args))

            def manage(*args):
                return manage_for('codex', *args)

            def connect():
                return Client(binary, home, project, env)

            def trust_loaded_hook(connection):
                data = connection.call('hooks/list', {'cwds': [str(project)]})
                loaded = [h for d in data['data'] for h in d['hooks']
                          if h.get('pluginId') == 'rule-anchor@rule-anchor']
                assert len(loaded) == 1, 'expected one native hook: ' + json.dumps(data) + '\n' + '\n'.join(connection.errors[-12:])
                h = loaded[0]
                assert h['eventName'] == 'userPromptSubmit' and h['additionalContextLimit'] == 0
                assert Path(h['sourcePath']).name == 'codex.json'
                assert '--codex-hook' in h['command'] and 'launcher.sh' in h['command']
                assert h['trustStatus'] in ('untrusted', 'modified', 'trusted')
                # The fixture owns and has just copied the reviewed local source.
                # Register the exact definition/content hashes via the same state
                # fields as /hooks; no bypass flag or real user config is used.
                if h['trustStatus'] != 'trusted':
                    hashes = h['currentHash'].split('/')
                    assert len(hashes) == 2
                    fields = ('trusted_hash', 'trusted_content_hash')
                    edits = [{'keyPath': 'hooks.state.' + json.dumps(h['key']) + '.' + field,
                              'value': value, 'mergeStrategy': 'replace'}
                             for field, value in zip(fields, hashes)]
                    connection.call('config/batchWrite', {'edits': edits, 'reloadUserConfig': True})
                return h

            if probe_portable:
                portable = source / 'plugin.json'
                portable.write_text(json.dumps({
                    '$schema': 'https://agent-plugins.org/schemas/1.0.0/plugin.schema.json',
                    'name': 'rule-anchor', 'version': '0.1.0',
                    'description': 'Re-inject standing behavioral rules on every turn.',
                    'extensions': {'com.openai': {'hooks': './hooks/codex.json'}}}), encoding='utf-8')
                command([binary, 'plugin', 'marketplace', 'add', str(source), '--json'])
                command([binary, 'plugin', 'add', 'rule-anchor@rule-anchor', '--json'])
                client = connect()
                hooks = client.call('hooks/list', {'cwds': [str(project)]})
                skills = client.call('skills/list', {'cwds': [str(project)], 'forceReload': True})
                report['portable_probe'] = {
                    'hooks': sum(h.get('pluginId') == 'rule-anchor@rule-anchor'
                                 for d in hooks['data'] for h in d['hooks']),
                    'skills': sum(s.get('pluginId') == 'rule-anchor@rule-anchor'
                                  for d in skills['data'] for s in d['skills'])}
                print('PORTABLE_PROBE ' + json.dumps(report['portable_probe']), flush=True)
                client.close()
                client = None
                command([binary, 'plugin', 'remove', 'rule-anchor@rule-anchor'])
                portable.unlink()

            command([binary, 'plugin', 'marketplace', 'add', str(source), '--json'])
            installed = json.loads(command([binary, 'plugin', 'add', 'rule-anchor@rule-anchor', '--json']))
            assert installed['version'] == '0.1.0'
            passed('native compatibility manifest installed from local source with spaces and Unicode')
            client = connect()
            trust_loaded_hook(client)
            client.close()
            client = connect()
            assert trust_loaded_hook(client)['trustStatus'] == 'trusted'
            passed('one native hook discovered and exact reviewed hashes retained')
            discovered = client.call('skills/list', {'cwds': [str(project)], 'forceReload': True})
            loaded_skills = [s for d in discovered['data'] for s in d['skills']
                             if s.get('pluginId') == 'rule-anchor@rule-anchor']
            assert len(loaded_skills) == 3, 'expected exactly three shared skills'
            skills = {s['name']: s for s in loaded_skills}
            assert set(skills) == {'rule-anchor:manage-rules', 'rule-anchor:capture-deviation',
                                  'rule-anchor:review-rules'}
            passed('all three shared skills discovered')
            manage('init', '--empty')
            manage('add', 'RULEANCHOR_FIRST')
            cli_count = len(fixture.requests)
            cli_output = command([binary, 'exec', '--skip-git-repo-check', '--sandbox',
                                  'read-only', '--json', 'Local CLI fixture probe'])
            assert 'LOCAL_FIXTURE_OK' in cli_output
            assert len(fixture.requests) == cli_count + 1
            assert 'RULEANCHOR_FIRST' in json.dumps(fixture.requests[-1]['input'])
            cli_state = json.loads((rules / 'last_inject.json').read_text())
            assert cli_state['client'] == 'codex' and cli_state['ok']
            passed('actual codex exec command submits injected rule to local API fixture')
            thread = client.call('thread/start', {'cwd': str(project), 'model': 'ruleanchor-fixture',
                       'modelProvider': 'ruleanchor_fixture', 'approvalPolicy': 'never', 'sandbox': 'read-only'})
            thread_id = thread['thread']['id']

            def turn(label, marker=None, skill=None):
                count = len(fixture.requests)
                events = client.turn(thread_id, label, skill)
                assert len(fixture.requests) == count + 1, 'fixture expected one model request'
                payload = json.dumps(fixture.requests[-1]['input'], ensure_ascii=False)
                state = json.loads((rules / 'last_inject.json').read_text(encoding='utf-8'))
                assert state['session_id'] == thread_id and state['client'] == 'codex'
                if marker:
                    assert marker in payload, 'rule missing from actual outgoing request'
                    assert state['ok'] and state['rules'] > 0
                return payload, state, events

            payload, state, _ = turn('First prompt', 'RULEANCHOR_FIRST')
            assert payload.count('RULEANCHOR_FIRST') == 1
            passed('one hook per turn; additionalContext reaches actual request; session recorded')
            (rules / 'rules.txt').write_text('[R001] RULEANCHOR_SECOND\n', encoding='utf-8')
            turn('Second prompt in the same thread', 'RULEANCHOR_SECOND')
            passed('manual edit read on next turn of the same live thread')
            manage('off')
            _, state, _ = turn('Disabled prompt')
            assert state['skipped'] == 'disabled' and state['chars'] == 0
            manage('on')
            turn('Reenabled prompt', 'RULEANCHOR_SECOND')
            passed('off and on in the same thread')
            (rules / 'rules.txt').write_text('; empty rules\n', encoding='utf-8')
            _, state, _ = turn('Empty rule prompt')
            assert state['skipped'] == 'empty' and state['chars'] == 0
            passed('empty rules emit no context')
            (rules / 'rules.txt').write_text(''.join('[R%03d] BUDGET_RULE_%03d %s\n' %
                                          (i, i, 'x' * 80) for i in range(1, 30)), encoding='utf-8')
            settings = json.loads((rules / 'config.json').read_text())
            settings.update(max_tokens=220, max_chars=800)
            (rules / 'config.json').write_text(json.dumps(settings))
            _, state, _ = turn('Over budget prompt')
            assert state['over_budget'] and state['rules_omitted'] > 0
            assert state['tokens'] <= 220 and state['chars'] <= 800
            passed('whole-rule budget selection and omission recorded')
            settings.update(max_tokens=4000, max_chars=10000)
            (rules / 'config.json').write_text(json.dumps(settings))
            (rules / 'rules.txt').write_text('[R001] ' + '规则' * 3000 + ' NATIVE_LIMIT_TAIL\n', encoding='utf-8')
            payload, state, _ = turn('Above native default', 'NATIVE_LIMIT_TAIL')
            assert 2500 < state['tokens'] <= 4000 and state['rules_omitted'] == 0
            assert '规则' * 3000 + ' NATIVE_LIMIT_TAIL' in payload
            passed('user 4000-token proxy budget reaches model input without native spilling')
            settings.update(max_tokens=1, max_chars=1)
            (rules / 'config.json').write_text(json.dumps(settings))
            (rules / 'rules.txt').unlink()
            _, state, _ = turn('Missing rules under tiny budget')
            assert not state['ok'] and state['chars'] == state['tokens'] == 0
            passed('error output respects tiny final budgets without blocking prompt')
            settings.update(max_tokens=2500, max_chars=10000)
            (rules / 'config.json').write_text('{broken', encoding='utf-8')
            (rules / 'rules.txt').write_text('[R001] CONFIG_ERROR_RULE\n', encoding='utf-8')
            turn('Malformed configuration', 'CONFIG_ERROR_RULE')
            (rules / 'config.json').write_text(json.dumps(settings))
            (rules / 'rules.txt').write_bytes(b'\xff')
            _, state, _ = turn('Invalid UTF-8 rules')
            assert not state['ok'] and 'UTF-8' in state['error']
            (rules / 'rules.txt').write_text('[R001] SHARED_CLIENT_RULE\n', encoding='utf-8')
            passed('invalid JSON and unreadable rule content diagnosed; request continues')
            # Claude launcher reads precisely the same file, not a copied rule set.
            claude = subprocess.run(['bash', str(source/'scripts/launcher.sh'), '--hook',
                     str(source/'scripts/inject.py')], env=env, input='{"session_id":"claude-fixture"}',
                     text=True, encoding='utf-8', capture_output=True, check=True)
            assert 'SHARED_CLIENT_RULE' in claude.stdout
            turn('Shared rules after Claude hook', 'SHARED_CLIENT_RULE')
            passed('Claude and Codex adapters read the same external rule home')
            for name, phrase in (('rule-anchor:manage-rules', 'The agent runs the bundled management script'),
                                 ('rule-anchor:capture-deviation', 'Before proposing'),
                                 ('rule-anchor:review-rules', 'Say what you can actually see')):
                payload, _, _ = turn('Read this shared skill without editing rules', skill=skills[name])
                assert phrase in payload, 'skill contents not passed through client'
                # Native skill loading must resolve the shared compatibility root.
                assert 'resolve the plugin root from this loaded' in payload
                assert str(Path(skills[name]['path']).parents[2]) in payload
            passed('shared management, Capture and Review skills loaded with portable path instructions')
            saved_home = base / 'saved-rule-home'
            rules.rename(saved_home)
            rules.write_text('synthetic path collision', encoding='utf-8')
            try:
                before_request = len(fixture.requests)
                client.turn(thread_id, 'Rule home is a file instead of a directory')
                assert len(fixture.requests) == before_request + 1
                assert 'injection failed' in json.dumps(fixture.requests[-1]['input'])
            finally:
                rules.unlink()
                saved_home.rename(rules)
            passed('invalid rule-home path and failed state recording do not block a completed turn')
            client.close()
            client = None
            protected = {p: p.read_bytes() for p in [rules/'rules.txt', rules/'config.json'] +
                         list((rules/'history').glob('*.txt'))}
            command([binary, 'plugin', 'remove', 'rule-anchor@rule-anchor'])
            assert all(p.read_bytes() == text for p, text in protected.items())
            command([binary, 'plugin', 'add', 'rule-anchor@rule-anchor', '--json'])
            assert all(p.read_bytes() == text for p, text in protected.items())
            # Reconciliation of a changed source tests an actual update without
            # changing repository versions. Only disposable metadata is bumped.
            for filename in ('.codex-plugin/plugin.json', '.claude-plugin/plugin.json', '.claude-plugin/marketplace.json'):
                p = source / filename
                data = json.loads(p.read_text())
                if filename.endswith('marketplace.json'):
                    data['plugins'][0]['version'] = '0.1.1'
                else:
                    data['version'] = '0.1.1'
                p.write_text(json.dumps(data))
            updated = json.loads(command([binary, 'plugin', 'add', 'rule-anchor@rule-anchor', '--json']))
            assert updated['version'] == '0.1.1', updated
            assert all(p.read_bytes() == text for p, text in protected.items())
            passed('uninstall, reinstall and actual version update retain rules/config/history')

            # Without an override, each adapter and its management commands must
            # use the same private HOME and retain the other client's files.
            def data_files(directory):
                return {p.relative_to(directory).as_posix(): p.read_bytes()
                        for p in directory.rglob('*') if p.is_file()}

            override_rules = rules
            override_data = data_files(override_rules)
            env.pop('RULE_ANCHOR_HOME')
            env.pop('RULE_ANCHOR_CLIENT', None)
            rules = base / '.codex/rule-anchor'
            other_rules = base / '.claude/rule-anchor'
            assert not (rules / 'rules.txt').exists()
            manage_for('claude', 'init', '--empty')
            manage_for('claude', 'add', 'CLAUDE_DEFAULT_OTHER_CLIENT')
            other_hook = subprocess.run(['bash', str(source / 'scripts/launcher.sh'),
                         '--hook', str(source / 'scripts/inject.py')], env=env,
                         input='{"session_id":"claude-default-fixture"}', text=True,
                         encoding='utf-8', capture_output=True, check=True)
            assert 'CLAUDE_DEFAULT_OTHER_CLIENT' in other_hook.stdout
            other_state = json.loads((other_rules / 'last_inject.json').read_text())
            assert other_state['client'] == 'claude'
            other_data = data_files(other_rules)
            manage('init', '--empty')
            manage('add', 'CODEX_DEFAULT_FIRST')
            assert json.loads(manage('status', '--json'))['home'] == str(rules)
            client = connect()
            trust_loaded_hook(client)
            client.close()
            client = connect()
            assert trust_loaded_hook(client)['trustStatus'] == 'trusted'
            default_thread = client.call('thread/start', {'cwd': str(project),
                             'model': 'ruleanchor-fixture', 'modelProvider': 'ruleanchor_fixture',
                             'approvalPolicy': 'never', 'sandbox': 'read-only'})
            thread_id = default_thread['thread']['id']
            payload, state, _ = turn('Default Codex directory', 'CODEX_DEFAULT_FIRST')
            assert 'CLAUDE_DEFAULT_OTHER_CLIENT' not in payload
            assert 'SHARED_CLIENT_RULE' not in payload
            assert data_files(other_rules) == other_data
            assert data_files(override_rules) == override_data
            passed('default Codex directory is independent of CODEX_HOME, Claude rules and explicit override data')
            manage('edit', 'R001', 'CODEX_DEFAULT_EDITED')
            payload, _, _ = turn('Edited default Codex rule', 'CODEX_DEFAULT_EDITED')
            assert 'CLAUDE_DEFAULT_OTHER_CLIENT' not in payload
            assert data_files(other_rules) == other_data
            passed('manager edit in default Codex directory takes effect on the next turn of the same thread')
            manage('off')
            _, state, _ = turn('Default Codex disabled')
            assert state['skipped'] == 'disabled' and state['chars'] == 0
            assert not json.loads(manage('status', '--json'))['enabled']
            assert data_files(other_rules) == other_data
            manage('on')
            turn('Default Codex restored', 'CODEX_DEFAULT_EDITED')
            manage('rollback')
            assert 'CODEX_DEFAULT_FIRST' in (rules / 'rules.txt').read_text()
            assert 'CODEX_DEFAULT_EDITED' not in (rules / 'rules.txt').read_text()
            turn('Default Codex rolled back', 'CODEX_DEFAULT_FIRST')
            history = list((rules / 'history').glob('*.txt'))
            assert any('CODEX_DEFAULT_FIRST' in p.read_text() for p in history)
            assert any('CODEX_DEFAULT_EDITED' in p.read_text() for p in history)
            assert all(b'CLAUDE_DEFAULT_OTHER_CLIENT' not in data
                       for data in data_files(rules).values())
            assert data_files(other_rules) == other_data
            assert data_files(override_rules) == override_data
            passed('default Codex off/on, history and rollback leave Claude and override data unchanged')
            client.close()
            client = None
            owned_data = data_files(rules)
            command([binary, 'plugin', 'remove', 'rule-anchor@rule-anchor'])
            assert data_files(rules) == owned_data
            assert data_files(other_rules) == other_data
            assert data_files(override_rules) == override_data
            command([binary, 'plugin', 'add', 'rule-anchor@rule-anchor', '--json'])
            assert data_files(rules) == owned_data
            assert data_files(other_rules) == other_data
            client = connect()
            trust_loaded_hook(client)
            reinstall_thread = client.call('thread/start', {'cwd': str(project),
                               'model': 'ruleanchor-fixture', 'modelProvider': 'ruleanchor_fixture',
                               'approvalPolicy': 'never', 'sandbox': 'read-only'})
            thread_id = reinstall_thread['thread']['id']
            payload, _, _ = turn('Reinstalled default Codex plugin', 'CODEX_DEFAULT_FIRST')
            assert 'CLAUDE_DEFAULT_OTHER_CLIENT' not in payload
            assert data_files(other_rules) == other_data
            assert data_files(override_rules) == override_data
            passed('default Codex uninstall and reinstall preserve each client directory without copying rules')
            report['passed'] = True
            report['requests'] = len(fixture.requests)
            print('PASS CODEX_INTEGRATION_COMPLETE (local API fixture; no real model inference)', flush=True)
    finally:
        fixture.close()
        if output:
            Path(output).parent.mkdir(parents=True, exist_ok=True)
            Path(output).write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cli', help='explicit Codex binary, including an extension backend')
    parser.add_argument('--output', help='write a summary, without prompt or rule text')
    parser.add_argument('--probe-portable', action='store_true',
                        help='also measure root portable manifest discovery in the disposable copy')
    args = parser.parse_args()
    sys.exit(run(args.cli, args.output, args.probe_portable))
