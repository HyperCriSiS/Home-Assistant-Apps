#!/bin/bash
set -euo pipefail

# Everything Bridge stores (vault, keychain, message cache, logs) lives in /data.
export HOME=/data/home
export GNUPGHOME="${HOME}/.gnupg"
export PASSWORD_STORE_DIR="${HOME}/.password-store"
mkdir -p "${HOME}"
chmod 0700 "${HOME}"

# First start: a local keychain (gpg key plus pass store) for Bridge's vault key.
# There is no desktop secret service here; Bridge picks `pass` when it exists.
if [[ ! -f "${PASSWORD_STORE_DIR}/.gpg-id" ]]; then
  echo "[INFO] Creating the local keychain"
  mkdir -p "${GNUPGHOME}"
  chmod 0700 "${GNUPGHOME}"
  gpg --batch --pinentry-mode loopback --passphrase '' \
    --quick-generate-key 'Proton Bridge (Home Assistant)' default default never
  fingerprint="$(gpg --list-secret-keys --with-colons | awk -F: '/^fpr:/ {print $10; exit}')"
  pass init "${fingerprint}"
fi

# Bridge listens on 127.0.0.1 only (IMAP 1143, SMTP 1025) and expects its
# clients there; these forwards make both reachable from Home Assistant.
socat TCP-LISTEN:9143,fork,reuseaddr TCP:127.0.0.1:1143 &
socat TCP-LISTEN:9025,fork,reuseaddr TCP:127.0.0.1:1025 &

# The web UI starts Bridge, talks to it over its gRPC interface and stops it.
exec python3 -u /app/server.py
