#!/usr/bin/env python3
"""Owner approval for releasing manual work from dev-<app> to main.

Bot updates (squash merges of PRs by github-actions[bot]) and main syncs are
released by the automation on their own. Any other unreleased commit on
dev-<app> needs the owner's approval: the owner removes the label hold from the
release PR after the newest such commit reached dev-<app>. A later manual commit
needs a new approval; later bot updates do not.

Prints one word for repair-app-updates.yml:
  release  nothing needs approval, or the owner approved: hand the release to the agent
  prepare  no release PR yet: the agent opens it with hold and stops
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
VALIDATE_WORKFLOWS = {
    "mcphub": "validate-mcphub.yml",
    "trilium": "validate.yml",
    "calibre": "validate-calibre-aio.yml",
    "inbox-zero": "validate-inbox-zero.yml",
    "proton-bridge": "validate-proton-bridge.yml",
}
NOTICE_MARKER = "<!-- release-approval-notice -->"


def gh(*arguments: str) -> str:
    return subprocess.run(("gh", *arguments), check=True, capture_output=True, text=True).stdout


def api(endpoint: str):
    return json.loads(gh("api", endpoint))


def newest_manual_commit(app: str, released: str | None = None) -> float | None:
    """Committer time of the newest unreleased dev-<app> commit that is not a bot commit.

    Releases are squash merges, so released dev commits never become ancestors
    of main; release_baseline() finds where everything was released. Merge
    commits are main syncs. Manual work reaches dev-<app> as a squash merge, so
    its committer date is the time it reached the branch. `released` is the head
    of the last merged release PR: a bot update between that release and the
    next main sync keeps release_baseline() before it, so it is excluded too.
    """
    dev = f"dev-{app}"
    git("fetch", "--no-tags", "origin", "main", dev)
    main_sha, dev_sha = git("rev-parse", "origin/main"), git("rev-parse", f"origin/{dev}")
    baseline = release_baseline(main_sha, dev_sha, f"Merge remote-tracking branch 'origin/main' into {dev}")
    excluded = [f"^{baseline}", f"^{main_sha}"] + ([f"^{released}"] if released else [])
    log = git("log", "--no-merges", "--format=%ae %ct", dev_sha, *excluded)
    times = [float(line.split()[1]) for line in log.splitlines() if line.split()[0] != BOT_EMAIL]
    return max(times, default=None)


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


def needs_notice(newest: float, comments: list[dict]) -> bool:
    """True unless the owner was already told about the newest manual commit."""
    return not any(
        NOTICE_MARKER in (comment.get("body") or "")
        and (comment.get("user") or {}).get("login") == BOT
        and timestamp(comment["created_at"]) > newest
        for comment in comments
    )


def notify(repository: str, app: str, pr: dict, owner: str) -> None:
    """Tell the owner that the release waits for them, and start its checks.

    Checks on a pull request opened with the workflow token wait for an approval
    in the Actions tab, so the validation is started directly on the PR head.
    """
    head = pr["head"]["ref"]
    workflow = VALIDATE_WORKFLOWS.get(app)
    started = False
    if workflow:
        started = subprocess.run(
            ("gh", "workflow", "run", workflow, "--repo", repository, "--ref", head),
            check=False, capture_output=True,
        ).returncode == 0
    checks = ("The validation was started on this branch and reports its result here."
              if started else "Start the validation of this branch by hand.")
    body = (
        f"{NOTICE_MARKER}\n@{owner} This release contains manual changes from `dev-{app}` "
        "and waits for your approval.\n\n"
        f"1. Wait for green checks. {checks}\n"
        "2. Test the changed features on your Home Assistant (`dev-store`).\n"
        "3. Remove the label `hold` to approve. The automation then releases it.\n\n"
        "A later manual change needs a new approval."
    )
    gh("pr", "comment", str(pr["number"]), "--repo", repository, "--body", body)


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
    newest = newest_manual_commit(app, last_released_head(repository, head))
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
    if decision == "hold" and not any(label.get("name") == "hold" for label in pr.get("labels", [])):
        gh("pr", "edit", str(pr["number"]), "--repo", repository, "--add-label", "hold")
    if decision == "hold":
        try:
            comments = json.loads(gh("api", "--paginate", "--slurp",
                                     f"repos/{repository}/issues/{pr['number']}/comments"))
            if needs_notice(newest, [comment for page in comments for comment in page]):
                notify(repository, app, pr, owner)
        except (subprocess.CalledProcessError, ValueError, KeyError) as error:
            # The hold label is set; a failed notice must not hide the decision.
            print(f"Could not notify the owner: {error}", file=sys.stderr)
    print(decision)


if __name__ == "__main__":
    main()
