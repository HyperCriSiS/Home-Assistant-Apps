# Changelog

## v2026.12.21

### Changed

- Updated Proton Mail Bridge from 3.27.2 to 3.27.3. See the [release notes](https://github.com/ProtonMail/proton-bridge/releases/tag/v3.27.3).

## v2026.12.14.1

### Added

- First release with Proton Mail Bridge 3.27.2 for amd64 and aarch64. amd64 uses Proton's release package; aarch64 is built from the same release tag.
- Sidebar page for sign-in with password, two-factor code, mailbox password and human verification, account status, synchronization progress, address mode and the IMAP and SMTP details, both for email clients in the network and for Home Assistant. The Bridge password stays masked until shown and can be copied directly. The page uses the Golden Times look shared with Calibre AIO. Secondary actions use the gold outline from the Golden Times design. The page and DOCS explain the certificate warning email clients show on the first connection.
- IMAP on port 9143 and SMTP on port 9025 for email clients in the network and for Home Assistant, both with SSL only.
- Backups hold only the vault and the keychain. The message store stays private in the App data and out of backups, as do caches, logs and files Bridge writes at every start.
