#!/usr/bin/env python3
"""Check a Supervisor backup of the Proton Bridge App.

Usage: check-proton-bridge-backup.py <backup.tar> <app slug> <config.yaml> <prebuilt true|false>

Nothing that backup_exclude names may be in the App archive, Bridge's vault and
keychain must be, the message store must be only a link into /share, and an App
installed from a prebuilt image must not carry that image in its backup.
"""
import fnmatch
import re
import sys
import tarfile

REQUIRED = (
    "home/.config/protonmail/bridge-v3/vault.enc",
    "home/.config/protonmail/bridge-v3/keychain_state.json",
    "home/.password-store/.gpg-id",
    "home/.gnupg/pubring.kbx",
)
# The message store and its sync state live in /share; only the links are backed up.
LINKS = ("home/.local/share/protonmail/bridge-v3/gluon",)
LINK_TARGETS = ("home/.local/share/protonmail/bridge-v3/gluon", "home/.config/protonmail/bridge-v3/imap-sync")


def exclusions(config: str) -> list[str]:
    block = re.search(r"^backup_exclude:\n((?:  - .*\n)+)", open(config, encoding="utf-8").read(), re.M)
    if not block:
        sys.exit("config.yaml has no backup_exclude list")
    return [line.strip()[2:].strip('"') for line in block.group(1).splitlines()]


def main() -> None:
    backup, slug, config, prebuilt = sys.argv[1:5]
    with tarfile.open(backup) as outer:
        names = outer.getnames()
        inner_name = next((n for n in names if n.lstrip("./") == f"{slug}.tar.gz"), None)
        if inner_name is None:
            sys.exit(f"No {slug}.tar.gz in the backup: {names}")
        with tarfile.open(fileobj=outer.extractfile(inner_name), mode="r:*") as inner:
            members = inner.getmembers()

    data = {m.name.lstrip("./").removeprefix("data/"): m for m in members
            if m.name.lstrip("./").startswith("data/")}
    patterns = exclusions(config)
    leaked = sorted(path for path in data if any(fnmatch.fnmatch(path, p) for p in patterns))
    missing = [path for path in REQUIRED if path not in data]
    images = [m.name for m in members if m.name.lstrip("./") == "image.tar"]
    missing += [path for path in LINKS if path not in data]
    not_links = [path for path in LINK_TARGETS if path in data
                 and not (data[path].issym() and data[path].linkname.startswith("/share/proton_bridge/"))]
    inside = sorted(path for path in data for link in LINK_TARGETS if path.startswith(link + "/"))

    size = sum(m.size for m in members)
    print(f"App archive: {len(members)} entries, {size / 1024:.0f} KiB uncompressed")
    for path in sorted(data):
        link = f" -> {data[path].linkname}" if data[path].issym() else ""
        print(f"  {data[path].size:>10}  {path}{link}")
    problems = []
    if leaked:
        problems.append(f"excluded files are in the backup: {leaked}")
    if missing:
        problems.append(f"required files are missing: {missing}")
    if not_links or inside:
        problems.append(f"the message store is in the backup instead of /share: {not_links + inside}")
    if prebuilt == "true" and images:
        problems.append("the backup carries the App image although it is prebuilt")
    if problems:
        sys.exit("; ".join(problems))
    print("Backup content matches backup_exclude")


if __name__ == "__main__":
    main()
