"""The promote.yml step that creates and refreshes release/mcphub-candidate."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CANDIDATE = "release/mcphub-candidate"
GENERATE = "python3 .github/scripts/generate-mcphub-changelog.py stable"
REMOTE = "https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}.git"


def step_script():
    workflow = yaml.safe_load((ROOT / ".github/workflows/promote.yml").read_text(encoding="utf-8"))
    return next(step["run"] for step in workflow["jobs"]["promote-mcphub"]["steps"]
                if step.get("name", "").startswith("Draft the consolidated stable changelog"))


class CandidateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.origin, self.work = Path(tmp.name, "origin.git"), Path(tmp.name, "work")
        self.work.mkdir()
        subprocess.run(["git", "init", "-q", "--bare", str(self.origin)], check=True)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "t")
        self.git("config", "user.email", "max@example.com")
        self.git("config", "commit.gpgsign", "false")
        self.git("remote", "add", "origin", str(self.origin))
        self.commit("stable")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "-c", "dev-mcphub")
        self.dev("update 1")

    def git(self, *arguments):
        return subprocess.run(["git", *arguments], cwd=self.work, check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(self, text):
        path = self.work / "MCPHub/CHANGELOG.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8", newline="\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", text)

    def dev(self, text):
        self.git("switch", "-q", "dev-mcphub")
        self.commit(text)
        self.git("push", "-q", "origin", "dev-mcphub")

    def promote(self):
        script = step_script()
        self.assertIn(GENERATE, script)
        self.assertIn(REMOTE, script)
        script = script.replace(GENERATE, "echo drafted >> MCPHub/CHANGELOG.md")
        script = script.replace(REMOTE, self.origin.as_posix())
        self.git("switch", "-q", "dev-mcphub")
        subprocess.run([shutil.which("bash"), "-e", "-c", script], cwd=self.work, check=True,
                       capture_output=True, env={**os.environ, "GH_TOKEN": "t", "GITHUB_REPOSITORY": "o/r"})
        return self.head()

    def head(self):
        return self.git("ls-remote", "origin", f"refs/heads/{CANDIDATE}").split("\t")[0]

    def changelog(self, commit):
        return self.git("show", f"{commit}:MCPHub/CHANGELOG.md")

    def test_creates_the_candidate(self):
        self.assertEqual(self.changelog(self.promote()), "update 1\ndrafted")

    def test_refreshes_an_outdated_candidate(self):
        first = self.promote()
        self.dev("update 2")
        second = self.promote()
        self.assertNotEqual(first, second)
        self.assertEqual(self.changelog(second), "update 2\ndrafted")

    def test_keeps_an_edited_candidate_that_contains_dev(self):
        self.promote()
        self.git("switch", "-q", CANDIDATE)
        self.commit("edited by hand")
        self.git("push", "-q", "origin", CANDIDATE)
        edited = self.head()
        self.assertEqual(self.promote(), edited)


if __name__ == "__main__":
    unittest.main()
