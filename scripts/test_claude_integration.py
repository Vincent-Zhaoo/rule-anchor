#!/usr/bin/env python3
"""Real Claude Code client, local fake Messages API; no paid model calls.

Exercises install/load/hook/request transport and lifecycle in a disposable home.
This is a host integration test, never a measurement of model compliance.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
from build_release import public_files


def run(cli=None):
    cli = cli or shutil.which('claude')
    if not cli:
        print('UNAVAILABLE: Claude Code is not installed')
        return 2
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', '0'))))
            if 'count_tokens' in self.path:
                result = {'input_tokens': 100}
            else:
                requests.append(body)
                result = {'id': 'msg_fixture', 'type': 'message', 'role': 'assistant',
                          'model': body.get('model', 'fixture'),
                          'content': [{'type': 'text', 'text': 'LOCAL_FIXTURE_OK'}],
                          'stop_reason': 'end_turn', 'stop_sequence': None,
                          'usage': {'input_tokens': 100, 'output_tokens': 5}}
            self.send_response(200)
            if body.get('stream') and 'count_tokens' not in self.path:
                self.send_header('Content-Type', 'text/event-stream')
                self.end_headers()
                events = [('message_start', {'type': 'message_start', 'message': dict(result, content=[], stop_reason=None)}),
                          ('content_block_start', {'type': 'content_block_start', 'index': 0,
                                                   'content_block': {'type': 'text', 'text': ''}}),
                          ('content_block_delta', {'type': 'content_block_delta', 'index': 0,
                                                   'delta': {'type': 'text_delta', 'text': 'LOCAL_FIXTURE_OK'}}),
                          ('content_block_stop', {'type': 'content_block_stop', 'index': 0}),
                          ('message_delta', {'type': 'message_delta', 'delta': {'stop_reason': 'end_turn', 'stop_sequence': None},
                                             'usage': {'output_tokens': 5}}),
                          ('message_stop', {'type': 'message_stop'})]
                for event, data in events:
                    self.wfile.write(('event: %s\ndata: %s\n\n' % (event, json.dumps(data))).encode())
            else:
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps(result).encode())

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with tempfile.TemporaryDirectory(prefix='ruleanchor-claude-') as temporary:
            base = Path(temporary)
            project = base / 'project'
            project.mkdir()
            plugin = base / 'plugin source'
            for source in public_files():
                copied = plugin / source.relative_to(ROOT)
                copied.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, copied)
            env = dict(os.environ)
            # No user's settings, auth, plugin inventory, MCP servers or rules.
            for key in list(env):
                if key.startswith(('ANTHROPIC_', 'CLAUDE_')) or key in ('CLAUDECODE', 'RULE_ANCHOR_CLIENT'):
                    env.pop(key)
            env.update({'HOME': str(base), 'USERPROFILE': str(base), 'CLAUDE_CONFIG_DIR': str(base / '.claude'),
                        'RULE_ANCHOR_HOME': str(base / 'rules'),
                        'ANTHROPIC_API_KEY': 'local-fixture-not-a-secret',
                        'ANTHROPIC_BASE_URL': 'http://127.0.0.1:%d' % server.server_port,
                        'CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC': '1',
                        'DISABLE_AUTOUPDATER': '1', 'DISABLE_TELEMETRY': '1',
                        'DISABLE_ERROR_REPORTING': '1'})
            config = base / '.claude'
            config.mkdir()
            (config / 'settings.json').write_text(json.dumps({'skipDangerousModePermissionPrompt': False}))

            def command(args, timeout=45):
                result = subprocess.run(args, cwd=project, env=env, input='', text=True,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
                if result.returncode:
                    raise RuntimeError('%s\n%s\n%s' % (args, result.stdout[-2000:], result.stderr[-2000:]))
                return result.stdout

            def manage_for(client_name, *args):
                return command(['bash', str(plugin / 'scripts/launcher.sh'), '--client',
                                client_name, str(plugin / 'scripts/manage_rules.py')] + list(args))

            def manage(*args):
                return manage_for('claude', *args)

            def prompt(text):
                count = len(requests)
                out = command([cli, '-p', text, '--model', 'claude-sonnet-4-5', '--output-format', 'json',
                               '--tools', '', '--strict-mcp-config', '--mcp-config', '{"mcpServers":{}}',
                               '--max-turns', '1', '--no-session-persistence', '--setting-sources', 'user'])
                assert len(requests) > count, 'Client made no Messages request'
                assert 'LOCAL_FIXTURE_OK' in out, out[-1000:]
                return json.dumps(requests[-1]['messages'], ensure_ascii=False)

            print(command([cli, '--version']).strip())
            command([cli, 'plugin', 'install', 'rule-anchor', '--marketplace', str(plugin)])
            inventory = command([cli, 'plugin', 'list', '--json'])
            assert 'rule-anchor@rule-anchor' in inventory, inventory
            print('PASS local marketplace install and inventory')
            manage('init', '--empty')
            manage('add', 'RULEANCHOR_INTEGRATION_FIRST')
            first = prompt('Reply briefly.')
            assert 'RULEANCHOR_INTEGRATION_FIRST' in first, first[-2000:]
            state = json.loads(manage('status', '--json'))
            assert state['last_inject']['ok'] and state['last_inject']['rules'] == 1, state
            print('PASS UserPromptSubmit execution and additionalContext in actual outgoing request')
            # Direct edits intentionally have no snapshot; next prompt re-reads the file.
            path = base / 'rules/rules.txt'
            path.write_text('[R001] RULEANCHOR_INTEGRATION_SECOND\n')
            second = prompt('Reply briefly again.')
            assert 'RULEANCHOR_INTEGRATION_SECOND' in second and 'RULEANCHOR_INTEGRATION_FIRST' not in second
            print('PASS edited rules take effect on next prompt')
            for skill in ('capture-deviation', 'review-rules'):
                text = prompt('/rule-anchor:' + skill)
                # Slash expansion places skill content into the actual request.
                expected = 'Before proposing' if skill == 'capture-deviation' else 'Say what you can actually see'
                assert expected in text, text[-2500:]
                print('PASS skill expansion: ' + skill + ' (reasoning/confirmation NOT evaluated)')
            manage('off')
            assert 'RULEANCHOR_INTEGRATION_SECOND' not in prompt('Disabled probe.')
            manage('on')
            assert 'RULEANCHOR_INTEGRATION_SECOND' in prompt('Enabled probe.')
            print('PASS off/on')
            config_path = base / 'rules/config.json'
            settings = json.loads(config_path.read_text(encoding='utf-8'))
            original_settings = dict(settings)
            settings.update(max_chars=20000, max_tokens=20000)
            config_path.write_text(json.dumps(settings), encoding='utf-8')
            path.write_text('[R001] RULEANCHOR_SPILL_START ' + 'x ' * 6000 + 'RULEANCHOR_SPILL_END\n', encoding='utf-8')
            spilled = prompt('Large context probe.')
            assert 'RULEANCHOR_SPILL_START' in spilled and 'RULEANCHOR_SPILL_END' not in spilled
            emitted = json.loads(manage('status', '--json'))
            assert emitted['max_chars'] == 20000 and emitted['last_inject']['chars'] > 10000
            print('PASS max_chars 20000 honored; real client sends preview instead of full block')
            path.write_text('[R001] RULEANCHOR_INTEGRATION_SECOND\n', encoding='utf-8')
            config_path.write_text(json.dumps(original_settings), encoding='utf-8')
            protected = {p: p.read_bytes() for p in [path, config_path] + list((base / 'rules/history').glob('*.txt'))}
            # A real version change distinguishes update from a no-op. Only the
            # disposable source copy is changed; repository manifests stay 0.1.0.
            for filename in ('plugin.json', 'marketplace.json'):
                manifest = plugin / '.claude-plugin' / filename
                data = json.loads(manifest.read_text(encoding='utf-8'))
                if filename == 'plugin.json':
                    data['version'] = '0.1.1'
                else:
                    data['plugins'][0]['version'] = '0.1.1'
                manifest.write_text(json.dumps(data), encoding='utf-8')
            command([cli, 'plugin', 'marketplace', 'update', 'rule-anchor'])
            command([cli, 'plugin', 'update', 'rule-anchor@rule-anchor'])
            assert all(p.read_bytes() == data for p, data in protected.items())
            updated = json.loads(command([cli, 'plugin', 'list', '--json']))
            assert any(p.get('id') == 'rule-anchor@rule-anchor' and p.get('version') == '0.1.1' for p in updated), updated
            command([cli, 'plugin', 'disable', 'rule-anchor@rule-anchor'])
            assert 'RULEANCHOR_INTEGRATION_SECOND' not in prompt('Plugin disabled probe.')
            command([cli, 'plugin', 'enable', 'rule-anchor@rule-anchor'])
            assert 'RULEANCHOR_INTEGRATION_SECOND' in prompt('Plugin enabled probe.')
            command([cli, 'plugin', 'uninstall', 'rule-anchor@rule-anchor'])
            assert all(p.read_bytes() == data for p, data in protected.items())
            print('PASS update 0.1.0 -> 0.1.1, plugin disable/enable, uninstall retain user rules')

            def data_files(directory):
                return {p.relative_to(directory).as_posix(): p.read_bytes()
                        for p in directory.rglob('*') if p.is_file()}

            override_rules = base / 'rules'
            override_data = data_files(override_rules)
            env.pop('RULE_ANCHOR_HOME')
            env.pop('RULE_ANCHOR_CLIENT', None)
            default_rules = base / '.claude/rule-anchor'
            other_rules = base / '.codex/rule-anchor'
            assert not (default_rules / 'rules.txt').exists()
            manage_for('codex', 'init', '--empty')
            manage_for('codex', 'add', 'CODEX_DEFAULT_OTHER_CLIENT')
            other_hook = subprocess.run(['bash', str(plugin / 'scripts/launcher.sh'),
                         '--codex-hook', str(plugin / 'scripts/inject.py')], env=env,
                         input='{"session_id":"codex-default-fixture"}', text=True,
                         encoding='utf-8', capture_output=True, check=True)
            assert 'CODEX_DEFAULT_OTHER_CLIENT' in other_hook.stdout
            assert json.loads((other_rules / 'last_inject.json').read_text())['client'] == 'codex'
            other_data = data_files(other_rules)
            command([cli, 'plugin', 'install', 'rule-anchor', '--marketplace', str(plugin)])
            manage('init', '--empty')
            manage('add', 'CLAUDE_DEFAULT_FIRST')
            default_status = json.loads(manage('status', '--json'))
            assert default_status['home'] == str(default_rules)
            first_default = prompt('Default Claude directory probe.')
            assert 'CLAUDE_DEFAULT_FIRST' in first_default
            assert 'CODEX_DEFAULT_OTHER_CLIENT' not in first_default
            assert 'RULEANCHOR_INTEGRATION_SECOND' not in first_default
            assert json.loads((default_rules / 'last_inject.json').read_text())['client'] == 'claude'
            assert data_files(other_rules) == other_data
            assert data_files(override_rules) == override_data
            print('PASS default Claude directory is separate from Codex and explicit override data')
            manage('edit', 'R001', 'CLAUDE_DEFAULT_EDITED')
            edited_default = prompt('Edited default Claude rule probe.')
            assert 'CLAUDE_DEFAULT_EDITED' in edited_default
            assert 'CLAUDE_DEFAULT_FIRST' not in edited_default
            assert 'CODEX_DEFAULT_OTHER_CLIENT' not in edited_default
            assert data_files(other_rules) == other_data
            print('PASS manager edit in default Claude directory takes effect on the next client prompt')
            manage('off')
            assert 'CLAUDE_DEFAULT_EDITED' not in prompt('Disabled default Claude probe.')
            disabled_default = json.loads(manage('status', '--json'))
            assert not disabled_default['enabled']
            assert disabled_default['last_inject']['skipped'] == 'disabled'
            assert data_files(other_rules) == other_data
            manage('on')
            assert 'CLAUDE_DEFAULT_EDITED' in prompt('Restored default Claude probe.')
            manage('rollback')
            default_text = (default_rules / 'rules.txt').read_text()
            assert 'CLAUDE_DEFAULT_FIRST' in default_text and 'CLAUDE_DEFAULT_EDITED' not in default_text
            assert 'CLAUDE_DEFAULT_FIRST' in prompt('Rolled-back default Claude probe.')
            history = list((default_rules / 'history').glob('*.txt'))
            assert any('CLAUDE_DEFAULT_FIRST' in p.read_text() for p in history)
            assert any('CLAUDE_DEFAULT_EDITED' in p.read_text() for p in history)
            assert all(b'CODEX_DEFAULT_OTHER_CLIENT' not in data
                       for data in data_files(default_rules).values())
            assert data_files(other_rules) == other_data
            assert data_files(override_rules) == override_data
            print('PASS default Claude off/on, history and rollback leave Codex and override data unchanged')
            command([cli, 'plugin', 'disable', 'rule-anchor@rule-anchor'])
            assert 'CLAUDE_DEFAULT_FIRST' not in prompt('Disabled default Claude plugin probe.')
            command([cli, 'plugin', 'enable', 'rule-anchor@rule-anchor'])
            assert 'CLAUDE_DEFAULT_FIRST' in prompt('Enabled default Claude plugin probe.')
            owned_data = data_files(default_rules)
            command([cli, 'plugin', 'uninstall', 'rule-anchor@rule-anchor'])
            assert data_files(default_rules) == owned_data
            assert data_files(other_rules) == other_data
            assert data_files(override_rules) == override_data
            command([cli, 'plugin', 'install', 'rule-anchor', '--marketplace', str(plugin)])
            assert data_files(default_rules) == owned_data
            assert 'CLAUDE_DEFAULT_FIRST' in prompt('Reinstalled default Claude plugin probe.')
            assert data_files(other_rules) == other_data
            assert data_files(override_rules) == override_data
            print('PASS default Claude plugin disable/enable, uninstall and reinstall retain both client directories')
            print('PASS CLAUDE_INTEGRATION_COMPLETE (local API fixture; no real model inference)')
            return 0
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cli', help='explicit Claude Code binary, including an extension backend')
    sys.exit(run(parser.parse_args().cli))
