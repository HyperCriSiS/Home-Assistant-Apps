# Changelog

## v2026.12.19.1

### Changed

- Updated MCPHub from 1.3.15 to 1.4.0.

## v2026.12.19

### Fixed

- An enabled `native_oauth` really becomes `gateway_access: client_sign_in` at the first start after the update. Before, the Supervisor's default `mcp_only` was taken for your own choice, and OAuth clients lost access.

## v2026.12.17

### Changed

- Updated MCPHub from 1.3.14 to 1.3.15.

## v2026.12.16

### Changed

- Updated MCPHub from 1.3.13 to 1.3.14.

## v2026.12.13-1

### Added

- New full access port `3002`, disabled by default: enter a host port for `3002/tcp` under **Network** to reach the whole MCPHub web interface and API with MCPHub's own sign-in, like a native MCPHub installation. The tunnel dashboard stays exclusive to the Home Assistant sidebar.
- The App log shows a notice at start while sign-in is reachable on port 3001 or 3002: the built-in account `admin` still has the password generated on first start, so change it in MCPHub under **Users** or create your own accounts.
- `gateway_access: client_sign_in` now also accepts passkey sign-in on port `3001`. Passkeys are bound to the host name they were registered on, so register them under the host name your MCP clients use.

### Changed

- New option `gateway_access` (`mcp_only` by default, or `client_sign_in`) replaces the option `native_oauth`. `client_sign_in` serves exactly the routes `native_oauth` served. An enabled `native_oauth` is switched to `client_sign_in` automatically at the first start, so connected MCP clients stay signed in.

## v2026.12.13

### Changed

- Updated MCPHub from 1.3.12 to 1.3.13.

## v2026.12.12-3

### Changed

- Updated MCPHub from 1.3.11 to 1.3.12.

## v2026.12.12-2

### Fixed

- **Check external address** no longer reports "Answers, but not MCPHub" behind Cloudflare: the check now sends its own User-Agent, because Cloudflare blocks Python's default one with HTTP 403 (error 1010).

## v2026.12.12-1

### Added

- New option `native_oauth` (off by default): MCP clients that support OAuth 2.0, such as ChatGPT, can sign in with an MCPHub user through the gateway on port 3001 instead of using a bearer key. It makes MCPHub's sign-in page reachable on that port, so read the security notes in the documentation before enabling it. Requires `external_url`.

### Changed

- Updated MCPHub from 1.3.10 to 1.3.11.

## v2026.12.11

### Changed

- Updated bundled OpenAI tunnel-client v0.0.22 to v0.0.23.

### Fixed

- Imported Skills and servers installed from MCPB packages are kept in the App's persistent storage. They survive App updates and are part of Home Assistant backups.

### Upgrade notes

- **Skills and uploaded MCPB servers imported with earlier versions are lost with this update and cannot be recovered.** Earlier versions stored them inside the container, so every earlier App update already deleted them. After updating, import your Skills again and upload your MCPB packages again. The App log names each MCP server whose MCPB files are missing.

## v2026.12.09

### Changed

- Updated MCPHub from 1.3.7 to 1.3.10.

## v2026.12.06

### Changed

- Updated MCPHub from 1.3.6 to 1.3.7.

## v2026.12.05

### Changed

- Updated MCPHub from 1.3.5 to 1.3.6.

## v2026.12.03-1

### Changed

- Updated bundled OpenAI tunnel-client v0.0.21 to v0.0.22.

## v2026.12.03

### Changed

- Updated MCPHub from 1.3.4 to 1.3.5.

## v2026.12.02

### Changed

- Updated MCPHub from 1.2.6 to 1.3.4.

## v2026.11.18

### Changed

- Updated MCPHub from 1.2.2 to 1.2.3.
- Updated MCPHub from 1.2.3 to 1.2.4.
- Updated bundled OpenAI tunnel-client v0.0.20 to v0.0.21.
- Updated MCPHub from 1.2.4 to 1.2.5.
- Updated MCPHub from 1.2.5 to 1.2.6.

## v2026.11.10-2

### Fixed

- The managed Home Assistant MCP servers are pinged once a minute instead of every five seconds, which flooded the `ha-mcp` access log with a `POST /mcp` line every five seconds.
- README and DOCS links open the GitHub documents instead of reloading the App page in Home Assistant.

## v2026.11.10

### Security

- MCP servers started by MCPHub and the OpenAI tunnel client no longer inherit the Home Assistant Supervisor token or the MCPHub signing and Ingress secrets. A server you added yourself that relied on the inherited `SUPERVISOR_TOKEN`, or that uses `${SUPERVISOR_TOKEN}` or `${JWT_SECRET}` in its URL, headers, arguments or environment, now needs its own Home Assistant token in its server configuration; the placeholder otherwise expands to an empty value. The managed Home Assistant MCP servers are not affected.

## v2026.11.07-1

### Changed

- Updated MCPHub from 1.2.1 to 1.2.2.
- Updated bundled OpenAI tunnel-client v0.0.19 to v0.0.20.

### Fixed

