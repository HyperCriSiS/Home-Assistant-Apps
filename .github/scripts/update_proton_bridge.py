#!/usr/bin/env python3
"""Pin a Proton Mail Bridge release in the Proton Bridge App.

The release is resolved from GitHub only: the commit of its tag (aarch64 builds
that commit) and the published sha256 of its amd64 package (amd64 installs that
package). render() is a pure function, so the merge gate can regenerate a bot
pull request byte for byte from the version alone.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import re
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[2]
APP_PATH = "Proton Bridge"
UPDATE_FILES = (
    f"{APP_PATH}/CHANGELOG.md",
    f"{APP_PATH}/Dockerfile",
    f"{APP_PATH}/NOTICE.md",
    f"{APP_PATH}/README.md",
    f"{APP_PATH}/config.yaml",
)
REPOSITORY = "ProtonMail/proton-bridge"
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
PIN = {
    "version": re.compile(r"^ARG BRIDGE_VERSION=([0-9]+\.[0-9]+\.[0-9]+)$", re.M),
    "commit": re.compile(r"^ARG BRIDGE_COMMIT=([0-9a-f]{40})$", re.M),
    "sha256": re.compile(r"^ARG BRIDGE_DEB_SHA256=([0-9a-f]{64})$", re.M),
}
APP_VERSION = re.compile(r'^version: "(v[0-9]{4}\.[0-9]{2}\.[0-9]{2}(?:\.[1-9][0-9]*)?)"$', re.M)


def as_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def next_app_version(current: str, today: dt.date) -> str:
    base = f"v{today:%Y.%m.%d}"
    if current == base:
        return f"{base}.1"
    match = re.fullmatch(re.escape(base) + r"\.(\d+)", current)
    return f"{base}.{int(match.group(1)) + 1}" if match else base


def single(pattern: re.Pattern[str], text: str, what: str) -> str:
    matches = pattern.findall(text)
    if len(matches) != 1:
        raise SystemExit(f"Expected exactly one {what}, found {len(matches)}")
    return matches[0]


def pinned(dockerfile: str) -> dict[str, str]:
    return {key: single(pattern, dockerfile, f"BRIDGE_{key.upper()}") for key, pattern in PIN.items()}


def replace_once(text: str, old: str, new: str, where: str) -> str:
    if text.count(old) != 1:
        raise SystemExit(f"Expected {old!r} exactly once in {where}")
    return text.replace(old, new)


def render(files: dict[str, str], version: str, commit: str, sha256: str,
           today: dt.date) -> dict[str, str] | None:
    """Return the updated UPDATE_FILES, or None when ``version`` is already pinned."""
    if not VERSION.fullmatch(version):
        raise SystemExit(f"Refusing unexpected Bridge version: {version}")
    if not re.fullmatch(r"[0-9a-f]{40}", commit) or not re.fullmatch(r"[0-9a-f]{64}", sha256):
        raise SystemExit("Refusing an unexpected commit or checksum")
    dockerfile = files[f"{APP_PATH}/Dockerfile"]
    old = pinned(dockerfile)
    if old["version"] == version:
        return None
    if as_tuple(version) < as_tuple(old["version"]):
        raise SystemExit(f"Refusing downgrade from {old['version']} to {version}")

    for key, value in (("version", version), ("commit", commit), ("sha256", sha256)):
        name = f"BRIDGE_{'DEB_SHA256' if key == 'sha256' else key.upper()}"
        dockerfile = replace_once(dockerfile, f"ARG {name}={old[key]}\n", f"ARG {name}={value}\n", "Dockerfile")

    config = files[f"{APP_PATH}/config.yaml"]
    current_app = single(APP_VERSION, config, "App version")
    new_app = next_app_version(current_app, today)
    config = replace_once(config, f'version: "{current_app}"', f'version: "{new_app}"', "config.yaml")
    config = replace_once(config, f"Proton Mail Bridge {old['version']} - ",
                          f"Proton Mail Bridge {version} - ", "config.yaml")

    readme = files[f"{APP_PATH}/README.md"]
    readme = replace_once(readme, f"badge/Proton%20Mail%20Bridge-{old['version']}-",
                          f"badge/Proton%20Mail%20Bridge-{version}-", "README.md")
    readme = replace_once(readme, f"/releases/tag/v{old['version']})", f"/releases/tag/v{version})", "README.md")

    notice = replace_once(
        files[f"{APP_PATH}/NOTICE.md"],
        f"Version currently packaged: {old['version']} (release tag commit {old['commit']})",
        f"Version currently packaged: {version} (release tag commit {commit})",
        "NOTICE.md",
    )

    changelog = files[f"{APP_PATH}/CHANGELOG.md"]
    marker = "# Changelog\n\n"
    if not changelog.startswith(marker):
        raise SystemExit("Unexpected CHANGELOG.md format")
    entry = (
        f"## {new_app}\n\n"
        "### Changed\n\n"
        f"- Updated Proton Mail Bridge from {old['version']} to {version}. See the "
        f"[release notes](https://github.com/{REPOSITORY}/releases/tag/v{version}).\n\n"
    )
    return {
        f"{APP_PATH}/CHANGELOG.md": marker + entry + changelog[len(marker):],
        f"{APP_PATH}/Dockerfile": dockerfile,
        f"{APP_PATH}/NOTICE.md": notice,
        f"{APP_PATH}/README.md": readme,
        f"{APP_PATH}/config.yaml": config,
    }


def api(endpoint: str):
    return json.loads(subprocess.run(["gh", "api", endpoint], check=True, capture_output=True,
                                     text=True).stdout)


def latest() -> str:
    tag = api(f"repos/{REPOSITORY}/releases/latest")["tag_name"]
    if not tag.startswith("v") or not VERSION.fullmatch(tag[1:]):
        raise SystemExit(f"Unexpected Bridge release tag: {tag}")
    return tag[1:]


def resolve(version: str) -> tuple[str, str]:
    """Commit of the release tag and sha256 of its amd64 package, from GitHub."""
    release = api(f"repos/{REPOSITORY}/releases/tags/v{version}")
    if release.get("draft") or release.get("prerelease"):
        raise SystemExit(f"Bridge v{version} is not a stable release")
    name = f"protonmail-bridge_{version}-1_amd64.deb"
    digests = [asset.get("digest", "") for asset in release.get("assets", []) if asset.get("name") == name]
    if len(digests) != 1 or not re.fullmatch(r"sha256:[0-9a-f]{64}", digests[0]):
        raise SystemExit(f"Bridge v{version} has no published sha256 for {name}")
    target = api(f"repos/{REPOSITORY}/git/ref/tags/v{version}")["object"]
    if target["type"] == "tag":  # annotated tag
        target = api(f"repos/{REPOSITORY}/git/tags/{target['sha']}")["object"]
    if target["type"] != "commit":
        raise SystemExit(f"Tag v{version} does not point at a commit")
    return target["sha"], digests[0].removeprefix("sha256:")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", help="Bridge version without v (default: latest release)")
    parser.add_argument("--commit", help="tag commit (default: resolved from GitHub)")
    parser.add_argument("--sha256", help="amd64 package checksum (default: resolved from GitHub)")
    parser.add_argument("--date", type=dt.date.fromisoformat, default=None,
                        help="UTC date for the App version (default: today)")
    parser.add_argument("--root", type=pathlib.Path, default=ROOT,
                        help="Repository checkout to update (default: this script's repository)")
    args = parser.parse_args()
    version = args.version or latest()
    if (args.commit is None) != (args.sha256 is None):
        raise SystemExit("Give both --commit and --sha256, or neither")
    commit, sha256 = (args.commit, args.sha256) if args.commit else resolve(version)
    today = args.date or dt.datetime.now(dt.timezone.utc).date()

    current = {path: (args.root / path).read_text(encoding="utf-8") for path in UPDATE_FILES}
    # Compute every change first so a failure never leaves half-updated files behind.
    updated = render(current, version, commit, sha256, today)
    if updated is None:
        print(f"Already on {version}")
        return
    for path, text in updated.items():
        (args.root / path).write_text(text, encoding="utf-8", newline="\n")
    print(f"Updated Proton Mail Bridge {pinned(current[f'{APP_PATH}/Dockerfile'])['version']} -> {version}")


if __name__ == "__main__":
    main()
