#!/usr/bin/env python3
"""Delete the staging images that the publish workflows leave behind in GHCR.

Every real build is pushed as build-<run id> before it gets its version tag.
GHCR deletes whole package versions, not single tags, so a version that also
carries any other tag is a release and is never touched.

Lists what is stale; deletes it only with --delete.
"""
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone

PACKAGES = [f"{arch}-{app}" for app in ("trilium", "calibre-aio", "inbox-zero", "proton-bridge")
            for arch in ("amd64", "aarch64")]
STAGING_TAG = re.compile(r"build-[0-9]+")
# A failed publish job can still be rerun with the image of its build job.
KEEP = timedelta(days=7)
# The token shares its hourly request quota with every other workflow.
MAX_DELETIONS = 200


def stale(versions: list[dict], now: datetime) -> list[dict]:
    """Return the versions that carry nothing but old staging tags."""
    return [
        version for version in versions
        if (tags := version["metadata"]["container"]["tags"])
        and all(STAGING_TAG.fullmatch(tag) for tag in tags)
        and now - datetime.fromisoformat(version["updated_at"]) > KEEP
    ]


def api(*args: str) -> str:
    return subprocess.run(["gh", "api", *args], check=True, stdout=subprocess.PIPE, text=True).stdout


def main() -> None:
    delete = "--delete" in sys.argv[1:]
    owner = os.environ["GITHUB_REPOSITORY_OWNER"]
    remaining = MAX_DELETIONS
    for package in PACKAGES:
        path = f"users/{owner}/packages/container/{package}/versions"
        pages = json.loads(api("--paginate", "--slurp", f"{path}?per_page=100"))
        versions = [version for page in pages for version in page]
        old = stale(versions, datetime.now(timezone.utc))
        print(f"{package}: {len(old)} of {len(versions)} versions are stale staging images")
        if delete:
            old = old[:remaining]
            remaining -= len(old)
        for version in old:
            print(f"  {'delete' if delete else 'would delete'} "
                  f"{', '.join(version['metadata']['container']['tags'])} ({version['updated_at']})")
            if delete:
                api("--method", "DELETE", f"{path}/{version['id']}")


if __name__ == "__main__":
    main()
