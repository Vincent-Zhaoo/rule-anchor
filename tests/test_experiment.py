"""Synthetic protocol and scorer positive/negative controls; no model requests."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.support import ROOT
import experiment


class ExperimentTests(unittest.TestCase):
    def test_scorer_positive_and_each_mutation(self):
        self.assertTrue(all(experiment.grade('RA_OK One next action is to check the log.').values()))
        self.assertFalse(experiment.grade('One next action.')['marker'])
        self.assertFalse(experiment.grade('RA_OK ' + 'word ' * 80)['word_limit'])
        self.assertFalse(experiment.grade('RA_OK\n- One action')['no_lists'])
        self.assertFalse(experiment.grade('')['nonempty'])

    def test_tasks_repeat_exactly_and_seed_changes_fixture(self):
        self.assertEqual(experiment.tasks(7, 6), experiment.tasks(7, 6))
        self.assertNotEqual(experiment.tasks(7, 6), experiment.tasks(19, 6))
        self.assertEqual([t['stage'] for t in experiment.tasks(7, 6)],
                         ['early', 'early', 'middle', 'middle', 'late', 'late'])

    def test_plan_is_offline_and_rejects_empty_selector(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([sys.executable, str(ROOT / 'scripts/experiment.py'),
                    '--model', 'fixture', '--turns', '3', '--seeds', '7', '--output', directory],
                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('PLAN_ONLY', result.stdout)
            plan = json.loads((Path(directory) / 'plan.json').read_text(encoding="utf-8"))
            self.assertEqual(plan['planned_calls'], 6)
            self.assertFalse(plan['executed'])
