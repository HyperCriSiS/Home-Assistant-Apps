"""Guards of the Trilium App options and their startup script."""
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


if __name__ == "__main__":
    unittest.main()
