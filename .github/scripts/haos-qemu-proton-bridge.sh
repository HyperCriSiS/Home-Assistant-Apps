#!/usr/bin/env bash
# Test Proton Bridge and its backup in a throw-away Home Assistant OS VM.
#
# The official HAOS QEMU image is booted with KVM. The App is copied into the
# image's local App folder before the first boot, a disposable admin is created
# through onboarding, and the App is installed, started, restarted and probed
# through Ingress. Then a backup of the App alone is created and downloaded, and
# its file list is checked against backup_exclude in config.yaml: caches, logs
# and per-start files must be missing, Bridge's vault, keychain and message
# store must be present, and a prebuilt install must not carry its image.
#
# Usage: haos-qemu-proton-bridge.sh <App source dir> <tested commit SHA>
# HAOS_PREBUILT_IMAGE=true installs the public GHCR image (the production path);
# false builds the tested commit inside the disposable VM.
set -Eeuo pipefail

SOURCE_DIR="${1:?Proton Bridge source directory}"
SOURCE_SHA="${2:?tested commit SHA}"
HAOS_PREBUILT_IMAGE="${HAOS_PREBUILT_IMAGE:-false}"
: "${HAOS_VERSION:?Set HAOS_VERSION to an official Home Assistant OS release}"
[[ "${HAOS_VERSION}" =~ ^[0-9]+\.[0-9]+$ ]] || { echo "Invalid HAOS_VERSION" >&2; exit 1; }
[[ "${SOURCE_SHA}" =~ ^[0-9a-f]{40}$ ]] || { echo "Invalid source SHA" >&2; exit 1; }
case "${HAOS_PREBUILT_IMAGE}" in
  true|false) ;;
  *) echo "HAOS_PREBUILT_IMAGE must be true or false" >&2; exit 1 ;;
esac

WORK="${RUNNER_TEMP:-/tmp}/haos-qemu"
IMAGE="${WORK}/haos.qcow2"
HA="http://127.0.0.1:8123"
SLUG="local_proton_bridge"
TOKEN=""
mkdir -p "${WORK}/data"

log() { printf '\n== %s\n' "$*"; }

cleanup() {
  if [[ -s "${WORK}/qemu.pid" ]]; then
    sudo kill "$(sudo cat "${WORK}/qemu.pid")" 2>/dev/null || true
  fi
  sudo umount "${WORK}/data" 2>/dev/null || true
  sudo qemu-nbd --disconnect /dev/nbd0 >/dev/null 2>&1 || true
}
trap cleanup EXIT

console() {
  # Run shell commands in the VM through its serial console (root login has
  # no password on HAOS) and print what the console shows.
  [[ -S "${WORK}/serial.sock" ]] || return 0
  local before
  before="$(sudo stat -c %s "${WORK}/serial.log")"
  for command in "" root "$@"; do
    printf '%s\n' "${command}" | sudo socat -t 2 - "UNIX-CONNECT:${WORK}/serial.sock" >/dev/null || true
    sleep 4
  done
  sleep 6
  echo "---- VM console"
  sudo tail -c "+$((before + 1))" "${WORK}/serial.log" | grep -v "audit:" || true
  echo "----"
}

diagnose() {
  log "Diagnostics"
  console "for c in \$(docker ps -a --format '{{.Names}}' | grep proton); do docker logs --tail 150 \$c 2>&1; done" \
    "docker logs --tail 80 hassio_supervisor 2>&1"
}
trap 'diagnose' ERR

supervisor() {
  # supervisor METHOD PATH [TIMEOUT] [JSON]: Supervisor API through Core's
  # "supervisor/api" WebSocket command, as the HA frontend calls it.
  TOKEN="${TOKEN}" python3 - "$1" "$2" "${3:-120}" "${4:-}" <<'PY'
import json, os, sys
from websockets.sync.client import connect

method, path, timeout = sys.argv[1].lower(), "/" + sys.argv[2], int(sys.argv[3])
extra = {"data": json.loads(sys.argv[4])} if sys.argv[4] else {}
with connect("ws://127.0.0.1:8123/api/websocket", open_timeout=30, max_size=None) as ws:
    ws.recv()
    ws.send(json.dumps({"type": "auth", "access_token": os.environ["TOKEN"]}))
    if json.loads(ws.recv()).get("type") != "auth_ok":
        sys.exit("WebSocket authentication failed")
    ws.send(json.dumps({"id": 1, "type": "supervisor/api", "endpoint": path,
                        "method": method, "timeout": timeout, **extra}))
    while True:
        message = json.loads(ws.recv(timeout=timeout + 60))
        if message.get("id") == 1:
            break
if not message.get("success"):
    sys.exit(f"{method.upper()} {path} failed: {json.dumps(message.get('error'))}")
print(json.dumps({"data": message.get("result")}))
PY
}

