"""Guards of the Dependabot configuration."""
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


class DependabotTests(unittest.TestCase):
    def test_package_updates_stay_outside_the_github_folder(self):
        # Dependabot may write under .github/ only for GitHub Actions; any other
        # ecosystem there fails every run with HTTP 400 and never opens a PR.
        config = yaml.safe_load((ROOT / ".github/dependabot.yml").read_text(encoding="utf-8"))
        for update in config["updates"]:
            directory = update["directory"]
            if update["package-ecosystem"] != "github-actions":
                self.assertFalse(directory.strip("/").startswith(".github"), directory)
                self.assertTrue((ROOT / directory.strip("/")).is_dir(), directory)


if __name__ == "__main__":
    unittest.main()
