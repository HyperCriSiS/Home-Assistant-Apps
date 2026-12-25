#!/usr/bin/env python3
"""Owner approval for releasing manual work from dev-<app> to main.

Bot updates (squash merges of PRs by github-actions[bot]) and main syncs are
released by the automation on their own. Any other unreleased commit on
dev-<app> needs the owner's approval: the owner removes the label hold from the
release PR after the newest such commit reached dev-<app>. A later manual commit
needs a new approval; later bot updates do not. A commit that moves Calibre AIO
to a new CWA major version always counts as manual work, whoever made it.

Prints one word for repair-app-updates.yml:
  release  nothing needs approval, or the owner approved: hand the release to the agent
  prepare  no release PR yet, or it lacks manual work from dev-<app>, so an
           approval cannot cover it: the agent opens or refreshes it with hold
  hold     the release PR waits for the owner; this script labels it hold

Invoked only by the trusted main-branch workflow.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from auto_promote_mcphub import git, release_baseline, timestamp  # noqa: E402

BOT = "github-actions[bot]"
BOT_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com"
RELEASE_HEADS = {"mcphub": "release/mcphub-candidate"}


def gh(*arguments: str) -> str:
    return subprocess.run(("gh", *arguments), check=True, capture_output=True, text=True).stdout


def api(endpoint: str):
    return json.loads(gh("api", endpoint))


def adopts_cwa_major(sha: str) -> bool:
    before, after = (
        int(json.loads(git("show", f"{revision}:Calibre AIO/upstream.json"))["cwa"]["version"]
            .lstrip("v").split(".")[0])
        for revision in (f"{sha}^", sha)
    )
    return after > before


def newest_manual_commit(app: str, *seen: str | None) -> float | None:
    """Committer time of the newest unreleased dev-<app> commit that needs approval.

    Releases are squash merges, so released dev commits never become ancestors
    of main; release_baseline() finds where everything was released. Merge
    commits are main syncs. Manual work reaches dev-<app> as a squash merge, so
    its committer date is the time it reached the branch. Commits in `seen` are
    excluded. The head of the last merged release PR belongs there: a bot update
    between that release and the next main sync keeps release_baseline() before it.
    """
    dev = f"dev-{app}"
    git("fetch", "--no-tags", "origin", "main", dev)
    main_sha, dev_sha = git("rev-parse", "origin/main"), git("rev-parse", f"origin/{dev}")
    baseline = release_baseline(main_sha, dev_sha, f"Merge remote-tracking branch 'origin/main' into {dev}")
    excluded = [f"^{baseline}", f"^{main_sha}"] + [f"^{sha}" for sha in seen if sha]
    log = git("log", "--no-merges", "--format=%ae %ct %H", dev_sha, *excluded)
    commits = [line.split() for line in log.splitlines()]
    return max((float(when) for email, when, sha in commits
                if email != BOT_EMAIL or (app == "calibre" and adopts_cwa_major(sha))), default=None)


def decide(newest: float | None, pr: dict | None, events: list[dict], owner: str) -> str:
    if newest is None:
        return "release"
    if pr is None:
        return "prepare"
    held = any(label.get("name") == "hold" for label in pr.get("labels", []))
    approvals = [
        timestamp(event["created_at"]) for event in events
        if event.get("event") == "unlabeled"
        and (event.get("label") or {}).get("name") == "hold"
        and (event.get("actor") or {}).get("login") == owner
    ]
    if not held and approvals and max(approvals) > newest:
        return "release"
    return "hold"


def last_released_head(repository: str, head: str) -> str | None:
    """Head commit of the newest merged release PR from `head`, if git can read it."""
    merged = [
        pr for pr in api(f"repos/{repository}/pulls?state=closed&base=main&sort=updated"
                         "&direction=desc&per_page=100")
        if pr.get("merged_at") and (pr.get("head") or {}).get("ref") == head
        and ((pr.get("head") or {}).get("repo") or {}).get("full_name") == repository
    ]
    if not merged:
        return None
    sha = max(merged, key=lambda pr: pr["merged_at"])["head"]["sha"]
    if subprocess.run(("git", "cat-file", "-e", f"{sha}^{{commit}}"), check=False).returncode:
        if subprocess.run(("git", "fetch", "--no-tags", "origin", sha), check=False,
                          capture_output=True).returncode:
            return None  # without it, earlier manual work just needs approval again
    return sha


def main() -> None:
    app = sys.argv[1]
    repository, owner = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_REPOSITORY_OWNER"]
    head = RELEASE_HEADS.get(app, f"dev-{app}")
    released = last_released_head(repository, head)
    newest = newest_manual_commit(app, released)
    prs = [
        pr for pr in api(f"repos/{repository}/pulls?state=open&base=main&per_page=100")
        if (pr.get("head") or {}).get("ref") == head
        and ((pr.get("head") or {}).get("repo") or {}).get("full_name") == repository
    ]
    pr = prs[0] if len(prs) == 1 else None
    if len(prs) > 1:
        raise SystemExit(f"More than one open release PR from {head}")
    events = []
    if pr is not None and newest is not None:
        events = json.loads(gh("api", "--paginate", "--slurp",
                               f"repos/{repository}/issues/{pr['number']}/events"))
        events = [event for page in events for event in page]
    decision = decide(newest, pr, events, owner)
    if pr is not None and newest is not None:
        git("fetch", "--no-tags", "origin", pr["head"]["sha"])
        if newest_manual_commit(app, released, pr["head"]["sha"]) is not None:
            decision = "prepare"  # the owner has not seen this work in the PR
        if decision != "release" and not any(label.get("name") == "hold" for label in pr.get("labels", [])):
            gh("pr", "edit", str(pr["number"]), "--repo", repository, "--add-label", "hold")
    print(decision)


if __name__ == "__main__":
    main()
