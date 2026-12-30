# Changelog

## v2026.12.30

### Changed

- Updated MCPHub from 1.4.3 to 1.4.4.

### Upgrade notes

- MCPHub now starts a short probe process before each STDIO server session, also for existing servers. Set `protocolNegotiation: "legacy"` on commands that must run only once per connection.

## v2026.12.28

### Commits in this Dev build

- [`ffeff52`](https://github.com/HyperCriSiS/Home-Assistant-Apps/commit/ffeff52614a6226cc8abd6476f18022f95159008) chore(mcphub): update upstream to 1.4.4 (#374)
- [`185a0e1`](https://github.com/HyperCriSiS/Home-Assistant-Apps/commit/185a0e1781b337ad4fb29a30344e5b489283f2b6) release(mcphub): validated candidate (#373)
