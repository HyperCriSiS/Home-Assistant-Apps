"""Guards of the Trilium App options and their startup script."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

APP = Path(__file__).resolve().parents[2] / "TriliumNext Notes"


class TriliumOptionsTests(unittest.TestCase):
    def setUp(self):
        self.config = yaml.safe_load((APP / "config.yaml").read_text(encoding="utf-8"))
        self.script = (APP / "rootfs/usr/local/bin/ha-start.sh").read_text(encoding="utf-8")

    def test_every_option_has_a_default_and_reaches_trilium(self):
        self.assertEqual(list(self.config["options"]), list(self.config["schema"]))
        for option in self.config["schema"]:
            self.assertIn(f'["{option}", "TRILIUM_', self.script)

    def test_defaults_match_trilium(self):
        self.assertEqual(self.config["options"], {
            "backend_scripting": False,
            "sql_console": False,
            "session_days": 21,
            "log_retention_days": 90,
            "trust_internal_proxies": False,
        })

    def test_logs_stay_out_of_backups(self):
        self.assertIn("log/*", self.config["backup_exclude"])

    def test_image_starts_through_the_option_script(self):
        dockerfile = (APP / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn('CMD ["sh", "/usr/local/bin/ha-start.sh"]', dockerfile)
        self.assertIn("exec sh ./start-docker.sh", self.script)

    def test_integration_test_never_pipes_logs_into_an_early_exit(self):
        # With pipefail, grep -q closing the pipe early fails the step with 141 (SIGPIPE).
        script = (APP.parent / ".github/scripts/integration-test.sh").read_text(encoding="utf-8")
        self.assertNotRegex(script, r"docker logs [^\n]*\| *grep -q")

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_only_values_off_the_trilium_default_are_exported(self):
        program = self.script.split("<<'EOF'\n", 1)[1].split("\nEOF\n", 1)[0]

        def exports(options):
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "options.json"
                path.write_text(json.dumps(options), encoding="utf-8")
                return subprocess.run(
                    ["node", "--input-type=module", "-", str(path)], input=program,
                    capture_output=True, text=True, check=True,
                ).stdout.splitlines()

        # Defaults leave Trilium's config.ini in charge.
        self.assertEqual(exports(self.config["options"]), [])
        changed = dict(self.config["options"], session_days=2, sql_console=True)
        self.assertEqual(exports(changed), [
            "export TRILIUM_SESSION_COOKIEMAXAGE='172800'",
            "export TRILIUM_SECURITY_SQL_CONSOLE_ENABLED='true'",
        ])


if __name__ == "__main__":
    unittest.main()