field() {
  python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("data", d).get(sys.argv[1]) or "")' "$1"
}

wait_started() {
  local state=""
  for _ in $(seq 1 90); do
    state="$(supervisor GET "addons/${SLUG}/info" | field state)"
    [[ "${state}" == "started" ]] && return 0
    sleep 5
  done
  echo "Proton Bridge did not reach the started state (last: ${state})" >&2
  return 1
}

ingress_ok() {
  local entry session code=""
  entry="$(supervisor GET "addons/${SLUG}/info" | field ingress_entry)"
  [[ -n "${entry}" ]] || { echo "No Ingress entry reported" >&2; return 1; }
  session="$(supervisor POST ingress/session | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"]["session"])')"
  echo "::add-mask::${session}"
  for _ in $(seq 1 30); do
    code="$(curl -s -o "${WORK}/state.json" -w '%{http_code}' --max-time 20 \
      -b "ingress_session=${session}" "${HA}${entry}/api/state" || true)"
    [[ "${code}" == "200" ]] && return 0
    sleep 5
  done
  echo "Ingress did not answer with 200 (last: ${code})" >&2
  return 1
}

log "Download Home Assistant OS ${HAOS_VERSION}"
curl -fsSL --retry 3 -o "${IMAGE}.xz" \
  "https://github.com/home-assistant/operating-system/releases/download/${HAOS_VERSION}/haos_ova-${HAOS_VERSION}.qcow2.xz"
xz -d "${IMAGE}.xz"

log "Copy Proton Bridge ${SOURCE_SHA} into the image's local App folder"
sudo modprobe nbd max_part=16
sudo qemu-nbd --connect=/dev/nbd0 "${IMAGE}"
sudo partprobe /dev/nbd0 || true
sleep 3
data_partition=""
for partition in /dev/nbd0p*; do
  if [[ "$(sudo blkid -s LABEL -o value "${partition}" 2>/dev/null)" == "hassos-data" ]]; then
    data_partition="${partition}"
  fi
done
[[ -n "${data_partition}" ]] || { sudo blkid /dev/nbd0p* || true; echo "No hassos-data partition" >&2; exit 1; }
sudo mount "${data_partition}" "${WORK}/data"
# Supervisor 2026.10+ keeps local Apps in apps/local (older: addons/local).
local_apps="${WORK}/data/supervisor/addons/local"
if sudo test -d "${WORK}/data/supervisor/apps"; then
  local_apps="${WORK}/data/supervisor/apps/local"
fi
target="${local_apps}/proton_bridge_ci"
sudo mkdir -p "${target}"
sudo rsync -a --delete "${SOURCE_DIR%/}/" "${target}/"
if [[ "${HAOS_PREBUILT_IMAGE}" == "true" ]]; then
  grep -Fxq 'image: "ghcr.io/hypercrisis/{arch}-proton-bridge"' "${SOURCE_DIR%/}/config.yaml" || {
    echo "Prebuilt test requires the public Proton Bridge image configuration" >&2
    exit 1
  }
  # This disposable local App cannot fall back to an on-device build.
  sudo rm -f "${target}/Dockerfile"
else
  # Source tests must exercise the selected commit, including unreleased PRs.
  sudo sed -i '/^image:/d' "${target}/config.yaml"
fi
sudo umount "${WORK}/data"
sudo qemu-nbd --disconnect /dev/nbd0

log "Boot Home Assistant OS"
firmware=""
for candidate in /usr/share/ovmf/OVMF.fd /usr/share/qemu/OVMF.fd; do
  [[ -r "${candidate}" ]] && firmware="${candidate}" && break
done
[[ -n "${firmware}" ]] || { echo "OVMF firmware not found" >&2; exit 1; }
sudo qemu-system-x86_64 \
  -enable-kvm -cpu host -smp 4 -m 6144 -machine q35 \
  -bios "${firmware}" \
  -drive "file=${IMAGE},if=virtio,format=qcow2" \
  -netdev "user,id=net0,hostfwd=tcp:127.0.0.1:8123-:80,hostfwd=tcp:127.0.0.1:4357-:4357" \
  -device virtio-net-pci,netdev=net0 \
  -display none \
  -chardev "socket,id=console,path=${WORK}/serial.sock,server=on,wait=off,logfile=${WORK}/serial.log" \
  -serial chardev:console \
  -daemonize -pidfile "${WORK}/qemu.pid"

