"""Shared helpers for the RuleAnchor tests."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
MANAGE = SCRIPTS / "manage_rules.py"
INJECT = SCRIPTS / "inject.py"

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


class HomeTestCase(unittest.TestCase):
    """Each test gets its own RuleAnchor home through RULE_ANCHOR_HOME."""

    home_name = "rule-anchor-test"

    def setUp(self):
        self._tempdir = tempfile.mkdtemp(prefix="rule-anchor-")
        self.addCleanup(shutil.rmtree, self._tempdir, True)
        self.home = Path(self._tempdir) / self.home_name
        self.home.mkdir(parents=True, exist_ok=True)
        self.env = dict(os.environ)
        self.env["RULE_ANCHOR_HOME"] = str(self.home)
        # In-process imports of rulelib read the environment too. Point them at the
        # temporary home so a test can never touch the real ~/.claude/rule-anchor.
        previous = os.environ.get("RULE_ANCHOR_HOME")
        os.environ["RULE_ANCHOR_HOME"] = str(self.home)

        def restore():
            if previous is None:
                os.environ.pop("RULE_ANCHOR_HOME", None)
            else:
                os.environ["RULE_ANCHOR_HOME"] = previous

        self.addCleanup(restore)

    # -- paths ------------------------------------------------------------- #

    @property
    def rules_file(self):
        return self.home / "rules.txt"

    @property
    def config_file(self):
        return self.home / "config.json"

    @property
    def history_dir(self):
        return self.home / "history"

    def rules_text(self):
        return self.rules_file.read_text(encoding="utf-8")

    def write_rules(self, text):
        with open(str(self.rules_file), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)

    def write_json(self, name, payload):
        (self.home / name).write_text(
            payload if isinstance(payload, str) else json.dumps(payload),
            encoding="utf-8",
        )

    # -- running the scripts ----------------------------------------------- #

    def manage(self, *args, expect=0, input=None):
        completed = subprocess.run(
            [sys.executable, "-X", "utf8", str(MANAGE)] + list(args),
            capture_output=True, text=True, encoding="utf-8", env=self.env,
            input="" if input is None else input,
        )
        if expect is not None:
            self.assertEqual(completed.returncode, expect,
                             "unexpected exit %d\nstdout: %s\nstderr: %s"
                             % (completed.returncode, completed.stdout, completed.stderr))
        return completed

    def inject(self, prompt="hello", payload=None, expect=0):
        body = payload if payload is not None else json.dumps(
            {"prompt": prompt, "session_id": "test-session"}
        )
        completed = subprocess.run(
            [sys.executable, "-X", "utf8", str(INJECT)],
            input=body, capture_output=True, text=True, encoding="utf-8", env=self.env,
        )
        self.assertEqual(completed.returncode, expect,
                         "unexpected exit %d\nstderr: %s" % (completed.returncode, completed.stderr))
        return completed

    def injected_context(self, prompt="hello"):
        result = self.inject(prompt=prompt)
        if not result.stdout.strip():
            return ""
        payload = json.loads(result.stdout)
        return payload["hookSpecificOutput"]["additionalContext"]

    def last_state(self):
        path = self.home / "last_inject.json"
        if not path.exists():
            return {}
        return json.loads(path.read_text(encoding="utf-8"))
