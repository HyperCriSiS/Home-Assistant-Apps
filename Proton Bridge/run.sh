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

# The message store (gluon) and its sync state grow with the mailbox, so they
# live in /share and stay out of App backups. Bridge syncs again by itself when
# they are missing. The folder carries the App's host name, so a Dev store
# install with the same account never shares it.
store="/share/proton_bridge/$(hostname)"
link_to_share() {
  local link="$1" target="${store}/$2"
  mkdir -p "${target}" "$(dirname "${link}")"
  if [[ -d "${link}" && ! -L "${link}" ]]; then
    echo "[INFO] Moving ${link} to ${target}"
    cp -a "${link}/." "${target}/"
    rm -rf "${link}"
  fi
  ln -sfn "${target}" "${link}"
}
link_to_share "${HOME}/.local/share/protonmail/bridge-v3/gluon" gluon
link_to_share "${HOME}/.config/protonmail/bridge-v3/imap-sync" imap-sync

# Bridge listens on 127.0.0.1 only (IMAP 1143, SMTP 1025) and expects its
# clients there; these forwards make both reachable from Home Assistant.
socat TCP-LISTEN:9143,fork,reuseaddr TCP:127.0.0.1:1143 &
socat TCP-LISTEN:9025,fork,reuseaddr TCP:127.0.0.1:1025 &

# The web UI starts Bridge, talks to it over its gRPC interface and stops it.
exec python3 -u /app/server.py