- Backups no longer include the npm package cache in `/data/home/.npm`, which could add more than 100 MB.

## v2026.11.05

### Changed

- Updated MCPHub from 1.1.15 to 1.2.0.
- Updated MCPHub from 1.2.0 to 1.2.1.
- The unofficial ha-mcp server is pinned to release 9.1.0 and updated together with the App. Restarts no longer install the newest PyPI release unreviewed.

### Fixed

- The Ingress `/config` response rejects an Ingress path header that is not a plain path instead of embedding it unescaped in JSON.
- The tunnel dashboard reads the ha-mcp option group like the other groups.
- README and option descriptions no longer claim read-only Supervisor access, a download of the GitHub CLI on demand, or an MCP-only gateway without the `/health` check.
- An invalid or missing token, address or server name for the managed Home Assistant MCP bridge or the ha-mcp server no longer prevents MCPHub from starting. The affected server is left disabled with a warning in the log while Ingress, the LAN gateway and all other servers keep running.

## v2026.11.02

### Changed

- Install and update MCPHub using prebuilt `amd64` and `aarch64` images from GitHub Container Registry instead of building the App on the Home Assistant device. Bundled packages are installed and both container architectures are tested in CI before publication.
- Publish and verify development-store images before making their version available in the store. Additional dynamically installed MCP servers still use the persistent local package caches.

## v2026.10.31-1

### Added

- Optional unofficial Home Assistant MCP server (ha-mcp), started by the App and added to MCPHub as `HomeAssistant MCP (unofficial)`. Off by default. The name can be changed with `ha_mcp_server_name`.

### Changed

- Updated MCPHub from 1.1.10 to 1.1.15.
- The existing configuration section is now named Home Assistant MCP (official).
- The official server is now named `HomeAssistant MCP (official)` in MCPHub. Installations using the old default `ha-home-assistant` are renamed automatically; update MCPHub groups or clients that reference the old name. Custom names stay unchanged.
- Updated bundled OpenAI tunnel-client v0.0.18 to v0.0.19.

### Fixed

- Remove obsolete `cloudflare` and `tailscale` option groups from Supervisor storage on startup to prevent schema warnings after upgrading from the bundled remote-access implementation.
- Use a self-contained constant-time check for the Home Assistant Ingress proxy secret instead of an internal MCPHub helper that newer MCPHub releases removed (sign-in failed with HTTP 500 on MCPHub 1.1.13).

## v2026.10.24-1

### Changed

- Replaced the store wordmark with a transparent MCPHub symbol and enlarged the symbol by 30% in the store icon and app-page logo.
- Removed the experimental designation; MCPHub is now listed as stable. Development-store builds remain experimental.
- Updated bundled OpenAI tunnel-client v0.0.16 to v0.0.17.
- Updated MCPHub from 1.1.7 to 1.1.8.
- Updated MCPHub from 1.1.8 to 1.1.9.
- Updated MCPHub from 1.1.9 to 1.1.10.
- Updated bundled OpenAI tunnel-client v0.0.17 to v0.0.18.

## v2026.10.20-1

### Changed

- Updated MCPHub from 1.1.6 to 1.1.7.

## v2026.10.20

All changes since the previous stable release v2026.10.07-4.

### Breaking changes