log "Wait for Home Assistant onboarding (first boot downloads Core)"
for attempt in $(seq 1 180); do
  if curl -sf --max-time 10 "${HA}/api/onboarding" | python3 -c 'import json,sys; assert isinstance(json.load(sys.stdin), list)' 2>/dev/null; then
    break
  fi
  [[ "${attempt}" -lt 180 ]] || { echo "Home Assistant never became ready" >&2; false; }
  if (( attempt % 6 == 0 )); then
    echo "$((attempt / 6)) min: Core HTTP $(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "${HA}/" || true)"
  fi
  sleep 10
done

log "Create a disposable admin through onboarding"
password="$(openssl rand -hex 24)"
echo "::add-mask::${password}"
client_id="${HA}/"
auth_code="$(curl -sS --fail-with-body -X POST "${HA}/api/onboarding/users" \
  -H "Content-Type: application/json" \
  -d "{\"client_id\":\"${client_id}\",\"name\":\"CI\",\"username\":\"ci\",\"password\":\"${password}\",\"language\":\"en\"}" \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["auth_code"])')"
TOKEN="$(curl -sS --fail-with-body -X POST "${HA}/auth/token" \
  -d grant_type=authorization_code -d "code=${auth_code}" --data-urlencode "client_id=${client_id}" \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["access_token"])')"
echo "::add-mask::${TOKEN}"

log "Wait for Supervisor and the local Proton Bridge App"
for attempt in $(seq 1 30); do
  supervisor POST addons/reload 300 >/dev/null 2>&1 || true
  supervisor GET "addons/${SLUG}/info" >/dev/null 2>&1 && break
  [[ "${attempt}" -lt 30 ]] || { echo "Supervisor did not discover ${SLUG}" >&2; false; }
  sleep 10
done

if [[ "${HAOS_PREBUILT_IMAGE}" == "true" ]]; then
  log "Install Proton Bridge by anonymous pull from GHCR (no Dockerfile available)"
else
  log "Install (build in the disposable VM) Proton Bridge"
fi
supervisor POST "addons/${SLUG}/install" 3000
expected="$(sed -n 's/^version: "\(.*\)"$/\1/p' "${SOURCE_DIR%/}/config.yaml")"
installed="$(supervisor GET "addons/${SLUG}/info" | field version)"
[[ -n "${expected}" && "${installed}" == "${expected}" ]] || {
  echo "Installed version ${installed} does not match source ${expected}" >&2
  false
}

log "Start, restart and probe Proton Bridge through Ingress"
supervisor POST "addons/${SLUG}/start" 600
wait_started
supervisor POST "addons/${SLUG}/restart" 600
wait_started
ingress_ok
bridge="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "${WORK}/state.json")"
pinned="$(sed -nE 's/^ARG BRIDGE_VERSION=([0-9.]+)$/\1/p' "${SOURCE_DIR%/}/Dockerfile")"
[[ "${bridge}" == "${pinned}" ]] || { echo "Bridge reports ${bridge}, expected ${pinned}" >&2; false; }
# The page reads the address for mail apps in the network from the Supervisor.
host="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["network"]["host"] or "")' "${WORK}/state.json")"
[[ "${host}" =~ ^[0-9]+(\.[0-9]+){3}$ ]] || { echo "The page shows no host address: '${host}'" >&2; false; }

log "Back up the App alone and download the backup"
backup="$(supervisor POST backups/new/partial 900 \
  "{\"name\": \"proton-bridge-ci\", \"addons\": [\"${SLUG}\"], \"homeassistant\": false}" | field slug)"
[[ "${backup}" =~ ^[0-9a-f]{8}$ ]] || { echo "Unexpected backup slug ${backup}" >&2; false; }
curl -sS --fail-with-body -o "${WORK}/backup.tar" -H "Authorization: Bearer ${TOKEN}" \
  "${HA}/api/backup/download/${backup}?agent_id=hassio.local"
# A cold backup stops the App; it must come back on its own.
wait_started
ingress_ok

log "Check the backup content"
python3 "$(dirname "${BASH_SOURCE[0]}")/check-proton-bridge-backup.py" \
  "${WORK}/backup.tar" "${SLUG}" "${SOURCE_DIR%/}/config.yaml" "${HAOS_PREBUILT_IMAGE}"

log "Proton Bridge ${expected} (${SOURCE_SHA}) installs, restarts and backs up cleanly on Home Assistant OS ${HAOS_VERSION}"
