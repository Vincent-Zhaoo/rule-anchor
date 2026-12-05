#!/usr/bin/env python3
"""Run narrowly targeted semantic mutations in independent disposable source copies."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from build_release import ROOT, public_files

MUTATIONS = (
    ('missing revision accepted', 'scripts/manage_rules.py',
     'return "proposal revision is missing or unreadable; prepare a new proposal"', 'return None',
     'tests.test_release.ReleaseRegressions.test_missing_revision_refuses_write'),
    ('stale revision accepted', 'scripts/manage_rules.py',
     'if expected != rulelib.rules_revision():', 'if False:',
     'tests.test_release.ReleaseRegressions.test_preview_refuses_stale_proposal'),
    ('disabled usage nonzero', 'scripts/manage_rules.py',
     'stats.update({"chars": 0, "tokens": 0})', 'stats.update({})',
     'tests.test_release.ReleaseRegressions.test_status_disabled_reports_zero_actual_injection'),
    ('rollback ID reuse', 'scripts/manage_rules.py',
     'remember_next_id(current + rulelib.parse_rules(restored))', 'pass',
     'tests.test_release.ReleaseRegressions.test_rollback_does_not_reuse_manually_added_high_id'),
    ('snapshot skipped', 'scripts/manage_rules.py',
     'snapshot = rulelib.snapshot(reason)', 'snapshot = None',
     'tests.test_release.ReleaseRegressions.test_snapshot_failure_keeps_original_and_proposal'),
    ('max_chars silently clamped', 'scripts/rulelib.py',
     '    return config, problems\n\n\ndef save_config',
     '    config["max_chars"] = min(config["max_chars"], 10000)\n    return config, problems\n\n\ndef save_config',
     'tests.test_release.BatchAndBudgetTests.test_raised_max_chars_is_honored'),
    ('lock removed', 'scripts/rulelib.py',
     'fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)', 'pass',
     'tests.test_release.RuntimeAndSafetyTests.test_lock_exclusion_is_measured_across_processes'),
    ('edit ignores new text', 'scripts/manage_rules.py',
     'entries[index].text = text', 'entries[index].text = entries[index].text',
     'tests.test_manage.EditRemoveTests.test_edit_replaces_only_that_rule'),
    ('final diagnostic budget bypassed', 'scripts/inject.py',
     '    if not context.strip():\n        return False\n    if not rulelib.within_budget(rulelib.measure(context), config):',
     '    if not context.strip():\n        return False\n    if False:',
     'tests.test_codex.CodexCoreTests.test_config_diagnostic_without_rules_obeys_final_budget'),
    ('state failure retries context', 'scripts/inject.py',
     '        diagnose("[rule-anchor] %s\\n" % error)', '        raise RuntimeError(error)',
     'tests.test_codex.CodexCoreTests.test_state_failure_never_emits_second_context'),
    ('native plugin root ignored', 'hooks/codex.json',
     r'bash \"${PLUGIN_ROOT}/scripts/launcher.sh\"', r'bash \"${CLAUDE_PLUGIN_ROOT}/scripts/launcher.sh\"',
     'tests.test_codex.CodexCoreTests.test_native_root_used_when_compatibility_root_is_wrong'),

    ('Codex reads Claude default directory', 'scripts/rulelib.py',
     'directory = ".codex" if client == "codex" else ".claude"', 'directory = ".claude"',
     'tests.test_harness.HarnessHomeTests.test_explicit_codex_default'),
    ('explicit management client ignored', 'scripts/launcher.sh',
     'export RULE_ANCHOR_CLIENT="$2"', 'export RULE_ANCHOR_CLIENT=claude',
     'tests.test_harness.HarnessFlowTests.test_explicit_client_overrides_inherited_wrong_client'),
    ('explicit rule directory ignored', 'scripts/rulelib.py',
     '    if override:\n        return Path(override).expanduser()',
     '    if False:\n        return Path(override).expanduser()',
     'tests.test_harness.HarnessHomeTests.test_explicit_home_overrides_both_clients'),

)


def main():
    for label, filename, before, after, test in MUTATIONS:
        with tempfile.TemporaryDirectory(prefix='ruleanchor-mutation-') as directory:
            target = Path(directory)
            for path in public_files():
                copied = target / path.relative_to(ROOT)
                copied.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, copied)
            baseline = subprocess.run([sys.executable, '-m', 'unittest', test, '-q'], cwd=target,
                                      capture_output=True, text=True, timeout=60)
            if baseline.returncode:
                raise RuntimeError('baseline did not pass: ' + label + '\n' + baseline.stderr)
            path = target / filename
            source = path.read_text(encoding='utf-8')
            if source.count(before) != 1:
                raise RuntimeError('mutation does not have a unique active target: ' + label)
            path.write_text(source.replace(before, after), encoding='utf-8')
            shutil.rmtree(target / 'scripts/__pycache__', ignore_errors=True)
            result = subprocess.run([sys.executable, '-m', 'unittest', test, '-q'], cwd=target,
                                    capture_output=True, text=True, timeout=60)
            if result.returncode == 0 or 'AssertionError' not in result.stderr or 'SyntaxError' in result.stderr:
                raise RuntimeError('no semantic assertion failure: ' + label + '\n' + result.stderr)
            assertion = next(line.strip() for line in result.stderr.splitlines() if line.startswith('AssertionError'))
            print('KILLED %s: %s' % (label, assertion))
    print('PASS MUTATION_CHECKS_COMPLETE (%d semantic mutations)' % len(MUTATIONS))
    return 0


if __name__ == '__main__':
    sys.exit(main())
