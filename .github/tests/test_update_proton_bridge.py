"""The Proton Bridge updater is a pure function the merge gate can regenerate byte for byte."""
import importlib.util
import unittest
from datetime import date
from pathlib import Path

path = Path(__file__).resolve().parents[1] / "scripts" / "update_proton_bridge.py"
spec = importlib.util.spec_from_file_location("update_proton_bridge", path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

APP = "Proton Bridge"
OLD_COMMIT, NEW_COMMIT = "a" * 40, "b" * 40
OLD_SHA, NEW_SHA = "c" * 64, "d" * 64
# main carries this automation before the App folder exists, so the tests use
# a fixture with the lines the updater owns instead of the App files.
FILES = {
    f"{APP}/Dockerfile": (
        "# header\nARG BRIDGE_VERSION=3.27.2\n"
        f"ARG BRIDGE_COMMIT={OLD_COMMIT}\nARG BRIDGE_DEB_SHA256={OLD_SHA}\n\nFROM x\n"
    ),
    f"{APP}/config.yaml": (
        '---\nname: "Proton Bridge"\ndescription: >-\n'
        "  Proton Mail Bridge 3.27.2 - IMAP and SMTP access\n"
        'version: "v2026.12.04"\n'
    ),
    f"{APP}/README.md": (
        "# Proton Bridge\n\n[![Proton Mail Bridge version](https://img.shields.io/badge/"
        "Proton%20Mail%20Bridge-3.27.2-6D4AFF)](https://github.com/ProtonMail/proton-bridge/releases/tag/v3.27.2)\n"
    ),
    f"{APP}/NOTICE.md": f"- Version currently packaged: 3.27.2 (release tag commit {OLD_COMMIT})\n",
    f"{APP}/CHANGELOG.md": "# Changelog\n\n## v2026.12.04\n\n### Added\n\n- First release.\n",
}


class RenderTests(unittest.TestCase):
    def test_moves_every_file_to_the_new_release(self):
        updated = mod.render(FILES, "3.28.0", NEW_COMMIT, NEW_SHA, date(2026, 12, 10))
        self.assertEqual(set(updated), set(mod.UPDATE_FILES))
        self.assertEqual(mod.pinned(updated[f"{APP}/Dockerfile"]),
                         {"version": "3.28.0", "commit": NEW_COMMIT, "sha256": NEW_SHA})
        self.assertIn('version: "v2026.12.10"', updated[f"{APP}/config.yaml"])
        self.assertIn("Proton Mail Bridge 3.28.0 - ", updated[f"{APP}/config.yaml"])
        self.assertIn("Proton%20Mail%20Bridge-3.28.0-", updated[f"{APP}/README.md"])
        self.assertIn("/releases/tag/v3.28.0)", updated[f"{APP}/README.md"])
        self.assertIn(f"3.28.0 (release tag commit {NEW_COMMIT})", updated[f"{APP}/NOTICE.md"])
        self.assertTrue(updated[f"{APP}/CHANGELOG.md"].startswith(
            "# Changelog\n\n## v2026.12.10\n\n### Changed\n\n"
            "- Updated Proton Mail Bridge from 3.27.2 to 3.28.0. See the [release notes]"
            "(https://github.com/ProtonMail/proton-bridge/releases/tag/v3.28.0).\n\n## v2026.12.04\n"))

    def test_second_release_on_the_same_day(self):
        updated = mod.render(FILES, "3.28.0", NEW_COMMIT, NEW_SHA, date(2026, 12, 4))
        self.assertIn('version: "v2026.12.04.1"', updated[f"{APP}/config.yaml"])

    def test_same_version_is_a_no_op_and_downgrades_are_refused(self):
        self.assertIsNone(mod.render(FILES, "3.27.2", NEW_COMMIT, NEW_SHA, date(2026, 12, 10)))
        with self.assertRaises(SystemExit):
            mod.render(FILES, "3.27.1", NEW_COMMIT, NEW_SHA, date(2026, 12, 10))

    def test_refuses_malformed_input(self):
        for version, commit, sha in (("v3.28.0", NEW_COMMIT, NEW_SHA), ("3.28.0", "b" * 39, NEW_SHA),
                                     ("3.28.0", NEW_COMMIT, "D" * 64)):
            with self.subTest(version=version), self.assertRaises(SystemExit):
                mod.render(FILES, version, commit, sha, date(2026, 12, 10))

    def test_refuses_files_it_does_not_recognize(self):
        broken = {**FILES, f"{APP}/README.md": "# Proton Bridge\n"}
        with self.assertRaises(SystemExit):
            mod.render(broken, "3.28.0", NEW_COMMIT, NEW_SHA, date(2026, 12, 10))


class ResolveTests(unittest.TestCase):
    def setUp(self):
        self.original = mod.api
        self.addCleanup(setattr, mod, "api", self.original)

    def fake(self, release, ref, tag=None):
        def api(endpoint):
            if endpoint.endswith("/releases/tags/v3.28.0"):
                return release
            if endpoint.endswith("/git/ref/tags/v3.28.0"):
                return ref
            if "/git/tags/" in endpoint:
                return tag
            raise AssertionError(endpoint)
        mod.api = api

    def release(self, **overrides):
        asset = {"name": "protonmail-bridge_3.28.0-1_amd64.deb", "digest": f"sha256:{NEW_SHA}"}
        return {"draft": False, "prerelease": False, "assets": [asset], **overrides}

    def test_lightweight_and_annotated_tags(self):
        self.fake(self.release(), {"object": {"type": "commit", "sha": NEW_COMMIT}})
        self.assertEqual(mod.resolve("3.28.0"), (NEW_COMMIT, NEW_SHA))
        self.fake(self.release(), {"object": {"type": "tag", "sha": "e" * 40}},
                  {"object": {"type": "commit", "sha": NEW_COMMIT}})
        self.assertEqual(mod.resolve("3.28.0"), (NEW_COMMIT, NEW_SHA))

    def test_refuses_prereleases_and_missing_checksums(self):
        ref = {"object": {"type": "commit", "sha": NEW_COMMIT}}
        for release in (self.release(prerelease=True), self.release(draft=True), self.release(assets=[]),
                        self.release(assets=[{"name": "protonmail-bridge_3.28.0-1_amd64.deb"}])):
            with self.subTest(release=release):
                self.fake(release, ref)
                with self.assertRaises(SystemExit):
                    mod.resolve("3.28.0")


if __name__ == "__main__":
    unittest.main()
