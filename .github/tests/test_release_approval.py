"""The owner approval that release_approval.py demands before manual work reaches main."""
import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
import unittest.mock
from pathlib import Path

path = Path(__file__).resolve().parents[1] / "scripts" / "release_approval.py"
spec = importlib.util.spec_from_file_location("release_approval", path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

OWNER = "owner"
NEWEST = 1_800_000_000.0  # 2027-01-15T08:00:00Z
BEFORE, AFTER = "2027-01-15T07:00:00Z", "2027-01-15T09:00:00Z"


def pr(*labels):
    return {"number": 7, "labels": [{"name": name} for name in labels]}


def unlabeled(when, actor=OWNER, label="hold"):
    return {"event": "unlabeled", "created_at": when, "label": {"name": label}, "actor": {"login": actor}}


class DecideTests(unittest.TestCase):
    def test_bot_only_work_needs_no_approval(self):
        self.assertEqual(mod.decide(None, None, [], OWNER), "release")
        self.assertEqual(mod.decide(None, pr("hold"), [], OWNER), "release")

    def test_manual_work_without_release_pr_is_prepared_with_hold(self):
        self.assertEqual(mod.decide(NEWEST, None, [], OWNER), "prepare")

    def test_an_existing_release_pr_without_approval_waits(self):
        # A release PR opened before this check existed has no hold and no approval.
        self.assertEqual(mod.decide(NEWEST, pr(), [], OWNER), "hold")
        self.assertEqual(mod.decide(NEWEST, pr("hold"), [], OWNER), "hold")

    def test_owner_removing_hold_after_the_newest_manual_commit_approves(self):
        self.assertEqual(mod.decide(NEWEST, pr(), [unlabeled(AFTER)], OWNER), "release")

    def test_a_manual_commit_after_the_approval_needs_a_new_one(self):
        self.assertEqual(mod.decide(NEWEST, pr(), [unlabeled(BEFORE)], OWNER), "hold")
        self.assertEqual(mod.decide(NEWEST, pr(), [unlabeled(BEFORE), unlabeled(AFTER)], OWNER),
                         "release")

    def test_only_the_owner_approves(self):
        self.assertEqual(mod.decide(NEWEST, pr(), [unlabeled(AFTER, actor="github-actions[bot]")], OWNER),
                         "hold")
        self.assertEqual(mod.decide(NEWEST, pr(), [unlabeled(AFTER, label="wip")], OWNER), "hold")

    def test_hold_set_again_after_the_approval_still_holds(self):
        self.assertEqual(mod.decide(NEWEST, pr("hold"), [unlabeled(AFTER)], OWNER), "hold")


class ManualCommitTests(unittest.TestCase):
    """A throw-away repository that is its own origin."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cwd = os.getcwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, self.cwd)
        self.git("init", "-q", "-b", "main")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "user.name", "Max")
        self.git("config", "user.email", "user@example.com")
        self.git("remote", "add", "origin", self.tmp.name)
        self.write("README.md", "stable\n")
        self.commit("stable", bot=False, when=1_700_000_000)
        self.git("switch", "-q", "-c", "dev-trilium")

    def git(self, *arguments, env=None):
        return subprocess.run(["git", *arguments], check=True, capture_output=True, text=True,
                              env={**os.environ, **(env or {})}).stdout.strip()

    def write(self, name, text):
        Path(name).write_text(text, encoding="utf-8", newline="\n")

    def commit(self, message, bot, when):
        name, email = ("github-actions[bot]", mod.BOT_EMAIL) if bot else ("Max", "max@example.com")
        date = f"@{when} +0000"
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message, env={
            "GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email, "GIT_AUTHOR_DATE": date,
            "GIT_COMMITTER_NAME": "GitHub", "GIT_COMMITTER_EMAIL": "noreply@github.com",
            "GIT_COMMITTER_DATE": date})

    def test_bot_updates_alone_need_no_approval(self):
        self.write("version", "1\n")
        self.commit("chore: update Trilium (#1)", bot=True, when=1_700_000_100)
        self.assertIsNone(mod.newest_manual_commit("trilium"))

    def test_newest_manual_commit_counts_not_later_bot_updates(self):
        self.write("feature", "manual\n")
        self.commit("feat(trilium): manual change (#2)", bot=False, when=1_700_000_200)
        self.write("version", "2\n")
        self.commit("chore: update Trilium (#3)", bot=True, when=1_700_000_300)
        self.assertEqual(mod.newest_manual_commit("trilium"), 1_700_000_200)

    def test_a_new_cwa_major_needs_approval_even_from_the_bot(self):
        def pin(version, when):
            Path("Calibre AIO").mkdir(exist_ok=True)
            self.write("Calibre AIO/upstream.json", json.dumps({"cwa": {"version": version}}))
            self.commit(f"chore(calibre-aio): update CWA to {version}", bot=True, when=when)
        self.git("switch", "-q", "main")
        pin("v4.0.8", 1_700_000_050)
        self.git("switch", "-q", "-c", "dev-calibre")
        pin("v4.0.9", 1_700_000_100)
        self.assertIsNone(mod.newest_manual_commit("calibre"))
        pin("v5.0.0", 1_700_000_200)
        pin("v5.0.1", 1_700_000_300)
        self.assertEqual(mod.newest_manual_commit("calibre"), 1_700_000_200)

    def test_a_bot_update_before_the_main_sync_does_not_bring_back_released_work(self):
        self.write("feature", "manual\n")
        self.commit("feat(trilium): manual change (#2)", bot=False, when=1_700_000_200)
        released_head = self.git("rev-parse", "HEAD")
        released = self.git("rev-parse", "HEAD^{tree}")
        self.git("switch", "-q", "main")
        self.git("read-tree", "-u", "--reset", released)
        self.commit("release(trilium): manual release (#4)", bot=True, when=1_700_000_300)
        self.git("switch", "-q", "dev-trilium")
        self.write("version", "3\n")
        self.commit("chore: update Trilium (#5)", bot=True, when=1_700_000_400)
        # This sync is not "clean" (its tree differs from main), so the
        # baseline stays before the released manual commit.
        self.git("merge", "-q", "--no-ff", "-m",
                 "Merge remote-tracking branch 'origin/main' into dev-trilium", "main")
        self.assertEqual(mod.newest_manual_commit("trilium"), 1_700_000_200)
        self.assertIsNone(mod.newest_manual_commit("trilium", released_head))

    def test_manual_work_released_before_is_not_counted_again(self):
        self.write("feature", "manual\n")
        self.commit("feat(trilium): manual change (#2)", bot=False, when=1_700_000_200)
        released = self.git("rev-parse", "HEAD^{tree}")
        self.git("switch", "-q", "main")
        self.git("read-tree", "-u", "--reset", released)
        self.commit("release(trilium): manual release (#4)", bot=True, when=1_700_000_300)
        self.git("switch", "-q", "dev-trilium")
        self.git("merge", "-q", "--no-ff", "-m",
                 "Merge remote-tracking branch 'origin/main' into dev-trilium", "main")
        self.write("version", "3\n")
        self.commit("chore: update Trilium (#5)", bot=True, when=1_700_000_400)
        self.assertIsNone(mod.newest_manual_commit("trilium"))

    def decision(self, head, labels=()):
        """main() for a release PR with this head, approved after every commit."""
        release_pr = {**pr(*labels), "head": {"ref": "release/mcphub-candidate", "sha": head,
                                             "repo": {"full_name": "o/r"}}}
        approval = [[unlabeled("2027-01-15T09:00:00Z")]]
        self.git("update-ref", "refs/heads/dev-mcphub", "dev-trilium")
        env = {"GITHUB_REPOSITORY": "o/r", "GITHUB_REPOSITORY_OWNER": OWNER}
        patch = unittest.mock.patch
        with patch.dict(os.environ, env), patch.object(mod.sys, "argv", ["x", "mcphub"]), \
                patch.object(mod, "api", lambda endpoint: [release_pr] if "state=open" in endpoint else []), \
                patch.object(mod, "gh", return_value=json.dumps(approval)) as gh, \
                patch("builtins.print") as printed:
            mod.main()
        labelled = any(call.args[:2] == ("pr", "edit") for call in gh.call_args_list)
        self.assertEqual(printed.call_count, 1)
        return printed.call_args.args[0], labelled

    def test_an_approval_never_covers_manual_work_missing_from_the_pr(self):
        self.write("feature", "seen\n")
        self.commit("feat: seen (#2)", bot=False, when=1_700_000_200)
        head = self.git("rev-parse", "HEAD")
        self.assertEqual(self.decision(head), ("release", False))
        self.write("version", "2\n")
        self.commit("chore: bot update (#3)", bot=True, when=1_700_000_300)
        self.assertEqual(self.decision(head), ("release", False))
        self.write("feature", "unseen\n")
        self.commit("feat: unseen (#4)", bot=False, when=1_700_000_400)
        self.assertEqual(self.decision(head), ("prepare", True))
        self.assertEqual(self.decision(head, ["hold"]), ("prepare", False))
        self.assertEqual(self.decision(self.git("rev-parse", "HEAD")), ("release", False))


if __name__ == "__main__":
    unittest.main()
