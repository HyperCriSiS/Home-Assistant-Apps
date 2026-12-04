#!/bin/bash
# Boots the App image twice on the same data and checks what Home Assistant
# relies on: the web UI answers inside the container only, Bridge runs the
# pinned version, IMAP (SSL) and SMTP answer, the keychain survives a restart
# and the App stops cleanly. Usage: smoke.sh <image>
set -euo pipefail

image="$1"
app_dir="$(cd "$(dirname "$0")/.." && pwd)"
expected="$(sed -nE 's/^ARG BRIDGE_VERSION=([0-9.]+)$/\1/p' "${app_dir}/Dockerfile")"
name="proton-bridge-smoke"
volume="proton-bridge-smoke-$$"
docker volume create "${volume}" >/dev/null
docker volume create "${volume}-share" >/dev/null
trap 'docker rm -f "${name}" >/dev/null 2>&1 || true; docker volume rm "${volume}" "${volume}-share" >/dev/null 2>&1 || true' EXIT

in_container() {
  docker exec "${name}" python3 -c "$1"
}

for round in first second; do
  docker run --detach --name "${name}" --publish 127.0.0.1:18099:8099 \
    --volume "${volume}:/data" --volume "${volume}-share:/share" "${image}" >/dev/null
  state=""
  for _ in $(seq 1 90); do
    if state="$(in_container 'import urllib.request; print(urllib.request.urlopen("http://127.0.0.1:8099/api/state", timeout=5).read().decode())' 2>/dev/null)"; then
      break
    fi
    state=""
    sleep 2
  done
  if [[ -z "${state}" ]]; then
    docker logs "${name}" >&2 || true
    echo "The web UI did not answer on the ${round} start" >&2
    exit 1
  fi
  version="$(python3 -c 'import json, sys; print(json.loads(sys.argv[1])["version"])' "${state}")"
  [[ "${version}" == "${expected}" ]] || { echo "Bridge reports ${version}, expected ${expected}" >&2; exit 1; }

  # Only the Ingress proxy and the container itself may use the web UI.
  status="$(curl --silent --output /dev/null --write-out '%{http_code}' http://127.0.0.1:18099/api/state)"
  [[ "${status}" == 403 ]] || { echo "The web UI answered ${status} to an outside client" >&2; exit 1; }

  in_container '
import socket, ssl
context = ssl.create_default_context()
context.check_hostname = False
context.verify_mode = ssl.CERT_NONE
with context.wrap_socket(socket.create_connection(("127.0.0.1", 9143), 10)) as imap:
    assert b"Proton Mail Bridge" in imap.recv(300), "no IMAP greeting"
with socket.create_connection(("127.0.0.1", 9025), 10) as smtp:
    assert smtp.recv(300).startswith(b"220 "), "no SMTP greeting"
'

  # The message store lives in /share; /data only holds the link to it.
  docker exec "${name}" sh -c 'test -L /data/home/.local/share/protonmail/bridge-v3/gluon \
    && test -d "/share/proton_bridge/$(hostname)/gluon/backend"' \
    || { echo 'The message store is not in /share' >&2; exit 1; }

  docker stop --time 30 "${name}" >/dev/null
  code="$(docker inspect --format '{{.State.ExitCode}}' "${name}")"
  logs="$(docker logs "${name}" 2>&1)"
  docker rm "${name}" >/dev/null
  [[ "${code}" == 0 ]] || { echo "${logs}" >&2; echo "Exit code ${code} on the ${round} stop" >&2; exit 1; }
  if [[ "${round}" == second ]] && grep -q 'no vault key found' <<<"${logs}"; then
    echo "${logs}" >&2
    echo 'The vault key was not found in the keychain after a restart' >&2
    exit 1
  fi
done
echo "Proton Bridge ${expected} passed the smoke test"
