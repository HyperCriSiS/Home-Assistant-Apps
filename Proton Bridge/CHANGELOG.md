# Changelog

## v2026.12.10

### Added

- First release with Proton Mail Bridge 3.27.2 for amd64 and aarch64. amd64 uses Proton's release package; aarch64 is built from the same release tag.
- Sidebar page for sign-in with password, two-factor code, mailbox password and human verification, account status, synchronization progress, address mode and the IMAP and SMTP details, both for Home Assistant and for mail apps in the local network. The Bridge password stays masked until shown and can be copied directly.
- IMAP on port 9143 and SMTP on port 9025 inside Home Assistant, optionally opened for other mail clients.
- Backups hold only the vault and the keychain. The message store lives in `/share/proton_bridge` and stays out of App backups; caches, logs and files Bridge writes at every start are left out too.
