# Current Work — Home-Assistant-Apps

Last reviewed: 2026-11-03. Authoritative integrated branch: `main`. This is the common work-resumption entry point, **not** a synthetic roadmap or an approval to merge pending implementation.

## Live sources

- [README](../../README.md) and [documentation index](../DOCUMENTATION.md) — project-specific directions.
- [Agent instructions](../../AGENTS.md) — local engineering and safety policy.
- [Open pull requests](https://github.com/HyperCriSiS/Home-Assistant-Apps/pulls) and [issues](https://github.com/HyperCriSiS/Home-Assistant-Apps/issues) — actual work queue; always recheck the current state.
- [CI and Actions](https://github.com/HyperCriSiS/Home-Assistant-Apps/actions) — build, security and release evidence.

## Current scope and resumption

This is a multi-add-on repository. For an add-on change, inspect its directory, `repository.json`, integration/deployment workflows, and open dependency PRs. There is no repo-wide roadmap; do not invent a completed or in-progress phase.

## Verification and update policy

MCPHub prebuilt-image installation is tracked in [PR #151](https://github.com/HyperCriSiS/Home-Assistant-Apps/pull/151).
The public `v2026.11.02` images passed both architecture container tests and
anonymous registry verification in [publication CI](https://github.com/HyperCriSiS/Home-Assistant-Apps/actions/runs/41517218976).
The [HAOS 18.4 installation test](https://github.com/HyperCriSiS/Home-Assistant-Apps/actions/runs/41519886711)
installed the published image without a Dockerfile and verified restart, Ingress,
LAN authentication and tools from both Home Assistant MCP servers. Linux unit
tests also pass. See [publication and rollout](MCPHUB-IMAGES.md); use the actual
`main` and generated `dev-store` metadata to determine which version is offered.

Inbox Zero was added as a fourth App on 2026-11-09. Its automation is on `main`;
the App folder lives on `dev-inbox-zero` until the first manual release through
`promote.yml` (app `inbox-zero`). Before that release: the three GHCR packages
`inbox-zero-base`, `amd64-inbox-zero` and `aarch64-inbox-zero` must be public,
`dev-inbox-zero` must be in the ruleset "App development branches", and the App
must have been installed from the Dev store. `INBOX_ZERO_AUTO_PROMOTE` stays unset
until that release has proven the chain. Only amd64 was booted locally; aarch64
is covered by the native runner in `validate-inbox-zero.yml`.

[#215](https://github.com/HyperCriSiS/Home-Assistant-Apps/pull/215) added the App
to `dev-inbox-zero` on 2026-11-10. Open:
[#216](https://github.com/HyperCriSiS/Home-Assistant-Apps/pull/216) brings the
automation to `main` and must merge only after the packages are public and the
Dev store sync on `dev-inbox-zero` is green.

Proton Bridge was added as a fifth App on 2026-12-04 (Proton Mail Bridge
3.27.2, amd64 from Proton's package, aarch64 built from the same tag). Rollout
order, because `sync-dev-store.yml` composes `Proton Bridge/` from
`dev-proton-bridge` and waits for its images:

1. The App folder lands on `dev-proton-bridge` first.
2. Then the automation merges to `main`. Right after that, run
   `publish-proton-bridge-images.yml` with `source_ref: dev-proton-bridge`. Its
   anonymous-access check fails once because new GHCR packages are private.
3. Set `amd64-proton-bridge` and `aarch64-proton-bridge` to public and run
   `sync-dev-store.yml` again. Until then the Dev store is not updated for any App.

Before the first manual release through `promote.yml` (app `proton-bridge`):
`dev-proton-bridge` must be in the ruleset "App development branches" and an
account sign-in must have been tested from the Dev store.
`PROTON_BRIDGE_AUTO_PROMOTE` stays unset until that release has proven the chain.

Compare the proposed change with the latest `main` and relevant upstream changes. Review actual tests and unfinished PRs; record verified findings and next steps here with evidence links. Avoid claiming all work is complete from a green documentation check, or adding a repo-wide roadmap merely to populate a template. Leave task-specific history in its existing documents.