- The bundled Cloudflare tunnel is removed. Cloudflare and Tailscale now run in their own Home Assistant Apps ([Cloudflared](https://my.home-assistant.io/redirect/supervisor_addon/?addon=396f0234_cloudflared&repository_url=https%3A%2F%2Fgithub.com%2Fhomeassistant-apps%2Frepository), [Tailscale](https://my.home-assistant.io/redirect/supervisor_addon/?addon=a0d7b954_tailscale&repository_url=https%3A%2F%2Fgithub.com%2Fhassio-addons%2Frepository)) and forward to MCPHub's MCP gateway on port `3001`. The options `cloudflare_tunnel_enabled`, `cloudflare_tunnel_token`, `cloudflare_mcp_path` and `cloudflare_access_token` are ignored, and the old Cloudflare credentials are deleted on start. Remote clients use a normal MCPHub bearer key. See **Remote access** in the documentation.
- App settings are grouped into sections (OpenAI, Remote access, Home Assistant MCP, GitHub CLI, Logging). Existing values are still read and saved credentials are kept, but Home Assistant may show the new fields empty. Check the settings after updating.

### Added

- **Remote access page:** a new **Remote access** button in MCPHub's top bar (Home Assistant Ingress only) opens a page to start, stop and reload the OpenAI Secure Tunnel without restarting MCPHub, with status, plain-language diagnostics and redacted live logs. It also shows the state of the Cloudflared and Tailscale Apps, links to install or open them, provides ready-to-copy setup text and checks your external address end to end.
- **MCP gateway on port 3001:** LAN clients and the Cloudflared and Tailscale Apps reach MCPHub's `/mcp` endpoints with an MCPHub bearer key. The web interface, login and management API are never reachable through it. Leave the host port blank to disable it.
- **Base URL for MCP clients** (`external_url`): MCPHub uses this address for **Copy client config**, so copied configurations work from outside Home Assistant.
- **Home Assistant MCP:** optional bridge that adds Home Assistant's MCP Server to MCPHub, with Supervisor-token or dedicated-user authentication, a configurable server name, and support for LAN IPs, IPv6, custom ports, HTTPS and private CA files.
- The OpenAI Secure Tunnel is supervised with liveness and readiness checks, automatic restarts with backoff, and remembers **Start**/**Stop** across App restarts. The App option remains the permission gate.
- Home Assistant watchdog for MCPHub's health endpoint.

### Changed

- Updated MCPHub from 1.1.1 to 1.1.6 and the OpenAI tunnel client from v0.0.15 to v0.0.16.
- The App description shows the bundled MCPHub version.
- Shorter configuration texts in English and German, with direct links to the OpenAI API key and Tunnels pages.
- Hot backups: MCPHub keeps running during backups, and re-downloadable package caches are skipped.
- OpenAI tunnel output is also written, redacted, to the Home Assistant App log.

### Fixed

- Invalid or failing OpenAI tunnel settings, including an invalid Tunnel ID, no longer stop MCPHub or Home Assistant Ingress.
- An existing GitHub CLI token is kept when its option is empty or the integration is disabled.

### Security

- Home Assistant MCP connections verify HTTPS certificates and hostnames; plain HTTP on the LAN still works.
- The Home Assistant MCP bridge listens on loopback only and never exposes the Home Assistant token in MCPHub.
- Tunnel controls are available only through Home Assistant Ingress, and their status never contains credentials.
- MCP gateways forward only normalized request paths and reject unsafe dot-segment routes.

### Upgrade notes

- If you used the bundled Cloudflare tunnel: install the Cloudflared App, point the hostname to `http://<Home Assistant IP>:3001`, set **Base URL for MCP clients**, and give your clients an MCPHub bearer key. The **Remote access** page shows the exact entry to copy.
- After updating, open **Settings → Apps → MCPHub → Configuration** once and check the OpenAI, Home Assistant MCP and GitHub sections.

## v2026.10.07-4

### Changed

- Updated MCPHub from 1.1.0 to 1.1.1.
- Moved the OpenAI Tunnel log-level option to the end of the Home Assistant App configuration.

### Fixed

- Fixed Home Assistant Ingress SSO falling back to MCPHub's local login when optional Supervisor user-name headers are unavailable.

## v2026.10.07-3

### Fixed

- Fixed Home Assistant Ingress-created MCP servers being stored with a synthetic Home Assistant username instead of the MCPHub `admin` owner.
- Existing affected servers can be repaired by saving them again through Home Assistant Ingress.

## v2026.10.07-2

### Fixed

- Fixed `ha-github-cli` startup failures caused by an incompatible MCP Python SDK version.
- Pinned the compatible MCP Python SDK runtime to 1.30.0.

### Changed

- Bundled `gh-cli-mcp-server` and its compatible MCP Python SDK in the App image instead of resolving them when the server starts.

## v2026.10.07-1

### Fixed

- Fixed `ha-github-cli` failing to start because the GitHub CLI runtime bootstrap used invalid release-asset checksums.

### Changed

- Bundled GitHub CLI 2.101.0 in the App image instead of downloading it at runtime.

## v2026.10.07

### Added

- Added an optional managed GitHub CLI MCP server named `ha-github-cli`.
- Added GitHub token handling through `/data/secrets/github_token` instead of storing the token in MCPHub settings.

### Changed

- Disabling the GitHub CLI MCP option removes only the App-managed `ha-github-cli` server and leaves user-managed GitHub servers untouched.

## v2026.10.05

### Added

- Added Home Assistant Ingress single sign-on.
- Added optional Cloudflare Tunnel support with a dedicated MCP route and remote-client access key.

### Changed

- Switched MCPHub App releases to CalVer using `vYYYY.MM.DD`, with same-day releases using numeric suffixes.
- Kept MCPHub dashboard and API authentication enabled while mapping authenticated Home Assistant users through Ingress.
- Scoped internal OpenAI and Cloudflare access keys to the configured MCP route where possible.

### Security

- Home Assistant identity headers are accepted only together with the private per-installation Ingress proxy secret.
- Cloudflare removes Home Assistant identity headers and exposes only the configured MCP route.
- Cloudflare connector tokens are passed through a protected token file instead of the process command line.

## v0.2.0

### Added

- Added MCPHub 1.1.0 as the central MCP gateway and control plane.
- Added Home Assistant Ingress support.
- Added optional OpenAI Secure MCP Tunnel support.
- Added persistent MCPHub configuration and package caches.
- Added English and German Home Assistant option translations.

### Changed

- Moved MCPHub into the shared HyperCriSiS Home Assistant Apps repository.
- Simplified the visible App name to MCPHub and the technical slug to `mcphub`.
- Switched to building the Home Assistant App directly from this repository.

### Security

- MCPHub runs without the Docker socket, privileged mode, host networking, Supervisor API access, or Home Assistant API access.
- MCP transport bearer authentication remains enabled when dashboard authentication is delegated to Home Assistant Ingress.
