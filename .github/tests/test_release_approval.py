"""The owner approval that release_approval.py demands before manual work reaches main."""
import importlib.util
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


class StartValidationTests(unittest.TestCase):
    def started(self, *events):
        held = {"head": {"ref": "release/mcphub-candidate", "sha": "abc"}}
        runs = {"workflow_runs": [{"event": event} for event in events]}
        with unittest.mock.patch.object(mod, "api", return_value=runs) as api, \
                unittest.mock.patch.object(mod, "gh") as gh:
            mod.start_validation("o/r", "mcphub", held)
        self.assertIn("validate-mcphub.yml/runs?head_sha=abc", api.call_args.args[0])
        return [call.args for call in gh.call_args_list]

    def test_an_unvalidated_head_is_validated_on_the_release_branch(self):
        self.assertEqual(self.started(), [("workflow", "run", "validate-mcphub.yml", "--repo", "o/r",
                                           "--ref", "release/mcphub-candidate")])

    def test_a_pull_request_run_that_waits_for_approval_does_not_count(self):
        self.assertEqual(len(self.started("pull_request")), 1)

    def test_a_validated_head_is_not_validated_again(self):
        self.assertEqual(self.started("workflow_dispatch"), [])
        self.assertEqual(self.started("push", "pull_request"), [])


class MainTests(unittest.TestCase):
    def test_a_failed_validation_start_still_prints_hold(self):
        held = {"number": 7, "labels": [{"name": "hold"}],
                "head": {"ref": "dev-mcphub", "sha": "abc", "repo": {"full_name": "o/r"}}}
        def gh(*arguments):
            if arguments[0] == "workflow":
                raise subprocess.CalledProcessError(1, "gh")
            return "[[]]" if arguments[0] == "api" else ""
        saved = (mod.gh, mod.api, mod.newest_manual_commit, mod.last_released_head)
        mod.gh = gh
        mod.api = lambda endpoint: {"workflow_runs": []} if "/runs?" in endpoint else [held]
        mod.newest_manual_commit = lambda app, released=None: NEWEST
        mod.last_released_head = lambda repository, head: None
        try:
            with unittest.mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "o/r",
                                                       "GITHUB_REPOSITORY_OWNER": OWNER}), \
                    unittest.mock.patch.object(mod.sys, "argv", ["x", "mcphub"]), \
                    unittest.mock.patch.dict(mod.RELEASE_HEADS, {"mcphub": "dev-mcphub"}), \
                    unittest.mock.patch("builtins.print") as printed:
                mod.main()
        finally:
            mod.gh, mod.api, mod.newest_manual_commit, mod.last_released_head = saved
        self.assertEqual(printed.call_args_list[-1].args, ("hold",))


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


if __name__ == "__main__":
    unittest.main()
