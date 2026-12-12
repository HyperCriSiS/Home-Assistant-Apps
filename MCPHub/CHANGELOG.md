# Changelog

## v2026.12.11

### Changed

- Updated bundled OpenAI tunnel-client v0.0.22 to v0.0.23.

### Fixed

- Imported Skills and servers installed from MCPB packages are kept in the App's persistent storage. They survive App updates and are part of Home Assistant backups.

### Upgrade notes

- **Skills and uploaded MCPB servers imported with earlier versions are lost with this update and cannot be recovered.** Earlier versions stored them inside the container, so every earlier App update already deleted them. After updating, import your Skills again and upload your MCPB packages again. The App log names each MCP server whose MCPB files are missing.

## v2026.12.09

### Commits in this Dev build

- [`2c9ea95`](https://github.com/HyperCriSiS/Home-Assistant-Apps/commit/2c9ea95765e31c6ef932b29be96c9cd0a379bcb2) chore(mcphub): update OpenAI tunnel client (#305)
