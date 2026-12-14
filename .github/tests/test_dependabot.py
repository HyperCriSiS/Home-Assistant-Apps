"""Guards of the Dependabot configuration."""
import subprocess
import unittest
from pathlib import Path

import yaml

CONFIG = Path(__file__).resolve().parents[1] / "dependabot.yml"


class DependabotTests(unittest.TestCase):
    def test_every_update_branch_name_is_a_valid_git_ref(self):
        # Dependabot joins the parts with the separator; a path part that starts
        # with a dot (".github") makes the ref invalid and the pull request fails.
        for update in yaml.safe_load(CONFIG.read_text(encoding="utf-8"))["updates"]:
            separator = update.get("pull-request-branch-name", {}).get("separator", "/")
            directory = update["directory"].strip("/").replace(" ", "-").replace("/", separator)
            parts = ["dependabot", update["package-ecosystem"], update.get("target-branch", ""),
                     directory, "package-1.0.0"]
            ref = "refs/heads/" + separator.join(part for part in parts if part)
            result = subprocess.run(["git", "check-ref-format", ref], check=False)
            self.assertEqual(result.returncode, 0, ref)


if __name__ == "__main__":
    unittest.main()
