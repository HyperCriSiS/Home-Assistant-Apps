#!/usr/bin/env python3
"""Check a Supervisor backup of the Proton Bridge App.

Usage: check-proton-bridge-backup.py <backup.tar> <app slug> <config.yaml> <prebuilt true|false>

Nothing that backup_exclude names may be in the App archive (that includes the
message store and its sync state), Bridge's vault and keychain must be, and an
App installed from a prebuilt image must not carry that image in its backup.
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
# Neither may be a link out of /data, for example into /share.
STORES = ("home/.local/share/protonmail/bridge-v3/gluon", "home/.config/protonmail/bridge-v3/imap-sync")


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
    links = [path for path in STORES if path in data and data[path].issym()]
    # The message store always exists once Bridge ran, so its exclusion must show.
    missing += [path for path in STORES[:1] if path not in data]
    inside = sorted(path for path in data for store in STORES if path.startswith(store + "/"))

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
    if links or inside:
        problems.append(f"the message store is in the backup or a link: {links + inside}")
    if prebuilt == "true" and images:
        problems.append("the backup carries the App image although it is prebuilt")
    if problems:
        sys.exit("; ".join(problems))
    print("Backup content matches backup_exclude")


if __name__ == "__main__":
    main()
