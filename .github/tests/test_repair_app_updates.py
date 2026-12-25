"""Guards of the repair workflow and the per-App promotion queues."""
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github/workflows"


class RepairWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.text = (WORKFLOWS / "repair-app-updates.yml").read_text()
        self.workflow = yaml.safe_load(self.text)

    def test_only_first_failures_of_this_repository_outside_pull_requests(self):
        condition = self.workflow["jobs"]["find"]["if"]
        for guard in ("workflow_run.event != 'pull_request'",
                      "head_repository.full_name == github.repository",
                      "run_attempt == 1"):
            self.assertIn(guard, condition)

    def test_a_hold_set_by_a_person_is_left_alone(self):
        self.assertIn('[[ "${setter}" == "github-actions[bot]" ]] || continue', self.text)

    def test_own_queue_so_merge_due_updates_is_never_dropped(self):
        merge_due = yaml.safe_load((WORKFLOWS / "merge-due-updates.yml").read_text())
        self.assertNotEqual(self.workflow["concurrency"]["group"], merge_due["concurrency"]["group"])

    def test_release_requests_compare_trees_not_the_merge_base(self):
        self.assertIn(".commit.tree.sha", self.text)
        self.assertNotIn("--jq '.files | length'", self.text)

    def test_half_done_releases_cover_only_bot_commits(self):
        self.assertIn('all(\$own[]; .author.login == \\"github-actions[bot]\\")', self.text)

    def test_release_merge_requires_images_validation_and_haos(self):
        for needed in ("docker manifest inspect", "haos-qemu-mcphub.yml", "--match-head-commit",
                       "validate-mcphub.yml"):
            self.assertIn(needed, self.text)

    def test_release_notes_are_read_for_every_upstream_version(self):
        self.assertIn("For every upstream version in the release, also read its release", self.text)
        self.assertIn("new storage paths", self.text)
        self.assertNotIn("For a major upstream version", self.text)

    def test_half_done_releases_need_the_same_approval(self):
        find = self.workflow["jobs"]["find"]["steps"][-1]["run"]
        self.assertRegex(find, r'"\$\{pending\}" == yes &&\s+'
                               r'"\$\(python3 \.github/scripts/release_approval\.py "\$\{app\}"\)" == release')

    def test_agent_never_adopts_a_new_cwa_major(self):
        self.assertIn("Never adopt a new CWA major version", self.text)

    def test_manual_work_waits_for_the_owner(self):
        # The workflow, not the agent, decides whether a release may be merged.
        find = self.workflow["jobs"]["find"]["steps"][-1]["run"]
        self.assertIn('approval="$(python3 .github/scripts/release_approval.py "${RELEASE_APP}")"', find)
        self.assertRegex(find, r'release\)\s+report\+="Release due:')
        self.assertRegex(find, r'prepare\)\s+report\+="Release prepare:')
        self.assertIn("hold) echo", find)
        self.assertIn("exit 1 ;;", find)
        for needed in ("--add-label hold", "The owner approves by removing",
                       "python3 .github/scripts/release_approval.py <app> prints release",
                       "never remove hold from a release PR to main"):
            self.assertIn(needed, self.text)

    def test_listed_workflows_exist(self):
        names = {yaml.safe_load(path.read_text())["name"] for path in WORKFLOWS.glob("*.yml")}
        self.assertLessEqual(set(self.workflow[True]["workflow_run"]["workflows"]), names)

    def test_due_releases_go_to_the_release_agent(self):
        for app in ("mcphub", "trilium", "calibre"):
            text = (WORKFLOWS / f"auto-promote-{app}.yml").read_text()
            self.assertIn(f"repair-app-updates.yml --repo \"$GITHUB_REPOSITORY\" --ref main -f app={app}", text)
            # The built-in merge only runs while the agent is switched off.
            gated = [line for line in text.splitlines() if "== 'promote'" in line]
            self.assertTrue(gated)
            self.assertTrue(all("vars.APP_REPAIR" in line for line in gated))
        self.assertIn('report+="Release due: ${RELEASE_APP}', self.text)

    def test_validated_updates_start_their_release_gate(self):
        for name, branch, app in (("validate", "dev-trilium", "trilium"),
                                  ("validate-mcphub", "dev-mcphub", "mcphub"),
                                  ("validate-calibre-aio", "dev-calibre", "calibre"),
                                  ("validate-proton-bridge", "dev-proton-bridge", "proton-bridge"),
                                  ("haos-qemu-mcphub", None, "mcphub")):
            jobs = yaml.safe_load((WORKFLOWS / f"{name}.yml").read_text())["jobs"]
            job = jobs["request-release"]
            with self.subTest(name=name):
                self.assertNotIn("name", job)  # the gates find the job by its id
                self.assertIn(f"gh workflow run auto-promote-{app}.yml", job["steps"][0]["run"])
                self.assertTrue(job["continue-on-error"])
                self.assertEqual(job["permissions"]["actions"], "write")
                if branch:
                    self.assertIn(f"github.ref_name == '{branch}'", job["if"])
                    self.assertNotIn("cancelled()", job["if"])  # only after a green validation
        # Inbox Zero follows single commits and keeps its waiting time.
        self.assertNotIn("request-release", (WORKFLOWS / "validate-inbox-zero.yml").read_text())

    def test_agent_checks_upstream_issues_and_tells_users_what_to_do(self):
        self.assertIn("search the issues", self.text)
        self.assertIn("plain bullet points under ### Upgrade notes", self.text)

    def test_skipped_runs_never_replace_a_waiting_release(self):
        group = self.workflow["concurrency"]["group"]
        self.assertIn("workflow_run.conclusion != 'failure'", group)
        self.assertIn("github.run_id", group)

    def test_agent_accepts_releases_dispatched_by_the_gates(self):
        steps = [step for job in self.workflow["jobs"].values() for step in job.get("steps", [])
                 if "claude-code-action" in step.get("uses", "")]
        self.assertTrue(steps)
        for step in steps:
            self.assertIn("github-actions", step["with"]["allowed_bots"].split(","))

    def test_each_app_has_its_own_promotion_queue(self):
        groups = [yaml.safe_load(path.read_text())["concurrency"]["group"]
                  for path in WORKFLOWS.glob("auto-promote-*.yml")]
        self.assertEqual(len(groups), len(set(groups)))


if __name__ == "__main__":
    unittest.main()
