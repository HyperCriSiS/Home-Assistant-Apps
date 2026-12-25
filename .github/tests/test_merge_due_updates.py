"""Regression checks for the immediate development merge of bot update PRs."""
import importlib.util
import os
import subprocess
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
path = ROOT / ".github" / "scripts" / "merge_due_updates.py"
spec = importlib.util.spec_from_file_location("merge_due_updates", path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
fixture = importlib.util.spec_from_file_location("inbox_zero_fixture", Path(__file__).with_name("test_update_inbox_zero.py"))
inbox_zero_fixture = importlib.util.module_from_spec(fixture)
fixture.loader.exec_module(inbox_zero_fixture)
fixture = importlib.util.spec_from_file_location(
    "proton_bridge_fixture", Path(__file__).with_name("test_update_proton_bridge.py"))
proton_bridge_fixture = importlib.util.module_from_spec(fixture)
fixture.loader.exec_module(proton_bridge_fixture)

REPO = "x/y"
HOUR = 3600


def pr(branch, base, **overrides):
    data = {
        "number": 5, "state": "open", "draft": False, "labels": [],
        "user": {"login": mod.BOT}, "created_at": "2026-10-24T04:20:00Z",
        "base": {"ref": base},
        "head": {"ref": branch, "sha": "a" * 40, "repo": {"full_name": REPO}},
    }
    data.update(overrides)
    return data


class HoldTests(unittest.TestCase):
    def test_hold_requests_the_repair_agent(self):
        calls = []
        original = mod.gh
        mod.gh = lambda *arguments: calls.append(arguments) or ""
        try:
            mod.hold(REPO, 5, "validation failed")
        finally:
            mod.gh = original
        self.assertIn(("workflow", "run", "repair-app-updates.yml", "--repo", REPO, "--ref", "main"), calls)

    def test_failed_repair_dispatch_does_not_stop_the_run(self):
        def gh(*arguments):
            if arguments[:2] == ("workflow", "run"):
                raise subprocess.CalledProcessError(1, "gh", stderr="boom")
            return ""
        original = mod.gh
        mod.gh = gh
        try:
            mod.hold(REPO, 5, "validation failed")
        finally:
            mod.gh = original


class ValidationStateTests(unittest.TestCase):
    def state(self, status, jobs):
        run = {"id": 9, "head_sha": "a" * 40, "head_branch": "b", "actor": {"login": mod.BOT},
               "head_repository": {"full_name": REPO}, "status": status,
               "conclusion": "success" if status == "completed" else None, "created_at": "x"}
        original = mod.api
        mod.api = lambda endpoint: {"jobs": jobs} if "/jobs" in endpoint else {"workflow_runs": [run]}
        try:
            return mod.validation_state(REPO, mod.KINDS[0], "b", "a" * 40)
        finally:
            mod.api = original

    def job(self, name, status="completed", conclusion="success"):
        return {"name": name, "status": status, "conclusion": conclusion}

    def test_run_waiting_only_on_request_merge_counts(self):
        jobs = [self.job("validate"), self.job("publish", conclusion="skipped"),
                self.job("request-merge", "in_progress", None)]
        self.assertEqual(self.state("in_progress", jobs), "success")

    def test_failed_job_before_request_merge_fails(self):
        jobs = [self.job("validate", conclusion="failure"), self.job("request-merge", "in_progress", None)]
        self.assertEqual(self.state("in_progress", jobs), "failed")

    def test_run_without_request_merge_job_yet_is_running(self):
        self.assertEqual(self.state("in_progress", [self.job("validate", "in_progress", None)]), "running")
        self.assertEqual(self.state("in_progress", [self.job("pin")]), "running")

    def test_pending_request_merge_is_running(self):
        jobs = [self.job("pin"), self.job("request-merge", "pending", None)]
        self.assertEqual(self.state("in_progress", jobs), "running")

    def test_request_merge_cannot_fail_the_run(self):
        for name in ("validate-mcphub", "validate", "validate-calibre-aio", "validate-inbox-zero",
                     "validate-proton-bridge"):
            text = (ROOT / ".github" / "workflows" / f"{name}.yml").read_text(encoding="utf-8")
            job = text.split("\n  request-merge:\n", 1)[1]
            self.assertIn("\n    continue-on-error: true\n", job, name)


class ClassifyTests(unittest.TestCase):
    def test_known_update_branches(self):
        cases = {
            ("automation/mcphub-1.1.10", "dev-mcphub"): ("mcphub-upstream", "1.1.10"),
            ("automation/mcphub-tunnel-clients-v0_0_17", "dev-mcphub"): ("mcphub-tunnel", "v0.0.17"),
            ("automation/trilium-v0.106.1", "dev-trilium"): ("trilium", "v0.106.1"),
            ("automation/calibre-aio-cwa-v4.0.8-shelfmark-v1.5.1", "dev-calibre"):
                ("calibre", "v4.0.8 v1.5.1"),
            (f"automation/inbox-zero-v2.30.0-{'b' * 40}", "dev-inbox-zero"):
                ("inbox-zero", f"v2.30.0 {'b' * 40}"),
            ("automation/proton-bridge-v3.28.0", "dev-proton-bridge"): ("proton-bridge", "v3.28.0"),
        }
        for (branch, base), expected in cases.items():
            with self.subTest(branch=branch):
                kind, version = mod.classify(pr(branch, base), REPO)
                self.assertEqual((kind.name, version), expected)

    def test_everything_else_is_ignored(self):
        cases = [
            pr("automation/trilium-v0.106.1", "main"),
            pr("automation/trilium-v0.106.1", "dev-mcphub"),
            pr("automation/trilium-v0.107.0-beta", "dev-trilium"),
            pr("feature/x", "dev-trilium"),
            pr("automation/calibre-aio-cwa-v4.0.8-shelfmark-v1.5.1", "main"),
            pr("automation/calibre-aio-cwa-v4.0.8-shelfmark-v1.5.1-rc1", "dev-calibre"),
            pr("automation/trilium-v0.106.1", "dev-trilium", user={"login": "someone"}),
            pr(f"automation/inbox-zero-v2.30.0-{'b' * 40}", "main"),
            pr("automation/inbox-zero-v2.30.0-bbbbbbb", "dev-inbox-zero"),
            pr(f"automation/inbox-zero-{'b' * 40}", "dev-inbox-zero"),
            pr("automation/proton-bridge-v3.28.0", "main"),
            pr("automation/proton-bridge-3.28.0", "dev-proton-bridge"),
            pr("automation/proton-bridge-v3.28.0-rc1", "dev-proton-bridge"),
            pr("automation/trilium-v0.106.1", "dev-trilium",
               head={"ref": "automation/trilium-v0.106.1", "sha": "a" * 40,
                     "repo": {"full_name": "fork/y"}}),
        ]
        for item in cases:
            with self.subTest(pr=item["head"]["ref"]):
                self.assertIsNone(mod.classify(item, REPO))

    def test_identity_requires_expected_title(self):
        kind, version = mod.classify(pr("automation/trilium-v0.106.1", "dev-trilium"), REPO)
        good = pr("automation/trilium-v0.106.1", "dev-trilium", title="chore: update Trilium to v0.106.1")
        mod.check_identity(good, kind, version)
        for change in ({"title": "chore: update Trilium to v9.9.9"}, {"draft": True}):
            with self.subTest(change=change), self.assertRaises(mod.Hold):
                mod.check_identity({**good, **change}, kind, version)


    def test_calibre_identity_names_both_upstreams(self):
        branch = "automation/calibre-aio-cwa-v4.0.8-shelfmark-v1.5.1"
        kind, version = mod.classify(pr(branch, "dev-calibre"), REPO)
        good = pr(branch, "dev-calibre",
                  title="chore(calibre-aio): update CWA to v4.0.8 and Shelfmark to v1.5.1")
        mod.check_identity(good, kind, version)
        with self.assertRaises(mod.Hold):
            mod.check_identity({**good, "title": "chore(calibre-aio): update pinned upstream sources"},
                               kind, version)
    def test_inbox_zero_identity_names_commit_and_base(self):
        branch = f"automation/inbox-zero-v2.30.0-{'b' * 40}"
        kind, version = mod.classify(pr(branch, "dev-inbox-zero"), REPO)
        good = pr(branch, "dev-inbox-zero", title="chore(inbox-zero): update to bbbbbbb (v2.30.0)")
        mod.check_identity(good, kind, version)
        with self.assertRaises(mod.Hold):
            mod.check_identity({**good, "title": "chore(inbox-zero): update to ccccccc (v2.30.0)"}, kind, version)


class DecisionTests(unittest.TestCase):
    def test_validated_update_merges_at_once(self):
        self.assertEqual(mod.decide(behind=False, tree_matches=True, ci="success", age=0), "merge")

    def test_fail_closed(self):
        self.assertEqual(mod.decide(behind=False, tree_matches=False, ci="success", age=99 * HOUR), "hold")
        self.assertEqual(mod.decide(behind=False, tree_matches=True, ci="failed", age=99 * HOUR), "hold")
        self.assertEqual(mod.decide(behind=False, tree_matches=True, ci="missing", age=99 * HOUR), "validate")
        self.assertEqual(mod.decide(behind=False, tree_matches=True, ci="running", age=99 * HOUR), "wait")
        self.assertEqual(mod.decide(behind=True, tree_matches=False, ci="success", age=99 * HOUR), "refresh")

    def test_pr_date_is_utc(self):
        self.assertEqual(mod.pr_date({"created_at": "2026-10-24T23:59:00Z"}), date(2026, 10, 24))


class GenerateTests(unittest.TestCase):
    """Regenerates real update content in a throw-away repository."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cwd = os.getcwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, self.cwd)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "t")
        self.git("config", "user.email", "t@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        for name in {*mod.trilium.UPDATE_FILES, *mod.tunnel.ALLOWED_FILES, *mod.MCPHUB_UPSTREAM_FILES}:
            target = Path(name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text((ROOT / name).read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
        # main carries the Inbox Zero automation before the App folder exists.
        for name, text in {**inbox_zero_fixture.FILES, **proton_bridge_fixture.FILES}.items():
            Path(name).parent.mkdir(parents=True, exist_ok=True)
            Path(name).write_text(text, encoding="utf-8", newline="\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "base")
        self.base = self.git("rev-parse", "HEAD")

    def git(self, *arguments):
        return subprocess.run(["git", *arguments], check=True, capture_output=True,
                              text=True).stdout.strip()

    def generate(self, kind_name, version):
        kind = next(kind for kind in mod.KINDS if kind.name == kind_name)
        worktree = str(Path(self.tmp.name, f"wt-{kind_name}"))
        try:
            return kind, mod.generate(kind, version, date(2026, 10, 24), self.base, worktree)
        finally:
            subprocess.run(["git", "worktree", "remove", "--force", worktree], capture_output=True)

    def test_trilium_update_is_deterministic(self):
        kind, first = self.generate("trilium", "v999.0.0")
        _, second = self.generate("trilium", "v999.0.0")
        self.assertEqual(self.git("rev-parse", f"{first}^{{tree}}"), self.git("rev-parse", f"{second}^{{tree}}"))
        changed = set(self.git("diff", "--name-only", self.base, first).splitlines())
        self.assertEqual(changed, set(kind.files))
        self.assertEqual(self.git("log", "-1", "--format=%s", first), "chore: update Trilium to v999.0.0")

    def test_tunnel_update_touches_only_its_files(self):
        kind, commit = self.generate("mcphub-tunnel", "v99.0.0")
        changed = set(self.git("diff", "--name-only", self.base, commit).splitlines())
        self.assertEqual(changed, set(kind.files))

    def test_mcphub_upstream_update_uses_trusted_updater(self):
        kind, commit = self.generate("mcphub-upstream", "99.0.0")
        changed = set(self.git("diff", "--name-only", self.base, commit).splitlines())
        self.assertEqual(changed, set(kind.files))
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_inbox_zero_update_is_deterministic(self):
        version = f"v2.31.0 {inbox_zero_fixture.NEW}"
        kind, first = self.generate("inbox-zero", version)
        _, second = self.generate("inbox-zero", version)
        self.assertEqual(self.git("rev-parse", f"{first}^{{tree}}"), self.git("rev-parse", f"{second}^{{tree}}"))
        changed = set(self.git("diff", "--name-only", self.base, first).splitlines())
        self.assertEqual(changed, set(kind.files))
        self.assertEqual(self.git("log", "-1", "--format=%s", first),
                         "chore(inbox-zero): update to bbbbbbb (v2.31.0)")
        with self.assertRaises(mod.Hold):
            self.generate("inbox-zero", f"v2.30.0 {inbox_zero_fixture.OLD}")

    def test_proton_bridge_update_resolves_the_release_again(self):
        resolved = []
        original = mod.proton_bridge.resolve
        mod.proton_bridge.resolve = lambda version: resolved.append(version) or (
            proton_bridge_fixture.NEW_COMMIT, proton_bridge_fixture.NEW_SHA)
        self.addCleanup(setattr, mod.proton_bridge, "resolve", original)
        kind, first = self.generate("proton-bridge", "v3.28.0")
        _, second = self.generate("proton-bridge", "v3.28.0")
        self.assertEqual(resolved, ["3.28.0", "3.28.0"])
        self.assertEqual(self.git("rev-parse", f"{first}^{{tree}}"), self.git("rev-parse", f"{second}^{{tree}}"))
        changed = set(self.git("diff", "--name-only", self.base, first).splitlines())
        self.assertEqual(changed, set(kind.files))
        self.assertEqual(self.git("log", "-1", "--format=%s", first), "chore: update Proton Mail Bridge to v3.28.0")
        with self.assertRaises(mod.Hold):
            self.generate("proton-bridge", "v3.27.2")

    def test_update_already_on_base_is_held(self):
        current = mod.trilium.pinned_upstream(Path(mod.trilium.UPDATE_FILES[0]).read_text(encoding="utf-8"))
        with self.assertRaises(mod.Hold):
            self.generate("trilium", current)


if __name__ == "__main__":
    unittest.main()
