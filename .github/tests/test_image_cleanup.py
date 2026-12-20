"""Unchanged Apps are not rebuilt, and only stale staging images are deleted."""
import importlib.util
import os
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / ".github/scripts"
WORKFLOWS = ROOT / ".github/workflows"
APPS = {"trilium": "trilium", "calibre": "calibre-aio", "inbox-zero": "inbox-zero",
        "proton-bridge": "proton-bridge"}

spec = importlib.util.spec_from_file_location("cleanup", SCRIPTS / "cleanup_build_images.py")
cleanup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cleanup)


class CleanupTests(unittest.TestCase):
    def test_only_old_versions_with_nothing_but_staging_tags_are_stale(self):
        now = datetime(2026, 12, 20, tzinfo=timezone.utc)

        def version(age, *tags):
            return {"updated_at": (now - timedelta(days=age)).isoformat().replace("+00:00", "Z"),
                    "metadata": {"container": {"tags": list(tags)}}}

        old = version(8, "build-123")
        kept = [
            # GHCR deletes the whole version, so this would delete the release.
            version(90, "build-123", "v2026.12.12"),
            version(90, "v2026.12.12-dev.340"),
            version(90, "build-123", "latest"),
            version(90, "build-123-keep"),
            version(90),
            version(6, "build-124"),
        ]
        self.assertEqual(cleanup.stale([old, *kept], now), [old])

    def test_deletion_needs_the_repository_variable(self):
        workflow = yaml.safe_load((WORKFLOWS / "cleanup-build-images.yml").read_text(encoding="utf-8"))
        step = workflow["jobs"]["cleanup"]["steps"][-1]
        self.assertEqual(step["env"]["DELETE"], "${{ vars.IMAGE_CLEANUP == 'true' && '--delete' || '' }}")


class SkipUnchangedBuildTests(unittest.TestCase):
    def check(self, docker):
        """Run image_published.sh against a fake docker command."""
        with tempfile.TemporaryDirectory() as folder:
            fake = Path(folder) / "docker"
            fake.write_bytes(f"#!/bin/sh\n{docker}\n".encode())
            fake.chmod(0o755)
            return subprocess.run(
                ["bash", str(SCRIPTS / "image_published.sh"), "ghcr.io/x/app:v1", "io.x.source-tree", "abc"],
                capture_output=True, text=True, check=False,
                env={**os.environ, "PATH": folder + os.pathsep + os.environ["PATH"]},
            )

    @unittest.skipIf(os.name == "nt", "needs a POSIX shell")
    def test_only_a_missing_tag_counts_as_not_published(self):
        self.assertEqual(self.check("echo abc").stdout, "true\n")
        self.assertEqual(self.check("echo 'ERROR: ghcr.io/x/app:v1: not found' >&2; exit 1").stdout, "false\n")
        for docker in ("echo other-tree", "echo", "echo '503 Service Unavailable' >&2; exit 1",
                       "echo 'lookup ghcr.io: host not found' >&2; exit 1"):
            result = self.check(docker)
            self.assertEqual((result.returncode, result.stdout), (1, ""), docker)

    def test_published_versions_are_neither_built_nor_pushed(self):
        for app, name in APPS.items():
            jobs = yaml.safe_load(
                (WORKFLOWS / f"publish-{app}-images.yml").read_text(encoding="utf-8"))["jobs"]
            steps = jobs["build"]["steps"]
            position = next(i for i, step in enumerate(steps) if step.get("id") == "existing")
            self.assertIn(f"io.{name}.source-tree", steps[position]["run"])
            self.assertTrue(steps[position + 1:])
            for step in steps[position + 1:]:
                self.assertEqual(step["if"], "steps.existing.outputs.published != 'true'", app)
            # Nothing before the check builds or pushes.
            self.assertFalse([step for step in steps[:position] if "build-push-action" in step.get("uses", "")
                              or "docker push" in step.get("run", "")])
            publish = jobs["publish"]["steps"][-1]["run"]
            self.assertLess(publish.index("image_published.sh"), publish.index('docker pull'))
            # The staging image carries the label the next run compares.
            build = next(step for step in steps if "build-push-action" in step.get("uses", ""))
            self.assertIn(f"io.{name}.source-tree=${{{{ steps.metadata.outputs.tree }}}}",
                          build["with"]["labels"])

    def test_every_staging_package_is_cleaned_up(self):
        self.assertEqual(
            set(cleanup.PACKAGES),
            {f"{arch}-{name}" for name in APPS.values() for arch in ("amd64", "aarch64")})
        using = {path.name for path in WORKFLOWS.glob("*.yml")
                 if ":build-${GITHUB_RUN_ID}" in path.read_text(encoding="utf-8")}
        self.assertEqual(using, {f"publish-{app}-images.yml" for app in APPS})


if __name__ == "__main__":
    unittest.main()
