# Changelog

## v2026.12.12-1

### Added

- New option `native_oauth` (off by default): MCP clients that support OAuth 2.0, such as ChatGPT, can sign in with an MCPHub user through the gateway on port 3001 instead of using a bearer key. It makes MCPHub's sign-in page reachable on that port, so read the security notes in the documentation before enabling it. Requires `external_url`.

### Changed

- Updated MCPHub from 1.3.10 to 1.3.11.

## v2026.12.11

### Commits in this Dev build

- [`7a21adf`](https://github.com/HyperCriSiS/Home-Assistant-Apps/commit/7a21adf0908b87fd1b7e51ee798f8d76bee928f5) chore(mcphub): update upstream to 1.3.11 (#309)
