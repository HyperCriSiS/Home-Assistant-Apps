"""Manifest and documentation checks for the Proton Bridge App.

Run from the repository root:
    python3 -m unittest discover -s "Proton Bridge/tests" -p "test_app.py" -v
"""
import re
import unittest
from pathlib import Path

import yaml

APP = Path(__file__).resolve().parents[1]


def read(name):
    return (APP / name).read_text(encoding="utf-8")


CONFIG = yaml.safe_load(read("config.yaml"))
DOCKERFILE = read("Dockerfile")
VERSION = re.search(r"^ARG BRIDGE_VERSION=(\d+\.\d+\.\d+)$", DOCKERFILE, re.M).group(1)
COMMIT = re.search(r"^ARG BRIDGE_COMMIT=([0-9a-f]{40})$", DOCKERFILE, re.M).group(1)


class ManifestTests(unittest.TestCase):
    def test_identity_and_release_keys(self):
        self.assertEqual(list(CONFIG)[:6], ["name", "description", "version", "slug", "url", "image"])
        self.assertEqual(CONFIG["slug"], "proton_bridge")
        self.assertEqual(CONFIG["image"], "ghcr.io/hypercrisis/{arch}-proton-bridge")
        self.assertEqual(CONFIG["url"], "https://github.com/HyperCriSiS/Home-Assistant-Apps/tree/main/Proton%20Bridge")
        self.assertRegex(CONFIG["version"], r"^v\d{4}\.\d{2}\.\d{2}(\.[1-9]\d*)?$")
        self.assertTrue(CONFIG["description"].startswith(f"Proton Mail Bridge {VERSION} - "))
        self.assertEqual(CONFIG["arch"], ["amd64", "aarch64"])
        # The Dev store generator adds "stage: experimental" after "init: false".
        self.assertIs(CONFIG["init"], False)
        self.assertIn('ENTRYPOINT ["/usr/bin/tini", "--"]', DOCKERFILE)

    def test_backup_and_ingress(self):
        self.assertEqual(CONFIG["backup"], "cold")
        # What Bridge rewrites or can rebuild stays out of backups; the HAOS
        # backup test checks the real Supervisor archive against this list.
        self.assertEqual(set(CONFIG["backup_exclude"]), {
            "home/.cache/*",
            "home/.config/autostart/*",
            "home/.config/protonmail/bridge-v3/grpc*ServerConfig.json",
            "home/.gnupg/S.*",
            "home/.local/share/protonmail/bridge-v3/logs/*",
            "home/.local/share/protonmail/bridge-v3/updates/*",
        })
        self.assertEqual(CONFIG["map"], [{"type": "share", "read_only": False}])
        run = read("run.sh")
        self.assertIn('store="/share/proton_bridge/$(hostname)"', run)
        self.assertIn('link_to_share "${HOME}/.local/share/protonmail/bridge-v3/gluon" gluon', run)
        self.assertIn('link_to_share "${HOME}/.config/protonmail/bridge-v3/imap-sync" imap-sync', run)
        self.assertIs(CONFIG["ingress"], True)
        self.assertEqual(CONFIG["ingress_port"], 8099)
        self.assertIs(CONFIG["panel_admin"], True)
        self.assertIs(CONFIG["hassio_api"], True)
        self.assertNotIn("hassio_role", CONFIG)

    def test_mail_ports_are_closed_on_the_host_by_default(self):
        self.assertEqual(CONFIG["ports"], {"9143/tcp": None, "9025/tcp": None})
        self.assertEqual(set(CONFIG["ports_description"]), set(CONFIG["ports"]))
        run = read("run.sh")
        self.assertIn("TCP-LISTEN:9143,fork,reuseaddr TCP:127.0.0.1:1143", run)
        self.assertIn("TCP-LISTEN:9025,fork,reuseaddr TCP:127.0.0.1:1025", run)
        self.assertIn("IMAP_PORT, SMTP_PORT = 9143, 9025", read("ui/server.py"))

    def test_options_and_translations(self):
        self.assertEqual(CONFIG["options"], {})
        self.assertEqual(CONFIG["schema"], {})
        for language in ("en", "de"):
            with self.subTest(language=language):
                texts = yaml.safe_load(read(f"translations/{language}.yaml"))
                self.assertEqual(texts["configuration"], {})
                self.assertEqual(set(texts["network"]), set(CONFIG["ports"]))


class BuildTests(unittest.TestCase):
    def test_both_architectures_build_the_same_release(self):
        self.assertIn('--branch "v${BRIDGE_VERSION}"', DOCKERFILE)
        self.assertIn('test "$(git rev-parse HEAD)" = "${BRIDGE_COMMIT}"', DOCKERFILE)
        self.assertIn("protonmail-bridge_${BRIDGE_VERSION}-1_amd64.deb", DOCKERFILE)
        self.assertIn('sha256sum -c -', DOCKERFILE)
        self.assertRegex(DOCKERFILE, r"(?m)^ARG BRIDGE_DEB_SHA256=[0-9a-f]{64}$")
        self.assertIn("FROM bridge-${TARGETARCH} AS bridge", DOCKERFILE)
        self.assertIn('/usr/local/bin/bridge --version | grep -F "${BRIDGE_VERSION}"', DOCKERFILE)

    def test_base_images_are_pinned(self):
        for line in re.findall(r"(?m)^FROM (\S+)", DOCKERFILE):
            if ":" in line:
                with self.subTest(image=line):
                    self.assertRegex(line, r"@sha256:[0-9a-f]{64}$")


class DocumentationTests(unittest.TestCase):
    def test_changelog_starts_with_the_app_version(self):
        self.assertTrue(read("CHANGELOG.md").startswith(f"# Changelog\n\n## {CONFIG['version']}\n"))

    def test_packaged_release_is_named_everywhere(self):
        readme = read("README.md")
        self.assertIn(f"badge/Proton%20Mail%20Bridge-{VERSION}-", readme)
        self.assertIn(f"https://github.com/ProtonMail/proton-bridge/releases/tag/v{VERSION})", readme)
        self.assertIn("actions/workflows/validate-proton-bridge.yml/badge.svg", readme)
        self.assertIn(f"Version currently packaged: {VERSION} (release tag commit {COMMIT})", read("NOTICE.md"))

    def test_headings_start_with_an_emoji_and_links_are_absolute(self):
        for name in ("README.md", "DOCS.md"):
            text = read(name)
            for heading in re.findall(r"(?m)^## (.+)$", text):
                with self.subTest(file=name, heading=heading):
                    self.assertFalse(heading[0].isascii())
            for link in re.findall(r"\]\(([^)]+)\)", text):
                with self.subTest(file=name, link=link):
                    self.assertTrue(link.startswith("https://"))

    def test_no_em_dash(self):
        for path in APP.rglob("*"):
            if path.is_file() and path.suffix in (".md", ".yaml", ".py", ".html", ".sh", ""):
                with self.subTest(file=path.name):
                    self.assertNotIn(chr(0x2014), path.read_text(encoding="utf-8", errors="ignore"))


if __name__ == "__main__":
    unittest.main()
