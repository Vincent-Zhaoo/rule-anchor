"""Public source packages exclude local state and generated/private artifacts."""
import tempfile
import unittest
from pathlib import Path
import zipfile

from tests.support import ROOT
import build_release


class PackagingTests(unittest.TestCase):
    def test_allowlisted_archive_has_no_private_or_generated_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            target = build_release.build(Path(directory) / 'release.zip')
            with zipfile.ZipFile(target) as archive:
                prefix = 'rule-anchor-0.1.0/'
                self.assertTrue(all(n.startswith(prefix) for n in archive.namelist()))
                names = [n[len(prefix):] for n in archive.namelist()]
                self.assertIn('.claude-plugin/plugin.json', names)
                self.assertIn('templates/zh/starter.txt', names)
                self.assertIn('skills/capture-deviation/SKILL.md', names)
                self.assertIn(ROOT / 'docs/research/2026-11-06-rule-experiment.md', list(build_release.public_files()))
                self.assertIn('SECURITY.zh.md', names)
                self.assertIn('docs/costs.zh.md', names)
                self.assertEqual(archive.testzip(), None)
                for name in names:
                    self.assertNotIn('__pycache__', name)
                    self.assertFalse(name.endswith(('.pyc', '.pyo')))
                    self.assertFalse(any(part in {'.git', 'Downloads', '.claude', 'history', 'proposals', 'sessions'}
                                         for part in Path(name).parts), name)
                self.assertNotIn('config.json', names)
                self.assertNotIn('rules.txt', names)
