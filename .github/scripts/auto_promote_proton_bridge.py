#!/usr/bin/env python3
"""Fail-closed gates for promoting bot-only Proton Bridge updates to main.

Only Proton Mail Bridge release bumps produced by the trusted Update Proton
Bridge workflow may be promoted automatically, 3 hours after the newest one
reached dev-proton-bridge. Anything else on dev-proton-bridge goes to the release
agent for review once it has been there 3 hours and validated.

Invoked only by the trusted main-branch workflow. Never execute this helper
from a pull request checkout in a privileged job.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import time
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("auto_promote_mcphub", SCRIPTS / "auto_promote_mcphub.py")
shared = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shared)
spec = importlib.util.spec_from_file_location("update_proton_bridge", SCRIPTS / "update_proton_bridge.py")
updater = importlib.util.module_from_spec(spec)
spec.loader.exec_module(updater)
Skip, api, ci_state, gh, git, show, wait_for = (
    shared.Skip, shared.api, shared.ci_state, shared.gh, shared.git, shared.show, shared.wait_for
)

DEV, MAIN, APP = "dev-proton-bridge", "main", "Proton Bridge"
HOUR = 3600
SOAK = 3 * HOUR  # newest update must have been on dev-proton-bridge this long
WORKFLOW = "validate-proton-bridge.yml"
TITLE = "release(proton-bridge): automated update release"
ALLOWED_FILES = frozenset(updater.UPDATE_FILES)
UPDATE_TITLES = (re.compile(r"chore: update Proton Mail Bridge to v[0-9]+\.[0-9]+\.[0-9]+"),)
SYNC_SUBJECT = f"Merge remote-tracking branch 'origin/{MAIN}' into {DEV}"
CHANGELOG_HEADER = "# Changelog\n\n"
CHANGELOG_LINES = (
    re.compile(r""),
    re.compile(r"## v[0-9]{4}\.[0-9]{2}\.[0-9]{2}(?:\.[1-9][0-9]*)?"),
    re.compile(r"### Changed"),
    re.compile(r"- Updated Proton Mail Bridge from [0-9]+\.[0-9]+\.[0-9]+ to ([0-9]+\.[0-9]+\.[0-9]+)\. "
               r"See the \[release notes\]\(https://github\.com/ProtonMail/proton-bridge/releases/tag/"
               r"v\1\)\."),
)


def versions(files: dict[str, str]) -> dict[str, str]:
    try:
        pins = updater.pinned(files[f"{APP}/Dockerfile"])
    except SystemExit as error:
        raise ValueError(str(error)) from None
    pins["app"] = shared.single(updater.APP_VERSION, files[f"{APP}/config.yaml"], "App version")
    return pins


def check_content(stable: dict[str, str], candidate: dict[str, str]) -> tuple[str, dict[str, str]]:
    """Accept only a pure Bridge release bump plus generated changelog notes."""
    old, new = versions(stable), versions(candidate)
    if updater.as_tuple(new["version"]) <= updater.as_tuple(old["version"]):
        raise ValueError("Proton Mail Bridge version must increase")
    if shared.as_tuple(new["app"]) <= shared.as_tuple(old["app"]):
        raise ValueError("App version must increase")

    for path in sorted(ALLOWED_FILES - {f"{APP}/CHANGELOG.md"}):
        expected = stable[path]
        for key in ("app", "commit", "sha256", "version"):
            expected = expected.replace(old[key], new[key])
        if expected != candidate[path]:
            raise ValueError(f"{path} changes more than the pinned release")

    before, after = stable[f"{APP}/CHANGELOG.md"], candidate[f"{APP}/CHANGELOG.md"]
    if not (before.startswith(CHANGELOG_HEADER) and after.startswith(CHANGELOG_HEADER)):
        raise ValueError("Unexpected Proton Bridge changelog header")
    previous = before[len(CHANGELOG_HEADER):]
    if not after.endswith(previous):
        raise ValueError("Changelog history was modified")
    added = after[len(CHANGELOG_HEADER):len(after) - len(previous)]
    if not added.startswith(f"## {new['app']}\n") or any(
        not any(pattern.fullmatch(line) for pattern in CHANGELOG_LINES)
        for line in added.splitlines()
    ):
        raise ValueError("Changelog contains notes beyond the generated update lines")
    return old["version"], new


def release_pr(repository: str, dev_sha: str) -> dict | None:
    prs = api(f"repos/{repository}/pulls?state=open&base={MAIN}&per_page=100")
    matching = [pr for pr in prs if pr.get("head", {}).get("ref") == DEV
                and pr.get("head", {}).get("repo", {}).get("full_name") == repository]
    if len(matching) > 1:
        raise ValueError("More than one open Proton Bridge release pull request")
    if not matching:
        return None
    pr = matching[0]
    if any(label.get("name") == "hold" for label in pr.get("labels", [])):
        raise Skip("The Proton Bridge release pull request is labelled 'hold'")
    if pr.get("draft") is not False:
        raise Skip("The Proton Bridge release pull request is a draft")
    if pr.get("head", {}).get("sha") != dev_sha:
        raise Skip("The Proton Bridge release pull request does not point at the gated commit yet")
    return pr


def gate(repository: str, now: float) -> dict[str, str]:
    """Decide what the scheduled run does next. Raises Skip when nothing is due."""
    git("fetch", "--no-tags", "origin", MAIN, DEV)
    main_sha, dev_sha = git("rev-parse", f"origin/{MAIN}"), git("rev-parse", f"origin/{DEV}")
    changed = set(git("diff", "--name-only", main_sha, dev_sha).splitlines())
    if not changed:
        raise Skip("dev-proton-bridge has nothing to release")
    try:
        if not changed <= ALLOWED_FILES:
            raise shared.Manual("dev-proton-bridge contains changes beyond automated updates")
        newest = shared.check_history(
            repository, main_sha, dev_sha,
            sync_subject=SYNC_SUBJECT, allowed=ALLOWED_FILES, titles=UPDATE_TITLES, dev=DEV,
        )
    except shared.Manual:
        release_pr(repository, dev_sha)  # a held or draft release PR stops the agent too
        return shared.review(repository, main_sha, dev_sha, now, WORKFLOW, DEV, "proton-bridge")

    stable = {path: show(main_sha, path) for path in ALLOWED_FILES}
    candidate = {path: show(dev_sha, path) for path in ALLOWED_FILES}
    _, new = check_content(stable, candidate)
    upstream = new["version"]
    shared.check_release(
        api(f"repos/{updater.REPOSITORY}/releases/tags/v{upstream}"), now, "Proton Mail Bridge release",
    )
    # The pinned commit and package checksum must still be what GitHub publishes.
    if updater.resolve(upstream) != (new["commit"], new["sha256"]):
        raise ValueError(f"Proton Mail Bridge {upstream} no longer matches its pinned commit or checksum")
    if now - newest < SOAK:
        raise Skip(f"Newest update has been on dev-proton-bridge for less than {SOAK // HOUR} hours")

    result = {"main_sha": main_sha, "dev_sha": dev_sha, "upstream": upstream, "action": "promote"}
    validation = ci_state(repository, WORKFLOW, shared.validated(dev_sha, DEV))
    if validation == "failed":
        raise ValueError(f"Proton Bridge validation failed for {dev_sha}")
    if validation != "success":
        result["action"] = "validate" if validation == "missing" else "wait"
    return result


def merge(repository: str, main_sha: str, dev_sha: str, upstream: str) -> str:
    # Everything that was gated must still be exactly what will be merged.
    git("fetch", "--no-tags", "origin", MAIN, DEV)
    if git("rev-parse", f"origin/{MAIN}") != main_sha or git("rev-parse", f"origin/{DEV}") != dev_sha:
        raise Skip("main or dev-proton-bridge moved since the gate; the next run re-checks")
    pr = release_pr(repository, dev_sha)
    if pr is None:
        url = gh("pr", "create", "--repo", repository, "--base", MAIN, "--head", DEV,
                 "--title", TITLE, "--body",
                 f"Bot-only Proton Mail Bridge update to {upstream}, merged automatically 3 hours after "
                 "it reached dev-proton-bridge once all gates pass. Label: hold stops it.")
        pr = api(f"repos/{repository}/pulls/{url.rstrip('/').rsplit('/', 1)[-1]}")
        if pr.get("head", {}).get("sha") != dev_sha:
            raise Skip("dev-proton-bridge moved while opening the release pull request")
    number = pr["number"]
    # main only accepts squash merges; the shared release baseline relies on that.
    gh("pr", "merge", str(number), "--repo", repository, "--squash",
       "--match-head-commit", dev_sha,
       "--subject", f"release(proton-bridge): update Proton Mail Bridge to {upstream} (#{number})")
    merged = api(f"repos/{repository}/pulls/{number}")
    if merged.get("merged") is not True:
        raise ValueError("Release pull request was not merged")
    return merged["merge_commit_sha"]


def watch(repository: str, merge_sha: str) -> None:
    """Report a failing stable build and prepare (never merge) a revert."""
    try:
        wait_for(repository, WORKFLOW, shared.validated(merge_sha, MAIN), "Stable validation")
        return
    except (ValueError, TimeoutError) as error:
        reason = str(error)
    branch = f"revert/proton-bridge-{merge_sha[:12]}"
    git("switch", "-c", branch, merge_sha)
    git("revert", "--no-edit", merge_sha)
    git("push", f"https://x-access-token:{os.environ['GH_TOKEN']}@github.com/{repository}.git",
        f"HEAD:refs/heads/{branch}")
    body = (f"Automatic Proton Bridge promotion {merge_sha} failed post-merge validation: {reason}.\n\n"
            "This revert is not merged automatically. Set PROTON_BRIDGE_AUTO_PROMOTE=false to pause.")
    gh("pr", "create", "--repo", repository, "--base", MAIN, "--head", branch,
       "--title", "revert(proton-bridge): failed automatic promotion", "--body", body)
    gh("issue", "create", "--repo", repository,
       "--title", "Proton Bridge automatic promotion failed after merge", "--body", body)
    raise SystemExit(body)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("gate", "merge", "watch"))
    parser.add_argument("--main-sha")
    parser.add_argument("--dev-sha")
    parser.add_argument("--upstream")
    parser.add_argument("--merge-sha")
    args = parser.parse_args()
    repository = os.environ["GITHUB_REPOSITORY"]
    output = Path(os.environ.get("GITHUB_OUTPUT", os.devnull))
    if args.mode == "gate":
        try:
            result = gate(repository, time.time())
        except Skip as reason:
            print(f"Not promoting: {reason}")
            result = {"action": "skip"}
        print(json.dumps(result))
        with output.open("a", encoding="utf-8") as handle:
            handle.writelines(f"{key}={value}\n" for key, value in result.items())
    elif args.mode == "merge":
        try:
            merge_sha = merge(repository, args.main_sha, args.dev_sha, args.upstream)
        except Skip as reason:
            print(f"Not promoting: {reason}")
            return
        with output.open("a", encoding="utf-8") as handle:
            handle.write(f"merge_sha={merge_sha}\n")
    else:
        watch(repository, args.merge_sha)


if __name__ == "__main__":
    main()
