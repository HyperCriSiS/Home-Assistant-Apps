# Changelog

## v2026.12.19.1

### Added

- New full access port `3002`, disabled by default: enter a host port for `3002/tcp` under **Network** to reach the whole MCPHub web interface and API with MCPHub's own sign-in, like a native MCPHub installation. The tunnel dashboard stays exclusive to the Home Assistant sidebar.
- The App log shows a notice at start while sign-in is reachable on port 3001 or 3002: the built-in account `admin` still has the password generated on first start, so change it in MCPHub under **Users** or create your own accounts.
- `gateway_access: client_sign_in` now also accepts passkey sign-in on port `3001`. Passkeys are bound to the host name they were registered on, so register them under the host name your MCP clients use.

### Changed

- Updated MCPHub from 1.3.11 to 1.4.0.
- New option `gateway_access` (`mcp_only` by default, or `client_sign_in`) replaces the option `native_oauth`. `client_sign_in` serves exactly the routes `native_oauth` served. An enabled `native_oauth` is switched to `client_sign_in` automatically at the first start, so connected MCP clients stay signed in.

### Fixed

- **Check external address** no longer reports "Answers, but not MCPHub" behind Cloudflare: the check now sends its own User-Agent, because Cloudflare blocks Python's default one with HTTP 403 (error 1010).

## v2026.12.12-1

### Commits in this Dev build

- [`5b617b7`](https://github.com/HyperCriSiS/Home-Assistant-Apps/commit/5b617b7ef290315ab58c6a9bdced3aa909f6406f) chore(mcphub): update upstream to 1.4.0 (#351)
