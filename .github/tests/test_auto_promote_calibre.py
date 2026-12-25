"""Regression checks for the fail-closed Calibre AIO auto-promotion gates."""
import importlib.util
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

path = Path(__file__).resolve().parents[1] / "scripts" / "auto_promote_calibre.py"
spec = importlib.util.spec_from_file_location("auto_promote_calibre", path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

REPO = "x/y"
NOW = 1_800_000_000.0
APP = "Calibre AIO"
MANIFEST = {
    "cwa": {"repository": "crocodilestick/Calibre-Web-Automated", "version": "v4.0.8",
            "commit": "a" * 40, "sha256": "b" * 64},
    "shelfmark": {"repository": "calibrain/shelfmark", "version": "v1.5.1",
                  "commit": "c" * 40, "sha256": "d" * 64},
    "calibre": "9.1.0", "kepubify": "v4.0.4", "shelfmark_python": "3.14.7",
    "calibre_sha256": {"x86_64": "3" * 64, "arm64": "4" * 64},
    "kepubify_sha256": {"linux-64bit": "5" * 64, "linux-arm64": "6" * 64},
}
CONFIG = ('name: "Calibre AIO"\ndescription: "CWA v4.0.8 and Shelfmark v1.5.1 - '
          + mod.upstreams.DESCRIPTION + '"\nversion: "v2026.11.01"\nslug: "calibre-aio"\n')
NOTES = "# Changelog\n\n## v2026.11.01\n\n### Changed\n\n- Stable release.\n"
README = (mod.upstreams.badge("cwa", MANIFEST) + "\n" + mod.upstreams.badge("shelfmark", MANIFEST)
          + "\n\nIntro.\n")
NOTICE = ("# Third-party components\n\n## Calibre-Web Automated\n\n- Project: https://x/cwa\n"
          "- Version currently packaged: v4.0.8\n- License: GPL\n\n## Shelfmark\n\n- Project: https://x/sm\n"
          "- Version currently packaged: v1.5.1\n- License: MIT\n")


def files(manifest, config=CONFIG, notes=NOTES, readme=README, notice=NOTICE):
    return {
        f"{APP}/upstream.json": json.dumps(manifest, indent=2) + "\n",
        f"{APP}/build.yaml": mod.upstreams.render(manifest),
        f"{APP}/config.yaml": config,
        f"{APP}/CHANGELOG.md": notes,
        f"{APP}/README.md": readme,
        f"{APP}/NOTICE.md": notice,
    }


STABLE = files(MANIFEST)


def bumped(cwa="v4.0.10", shelfmark="v1.6.0", **overrides):
    manifest = json.loads(json.dumps(MANIFEST))
    manifest["cwa"].update(version=cwa, commit="e" * 40, sha256="f" * 64)
    manifest["shelfmark"].update(version=shelfmark, commit="1" * 40, sha256="2" * 64)
    generated = mod.upstreams.apply_versions(
        manifest, "v2026.11.09", {name: STABLE[f"{APP}/{name}"] for name in mod.upstreams.VERSIONED_FILES})
    result = files(manifest, generated["config.yaml"], generated["CHANGELOG.md"],
                   generated["README.md"], generated["NOTICE.md"])
    result.update(overrides)
    return result


class ContentTests(unittest.TestCase):
    def test_accepts_pure_pin_bumps(self):
        self.assertEqual(mod.check_content(STABLE, bumped()),
                         {"cwa": ("v4.0.8", "v4.0.10"), "shelfmark": ("v1.5.1", "v1.6.0")})
        self.assertEqual(mod.summary(mod.check_content(STABLE, bumped())),
                         "CWA to v4.0.10 and Shelfmark to v1.6.0")

    def test_rejects_any_other_change(self):
        cases = {
            f"{APP}/build.yaml": bumped()[f"{APP}/build.yaml"] + "  EXTRA: \"1\"\n",
            f"{APP}/config.yaml": bumped()[f"{APP}/config.yaml"] + "privileged: [SYS_ADMIN]\n",
        }
        for name, text in cases.items():
            with self.subTest(file=name), self.assertRaises(ValueError):
                mod.check_content(STABLE, bumped(**{name: text}))

    def test_rejects_other_manifest_changes_and_redirected_sources(self):
        for change in ({"calibre": "9.9.9"}, {"cwa": dict(MANIFEST["cwa"], repository="evil/cwa")}):
            manifest = dict(json.loads(bumped()[f"{APP}/upstream.json"]), **change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                mod.check_content(STABLE, bumped(**{f"{APP}/upstream.json": json.dumps(manifest)}))

    def test_rejects_changed_provenance_of_an_unchanged_version(self):
        manifest = json.loads(bumped(shelfmark="v1.5.1")[f"{APP}/upstream.json"])
        with self.assertRaisesRegex(ValueError, "provenance"):
            mod.check_content(STABLE, files(manifest, bumped()[f"{APP}/config.yaml"],
                                            bumped(shelfmark="v1.5.1")[f"{APP}/CHANGELOG.md"]))

    def test_rejects_changelog_edits(self):
        notes = bumped()[f"{APP}/CHANGELOG.md"]
        for text in (notes.replace("- Stable release.", "- Rewritten."),
                     notes.replace("v1.6.0.\n", "v1.6.0.\n- Also something manual.\n", 1)):
            with self.subTest(text=text[:60]), self.assertRaises(ValueError):
                mod.check_content(STABLE, bumped(**{f"{APP}/CHANGELOG.md": text}))

    def test_rejects_readme_and_notice_edits_beyond_the_versions(self):
        for name in ("README.md", "NOTICE.md"):
            text = bumped()[f"{APP}/{name}"] + "Extra line.\n"
            with self.subTest(file=name), self.assertRaisesRegex(ValueError, name):
                mod.check_content(STABLE, bumped(**{f"{APP}/{name}": text}))

    def test_next_version_is_today_or_a_same_day_suffix(self):
        self.assertEqual(mod.upstreams.next_version("v2026.11.01", "2026.11.09"), "v2026.11.09")
        self.assertEqual(mod.upstreams.next_version("v2026.11.09", "2026.11.09"), "v2026.11.09.1")
        self.assertEqual(mod.upstreams.next_version("v2026.11.09.1", "2026.11.09"), "v2026.11.09.2")
        # A legacy -N, which Home Assistant reads as a prerelease, converts to .N.
        self.assertEqual(mod.upstreams.next_version("v2026.11.09-2", "2026.11.09"), "v2026.11.09.3")
        self.assertEqual(mod.upstreams.next_version("v2026.11.08.4", "2026.11.09"), "v2026.11.09")
        self.assertEqual(mod.upstreams.next_version("1.2.32", "2026.11.09"), "v2026.11.09")
        self.assertGreater(mod.as_tuple("v2026.11.09-2"), mod.as_tuple("v2026.11.09"))
        self.assertGreater(mod.as_tuple("v2026.11.09.3"), mod.as_tuple("v2026.11.09-2"))

    def test_rejects_downgrade_and_unchanged_app_version(self):
        with self.assertRaises(ValueError):
            mod.check_content(bumped(), STABLE)
        same = bumped(**{f"{APP}/config.yaml": CONFIG})
        with self.assertRaisesRegex(ValueError, "App version"):
            mod.check_content(STABLE, same)

    def test_shelfmark_major_update_is_automatic(self):
        mod.check_content(STABLE, bumped(shelfmark="v2.0.0"))


class GateTests(unittest.TestCase):
    def run_gate(self, state, newest=NOW - 49 * 3600, changed=None, agent=None):
        with patch.object(mod, "git") as git, \
             patch.object(mod.shared, "check_history", return_value=newest), \
             patch.object(mod, "show", side_effect=lambda sha, name: (STABLE if sha == "m" else bumped())[name]), \
             patch.object(mod.shared, "latest_run", return_value=agent), \
             patch.object(mod.shared, "check_release") as release, \
             patch.object(mod, "api", return_value={}), \
             patch.object(mod, "ci_state", return_value=state):
            git.side_effect = lambda *a: {
                ("rev-parse", "origin/main"): "m", ("rev-parse", "origin/dev-calibre"): "d",
                ("diff", "--name-only", "m", "d"): "\n".join(changed or mod.ALLOWED_FILES),
            }.get(a, "")
            result = mod.gate(REPO, NOW)
            self.assertEqual(release.call_count, 2)
            return result

    def test_validation_is_mandatory(self):
        self.assertEqual(self.run_gate("missing")["action"], "validate")
        self.assertEqual(self.run_gate("running")["action"], "wait")
        with self.assertRaisesRegex(ValueError, "validation failed"):
            self.run_gate("failed")
        self.assertEqual(self.run_gate("success")["action"], "promote")

    def test_new_cwa_major_goes_to_the_release_agent(self):
        major = bumped(cwa="v5.0.0")
        with patch.object(mod, "git", side_effect=lambda *a: {
                ("rev-parse", "origin/main"): "m", ("rev-parse", "origin/dev-calibre"): "d",
                ("diff", "--name-only", "m", "d"): "\n".join(mod.ALLOWED_FILES)}.get(a, "")), \
             patch.object(mod.shared, "check_history", return_value=NOW - 49 * 3600), \
             patch.object(mod, "show", side_effect=lambda sha, name: (STABLE if sha == "m" else major)[name]), \
             patch.object(mod, "api", return_value=[]), \
             patch.object(mod.shared, "latest_run", side_effect=lambda r, w, p: (
                 self.run_at(4) if w == mod.WORKFLOW else None)):
            self.assertEqual(mod.gate(REPO, NOW)["action"], "review")

    def test_validated_update_needs_no_waiting_time(self):
        self.assertEqual(self.run_gate("success", newest=NOW - 60)["action"], "promote")

    def test_stopped_agent_is_not_asked_again_at_once(self):
        stopped = {"id": 9, "status": "completed", "conclusion": "failure",
                   "created_at": "2027-01-15T07:00:00Z"}
        jobs = {"jobs": [{"steps": [{"name": mod.shared.STOP_STEP, "conclusion": "failure"}]}]}
        with patch.object(mod.shared, "api", return_value=jobs), \
             self.assertRaisesRegex(mod.Skip, "less than a day"):
            self.run_gate("success", newest=NOW - 2 * 3600, agent=stopped)

    @staticmethod
    def run_at(hours_ago, status="completed", conclusion="success"):
        created = datetime.fromtimestamp(NOW - hours_ago * 3600, timezone.utc).isoformat()
        return {"id": 9, "status": status, "conclusion": conclusion, "created_at": created}

    def review(self, validation, agent=None, history=None, prs=()):
        """Manual work: other files changed, or a commit the history check rejects."""
        changed = [*mod.ALLOWED_FILES] if history else [*mod.ALLOWED_FILES, f"{APP}/Dockerfile"]
        runs = {"validate-calibre-aio.yml": validation, "repair-app-updates.yml": agent}
        with patch.object(mod, "git") as git, \
             patch.object(mod.shared, "check_history", side_effect=history), \
             patch.object(mod, "api", return_value=list(prs)), \
             patch.object(mod.shared, "api", return_value={"jobs": [{"steps": [
                 {"name": mod.shared.STOP_STEP, "conclusion": "failure"}]}]}), \
             patch.object(mod.shared, "latest_run", side_effect=lambda r, w, p: runs[w]):
            git.side_effect = lambda *a: {
                ("rev-parse", "origin/main"): "m", ("rev-parse", "origin/dev-calibre"): "d",
                ("diff", "--name-only", "m", "d"): "\n".join(changed),
            }.get(a, "")
            return mod.gate(REPO, NOW)

    def test_manual_work_goes_to_the_release_agent(self):
        ok = self.run_at(4)
        self.assertEqual(self.review(ok)["action"], "review")
        self.assertEqual(self.review(ok, history=mod.shared.Manual("x"))["action"], "review")
        self.assertEqual(self.review(None)["action"], "validate")
        self.assertEqual(self.review(self.run_at(4, "in_progress", None))["action"], "wait")
        # An agent run that stopped before this commit was validated does not count.
        self.assertEqual(self.review(ok, agent=self.run_at(5, conclusion="failure"))["action"],
                         "review")

    def test_manual_work_waits_for_soak_validation_and_a_stopped_agent(self):
        cases = (
            (self.run_at(4, conclusion="failure"), None, "failed"),
            (self.run_at(2.9), None, "3 hours"),
            (self.run_at(4), self.run_at(2, conclusion="failure"), "less than a day"),
        )
        for validation, agent, reason in cases:
            with self.subTest(reason=reason), self.assertRaisesRegex(mod.Skip, reason):
                self.review(validation, agent)

    def test_held_release_pr_stops_the_release_agent(self):
        held = {"head": {"ref": "dev-calibre", "sha": "d", "repo": {"full_name": REPO}},
                "draft": False, "labels": [{"name": "hold"}], "number": 7}
        with self.assertRaisesRegex(mod.Skip, "hold"):
            self.review(self.run_at(4), prs=[held])


class ReleasePrTests(unittest.TestCase):
    pr = {"head": {"ref": "dev-calibre", "sha": "d", "repo": {"full_name": REPO}},
          "draft": False, "labels": [], "number": 7}

    def test_hold_and_stale_heads_are_never_merged(self):
        cases = ({"labels": [{"name": "hold"}]}, {"draft": True},
                 {"head": {"ref": "dev-calibre", "sha": "old", "repo": {"full_name": REPO}}})
        for change in cases:
            with self.subTest(change=change), \
                 patch.object(mod, "api", return_value=[{**self.pr, **change}]), \
                 self.assertRaises(mod.Skip):
                mod.release_pr(REPO, "d")

    def test_existing_release_pr_is_reused(self):
        with patch.object(mod, "api", return_value=[self.pr]):
            self.assertEqual(mod.release_pr(REPO, "d")["number"], 7)


class UpdaterContractTests(unittest.TestCase):
    def test_gate_accepts_the_updater_title(self):
        title = "chore(calibre-aio): update CWA to v4.0.10 and Shelfmark to v1.6.0"
        self.assertTrue(any(pattern.fullmatch(title) for pattern in mod.UPDATE_TITLES))


if __name__ == "__main__":
    unittest.main()
