#!/usr/bin/env bash
# Test MCPHub in a throw-away Home Assistant OS VM on a GitHub-hosted runner.
#
# The official HAOS QEMU image is booted with KVM. MCPHub is copied into the
# image's local add-on folder before the first boot, a disposable admin is
# created through onboarding, and the App is installed, built, started,
# restarted and probed through Supervisor, Ingress and its LAN MCP port. Both
# Home Assistant MCP servers are then enabled and must list real tools.
#
# With HAOS_STABLE_DIR (the released MCPHub folder) the test starts where users
# are: the released version is installed from GHCR, a Skill is imported, and
# the Supervisor updates the App to the tested commit. While the released
# version still has the option native_oauth, the test enables it first: the
# update must keep OAuth clients signed in. A Skill imported into
# the tested version must then survive an image rebuild, a restart and a host
# reboot, and must be part of a partial backup without staging leftovers.
#
# Usage: haos-qemu-mcphub.sh <MCPHub source dir> <tested commit SHA>
set -Eeuo pipefail

SOURCE_DIR="${1:?MCPHub source directory}"
SOURCE_SHA="${2:?tested commit SHA}"
HAOS_PREBUILT_IMAGE="${HAOS_PREBUILT_IMAGE:-false}"
: "${HAOS_VERSION:?Set HAOS_VERSION to an official Home Assistant OS release}"
[[ "${HAOS_VERSION}" =~ ^[0-9]+\.[0-9]+$ ]] || { echo "Invalid HAOS_VERSION" >&2; exit 1; }
[[ "${SOURCE_SHA}" =~ ^[0-9a-f]{40}$ ]] || { echo "Invalid source SHA" >&2; exit 1; }
case "${HAOS_PREBUILT_IMAGE}" in
  true|false) ;;
  *) echo "HAOS_PREBUILT_IMAGE must be true or false" >&2; exit 1 ;;
esac
STABLE_DIR="${HAOS_STABLE_DIR:-}"
version_of() { sed -n 's/^version: "\(.*\)"$/\1/p' "${1%/}/config.yaml"; }
expected="$(version_of "${SOURCE_DIR}")"
[[ -n "${expected}" ]] || { echo "No version in the tested config.yaml" >&2; exit 1; }
stable=""
if [[ -n "${STABLE_DIR}" ]]; then
  stable="$(version_of "${STABLE_DIR}")"
  # Supervisor offers an update only for a different version.
  [[ "${stable}" != "${expected}" ]] || stable=""
fi

WORK="${RUNNER_TEMP:-/tmp}/haos-qemu"
IMAGE="${WORK}/haos.qcow2"
HA="http://127.0.0.1:8123"
SLUG="local_mcphub"
CONTAINER="app_${SLUG}"
TOKEN=""
# [WARN] lines of run.sh that a healthy start may print.
LOG_ALLOWED='ha-mcp is not ready yet'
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

diagnose() {
  log "Diagnostics"
  console "for c in \$(docker ps -a --format '{{.Names}}' | grep mcphub); do docker logs --tail 150 \$c 2>&1; done"     "docker logs --tail 80 hassio_supervisor 2>&1"
}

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
trap 'diagnose' ERR

supervisor() {
  # supervisor METHOD PATH [TIMEOUT] [JSON]: Supervisor API through Core's
  # "supervisor/api" WebSocket command, as the HA frontend calls it. The REST
  # proxy under /api/hassio only allows a few endpoints.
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

console_ok() {
  # Run one command on the VM console and require that it succeeded. The VM
  # computes the marker, so the echoed command line can never match it.
  local output=""
  for _ in 1 2 3; do
    output="$(console "$1 && echo CI_DONE_\$((40+2))")"
    if grep -q 'CI_DONE_42' <<<"${output}"; then
      printf '%s\n' "${output}"
      return 0
    fi
  done
  printf '%s\n' "${output}" >&2
  echo "VM console command did not succeed: $1" >&2
  return 1
}

container_id() {
  console_ok "docker inspect -f '{{.Id}}' ${CONTAINER}" | grep -oE '[0-9a-f]{64}' | tail -1
}

check_app_log() {
  # Supervisor creates a new container on every start, so the container log
  # is the log of the current start. Only [WARN] and [ERROR] lines are read.
  local lines unexpected
  lines="$(console_ok "docker logs ${CONTAINER} >/tmp/app.log 2>&1 && (grep -E '\[(W|E)[A-Z]+\] ' /tmp/app.log || true)" \
    | tr -d '\r' | grep -oE '\[(WARN|ERROR)\] .*' || true)"
  unexpected="$(grep -vE "${LOG_ALLOWED}" <<<"${lines}" || true)"
  if [[ -n "${unexpected}" ]]; then
    echo "Unexpected warnings or errors in the App log ($1):" >&2
    printf '%s\n' "${unexpected}" >&2
    return 1
  fi
  echo "App log clean ($1): $(grep -c . <<<"${lines}" || true) allowed warning(s), no error"
}

wait_ingress() {
  # A fresh Ingress session per start; Core adds the Home Assistant identity.
  local code=""
  ingress_entry="$(supervisor GET "addons/${SLUG}/info" | field ingress_entry)"
  [[ -n "${ingress_entry}" ]] || { echo "No Ingress entry reported" >&2; return 1; }
  session="$(supervisor POST ingress/session | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"]["session"])')"
  echo "::add-mask::${session}"
  for _ in $(seq 1 60); do
    code="$(ingress_curl / -o /dev/null -w '%{http_code}' || true)"
    [[ "${code}" == "200" ]] && return 0
    sleep 5
  done
  echo "Ingress did not answer with 200 (last: ${code})" >&2
  return 1
}

ingress_curl() {
  local path="$1"
  shift
  curl -sS --max-time 60 -b "ingress_session=${session}" "$@" "${HA}${ingress_entry}${path}"
}

has_skill() {
  ingress_curl /api/skills --fail | grep -q "\"$1\""
}

import_skill() {
  # The same upload the MCPHub web interface sends: a zip with one Skill.
  python3 - "$1" "${WORK}/skill.zip" <<'PY'
import sys, zipfile
name, path = sys.argv[1:]
with zipfile.ZipFile(path, "w") as archive:
    archive.writestr(f"{name}/SKILL.md",
                     f"---\nname: {name}\ndescription: Imported Skills survive App updates.\n---\n\nTest Skill.\n")
PY
  ingress_curl /api/skills --fail-with-body -o /dev/null \
    --form "archive=@${WORK}/skill.zip;filename=$1.zip"
  has_skill "$1" || { echo "Imported Skill $1 is not listed" >&2; return 1; }
  echo "Imported Skill $1 through Ingress"
}

require_skill() {
  has_skill "$1" || { echo "Skill $1 was lost: $2" >&2; return 1; }
  echo "Skill $1 is still listed through Ingress: $2"
}

set_remote_access() {
  # Save remote access options as the HA frontend does: all options at once.
  local options
  options="$(supervisor GET "addons/${SLUG}/info" | python3 -c '
import json, sys
options = json.load(sys.stdin)["data"]["options"]
options["remote_access"].update(json.loads(sys.argv[1]))
print(json.dumps({"options": options}))' "$1")"
  supervisor POST "addons/${SLUG}/options" 60 "${options}" >/dev/null
}

require_gateway() {
  # require_gateway LEVEL HTTP_CODE CONTEXT: the saved option, and what port
  # 3001 really serves. Only client_sign_in answers the OAuth discovery.
  local level
  level="$(supervisor GET "addons/${SLUG}/info" | python3 -c '
import json, sys
remote = json.load(sys.stdin)["data"]["options"]["remote_access"]
print("native_oauth left" if "native_oauth" in remote else remote.get("gateway_access"))')"
  [[ "${level}" == "$1" ]] || { echo "gateway_access is ${level} instead of $1: $3" >&2; return 1; }
  require_oauth_discovery "$2" "$3"
  echo "gateway_access is $1 and port 3001 matches it: $3"
}

require_oauth_discovery() {
  local code=""
  for _ in $(seq 1 30); do
    code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 \
      http://127.0.0.1:3001/.well-known/oauth-authorization-server || true)"
    [[ "${code}" == "$1" ]] && return 0
    sleep 5
  done
  echo "OAuth discovery on port 3001 answered ${code} instead of $1: $2" >&2
  return 1
}

wait_started() {
  local state=""
  for _ in $(seq 1 90); do
    state="$(supervisor GET "addons/${SLUG}/info" 2>/dev/null | field state 2>/dev/null || true)"
    [[ "${state}" == "started" ]] && return 0
    sleep 5
  done
  echo "MCPHub did not reach the started state (last: ${state})" >&2
  return 1
}

log "Download Home Assistant OS ${HAOS_VERSION}"
curl -fsSL --retry 3 -o "${IMAGE}.xz" \
  "https://github.com/home-assistant/operating-system/releases/download/${HAOS_VERSION}/haos_ova-${HAOS_VERSION}.qcow2.xz"
xz -d "${IMAGE}.xz"

log "Copy MCPHub ${SOURCE_SHA} into the image's local add-on folder"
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
sudo ls -la "${WORK}/data/supervisor" "${WORK}/data/supervisor/apps" 2>/dev/null || true
local_apps="${WORK}/data/supervisor/addons/local"
if sudo test -d "${WORK}/data/supervisor/apps"; then
  local_apps="${WORK}/data/supervisor/apps/local"
fi
target="${local_apps}/mcphub_ci"
if [[ -n "${stable}" ]]; then
  # The released version is what Supervisor discovers first. The tested
  # version waits outside the store and replaces this folder before the update.
  grep -Fxq 'image: "ghcr.io/hypercrisis/mcphub"' "${STABLE_DIR%/}/config.yaml" || {
    echo "The released MCPHub must install its public image" >&2
    exit 1
  }
  sudo mkdir -p "${target}"
  sudo rsync -a --delete --exclude Dockerfile "${STABLE_DIR%/}/" "${target}/"
  target="${WORK}/data/haos-ci/candidate"
fi
sudo mkdir -p "${target}"
sudo rsync -a --delete "${SOURCE_DIR%/}/" "${target}/"
printf '%s\n' "${SOURCE_SHA}" | sudo tee "${target}/.haos-source-revision" >/dev/null
if [[ "${HAOS_PREBUILT_IMAGE}" == "true" ]]; then
  grep -Fxq 'image: "ghcr.io/hypercrisis/mcphub"' "${SOURCE_DIR%/}/config.yaml" || {
    echo "Prebuilt test requires the public MCPHub image configuration" >&2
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
  -netdev "user,id=net0,hostfwd=tcp:127.0.0.1:8123-:80,hostfwd=tcp:127.0.0.1:3001-:3001,hostfwd=tcp:127.0.0.1:4357-:4357" \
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
    core="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "${HA}/" || true)"
    observer="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 http://127.0.0.1:4357/ || true)"
    onboarding="$(curl -s -o /dev/null --max-time 5 -w 'HTTP %{http_code} -> %{redirect_url}' "${HA}/api/onboarding" || true)"
    echo "$((attempt / 6)) min: Core HTTP ${core}, Observer HTTP ${observer}, onboarding: ${onboarding}"
  fi
  if (( attempt == 60 )); then
    console "ha core info" "ha jobs info" "docker ps -a" "docker logs --tail 40 homeassistant"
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
# Access tokens expire after 30 minutes; the test may run longer.
TOKEN="$(TOKEN="${TOKEN}" python3 - <<'PY'
import json, os, sys
from websockets.sync.client import connect

with connect("ws://127.0.0.1:8123/api/websocket", open_timeout=30) as ws:
    ws.recv()
    ws.send(json.dumps({"type": "auth", "access_token": os.environ["TOKEN"]}))
    if json.loads(ws.recv()).get("type") != "auth_ok":
        sys.exit("WebSocket authentication failed")
    ws.send(json.dumps({"id": 1, "type": "auth/long_lived_access_token",
                        "client_name": "haos-ci", "lifespan": 1}))
    print(json.loads(ws.recv())["result"])
PY
)"
echo "::add-mask::${TOKEN}"

log "Wait for Supervisor and the local MCPHub App"
for attempt in $(seq 1 30); do
  reload="$(supervisor POST addons/reload 300 2>&1 || true)"
  info="$(supervisor GET "addons/${SLUG}/info" 2>&1)" && break
  if (( attempt == 3 )); then
    echo "reload: ${reload}"
    echo "info: ${info}"
    supervisor GET store/repositories | head -c 1500 || true
    echo
    console "ls -la /mnt/data/supervisor /mnt/data/supervisor/apps /mnt/data/supervisor/apps/local /mnt/data/supervisor/addons" \
      "docker logs hassio_supervisor 2>&1 | grep -i -E 'local|migrat|mcphub|invalid|error|warn' | head -40"
  fi
  [[ "${attempt}" -lt 30 ]] || { echo "Supervisor did not discover ${SLUG}" >&2; false; }
  sleep 10
done

installed_version() { supervisor GET "addons/${SLUG}/info" | field version; }

oauth_upgrade=""
if [[ -n "${stable}" ]]; then
  log "Install the released MCPHub ${stable} by anonymous pull from GHCR"
  supervisor POST "addons/${SLUG}/install" 3000
  installed="$(installed_version)"
  [[ "${installed}" == "${stable}" ]] || {
    echo "Installed version ${installed} is not the released ${stable}" >&2
    false
  }
  supervisor POST "addons/${SLUG}/start" 600
  wait_started
  wait_ingress
  check_app_log "released ${stable}"
  import_skill ci-stable
  # Skipped once the released version no longer has this option.
  if grep -q '^    native_oauth: ' "${STABLE_DIR%/}/config.yaml"; then
    log "Enable native_oauth in the released MCPHub ${stable}"
    oauth_upgrade=1
    set_remote_access '{"external_url": "https://mcp.example.com", "native_oauth": true}'
    supervisor POST "addons/${SLUG}/restart" 600
    wait_started
    require_oauth_discovery 200 "released ${stable} with native_oauth"
    # The tested version names every start with a reachable sign-in page.
    LOG_ALLOWED+='|Port 3001 now accepts'
  fi

  log "Update MCPHub ${stable} to ${expected} through the Supervisor"
  # Supervisor moves addons/local to apps/local on its first start.
  console_ok "for d in /mnt/data/supervisor/a*/local/mcphub_ci; do rm -rf \$d && cp -a /mnt/data/haos-ci/candidate \$d; done" >/dev/null
  latest=""
  for _ in $(seq 1 30); do
    supervisor POST addons/reload 300 >/dev/null 2>&1 || true
    latest="$(supervisor GET "addons/${SLUG}/info" | field version_latest)"
    [[ "${latest}" == "${expected}" ]] && break
    sleep 10
  done
  [[ "${latest}" == "${expected}" ]] || {
    echo "Supervisor offers ${latest} instead of the update to ${expected}" >&2
    false
  }
  supervisor POST "store/addons/${SLUG}/update" 3000
elif [[ "${HAOS_PREBUILT_IMAGE}" == "true" ]]; then
  log "Install MCPHub by anonymous pull from GHCR (no Dockerfile available)"
  supervisor POST "addons/${SLUG}/install" 3000
else
  log "Install (build) MCPHub"
  supervisor POST "addons/${SLUG}/install" 3000
fi
installed="$(installed_version)"
[[ "${installed}" == "${expected}" ]] || {
  echo "Installed version ${installed} does not match source ${expected}" >&2
  false
}

log "Start, restart and probe MCPHub"
if [[ -n "${stable}" ]]; then
  # The update starts the App again, as it was running before.
  wait_started
  wait_ingress
  check_app_log "first start after the update from ${stable}"
  [[ -z "${oauth_upgrade}" ]] || require_gateway client_sign_in 200 "update from native_oauth"
  # The released version kept Skills in the container, so this one is gone.
  if has_skill ci-stable; then
    echo "Skill ci-stable from ${stable} survived the update"
  else
    echo "Skill ci-stable from ${stable} did not survive the update (expected for ${stable})"
  fi
else
  supervisor POST "addons/${SLUG}/start" 600
  wait_started
fi
supervisor POST "addons/${SLUG}/restart" 600
wait_started
wait_ingress
check_app_log "restart"

# The LAN gateway serves only /mcp and requires an MCPHub bearer key, so any
# 2xx-4xx answer proves it is up; 5xx or no answer means a broken backend.
code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 -X POST \
  -H "Content-Type: application/json" -d '{}' "http://127.0.0.1:3001/mcp" || true)"
[[ "${code}" =~ ^[234][0-9][0-9]$ ]] || { echo "LAN MCP port answered ${code}" >&2; false; }
echo "Installed ${installed}, state started after restart, Ingress HTTP 200, LAN /mcp HTTP ${code}"

if [[ -n "${oauth_upgrade}" ]]; then
  require_gateway client_sign_in 200 "restart after the update"
  log "Choose mcp_only: the migration must not switch it back"
  LOG_ALLOWED="${LOG_ALLOWED%|Port 3001 now accepts}"
  set_remote_access '{"external_url": "", "gateway_access": "mcp_only"}'
  for context in "chosen by the user" "restart after the choice"; do
    supervisor POST "addons/${SLUG}/restart" 600
    wait_started
    wait_ingress
    require_gateway mcp_only 404 "${context}"
  done
  check_app_log "mcp_only"
elif grep -q '^    gateway_access: ' "${SOURCE_DIR%/}/config.yaml"; then
  # Released versions before gateway_access do not have this option.
  require_gateway mcp_only 404 "default"
fi

log "Replace the container image: an imported Skill must survive"
import_skill ci-persistence
before="$(container_id)"
if [[ "${HAOS_PREBUILT_IMAGE}" == "true" ]]; then
  # Supervisor removes the image and pulls it again.
  supervisor POST "addons/${SLUG}/rebuild" 3000 '{"force": true}'
else
  supervisor POST "addons/${SLUG}/rebuild" 3000
fi
wait_started
wait_ingress
after="$(container_id)"
[[ -n "${before}" && -n "${after}" && "${before}" != "${after}" ]] || {
  echo "Rebuild did not replace the container (${before} -> ${after})" >&2
  false
}
echo "Container replaced: ${before:0:12} -> ${after:0:12}"
require_skill ci-persistence "image rebuild"
check_app_log "image rebuild"

log "Restart the App and reboot the host: the Skill must survive"
supervisor POST "addons/${SLUG}/restart" 600
wait_started
wait_ingress
require_skill ci-persistence "App restart"
supervisor POST host/reboot 60 >/dev/null 2>&1 || true
down=""
for _ in $(seq 1 90); do
  curl -sf --max-time 3 -o /dev/null "${HA}/manifest.json" || { down=1; break; }
  sleep 2
done
[[ -n "${down}" ]] || { echo "Home Assistant OS did not reboot" >&2; false; }
echo "Home Assistant went down for the reboot"
wait_started
wait_ingress
require_skill ci-persistence "host reboot"
check_app_log "host reboot"

log "Back up only MCPHub: the Skill is included, upload staging is not"
staging="/data/mcphub/app-data/uploads/staging"
console_ok "docker exec ${CONTAINER} sh -c 'mkdir -p ${staging} && touch ${staging}/ci-leftover'" >/dev/null
backup="$(supervisor POST backups/new/partial 1800 "{\"name\":\"haos-ci\",\"addons\":[\"${SLUG}\"]}" | field slug)"
[[ "${backup}" =~ ^[0-9a-f]{8}$ ]] || { echo "No backup was created (${backup})" >&2; false; }
curl -sS --fail --max-time 900 -H "Authorization: Bearer ${TOKEN}" \
  -o "${WORK}/backup.tar" "${HA}/api/hassio/backups/${backup}/download"
python3 - "${WORK}/backup.tar" "${SLUG}" <<'PY'
import sys, tarfile

path, slug = sys.argv[1:]
skill = "mcphub/app-data/skills/ci-persistence/SKILL.md"
staging = "mcphub/app-data/uploads/staging/"
with tarfile.open(path) as outer:
    inner_name = next(n for n in outer.getnames() if n.lstrip("./").startswith(f"{slug}.tar"))
    with tarfile.open(fileobj=outer.extractfile(inner_name), mode="r|*") as inner:
        names = [member.name.lstrip("./") for member in inner]
found = [n for n in names if n == skill or n.endswith("/" + skill)]
leftovers = [n for n in names if staging in n]
if not found:
    sys.exit(f"{inner_name} does not contain {skill}")
if leftovers:
    sys.exit(f"{inner_name} contains upload staging files: {leftovers}")
print(f"{inner_name}: {len(names)} entries, contains {found[0]}, nothing below {staging}")
PY

log "Enable Home Assistant's MCP Server integration"
flow() {
  curl -sS --fail-with-body -X POST -H "Authorization: Bearer ${TOKEN}" \
    -H "Content-Type: application/json" -d "$2" "${HA}/api/config/config_entries/flow$1"
}
flow_json="$(flow "" '{"handler":"mcp_server"}')"
echo "${flow_json}"
if [[ "$(field type <<<"${flow_json}")" == "form" ]]; then
  flow "/$(field flow_id <<<"${flow_json}")" '{"llm_hass_api":["assist"]}'
fi

log "Enable both Home Assistant MCP servers through Supervisor authentication"
options="$(supervisor GET "addons/${SLUG}/info" | python3 -c '
import json, sys
options = json.load(sys.stdin)["data"]["options"]
options["home_assistant"].update(home_assistant_mcp_enabled=True, home_assistant_mcp_auth_mode="supervisor")
options["ha_mcp"].update(ha_mcp_enabled=True, ha_mcp_auth_mode="supervisor")
print(json.dumps({"options": options}))')"
supervisor POST "addons/${SLUG}/options" 60 "${options}"
supervisor POST "addons/${SLUG}/restart" 600
wait_started

log "List the tools of both servers from inside the App"
# The serial console drops long lines, so the probe is written in small chunks.
mapfile -t chunks < <(base64 -w0 "$(dirname "${BASH_SOURCE[0]}")/haos-mcp-probe.py" | fold -w 200)
commands=("rm -f /tmp/probe.b64")
for chunk in "${chunks[@]}"; do
  commands+=("printf %s ${chunk} >> /tmp/probe.b64")
done
console "${commands[@]}" >/dev/null
result=""
for _ in $(seq 1 30); do
  output="$(console "base64 -d /tmp/probe.b64 | docker exec -i ${CONTAINER} python3 -")"
  result="$(grep -oE 'MCP_PROBE_OK official=[0-9]+ unofficial=[0-9]+' <<<"${output}" | tail -1 || true)"
  [[ -n "${result}" ]] && break
  grep -E 'MCP_PROBE_(WAIT|ERROR) ' <<<"${output}" | grep -v 'base64' || true
  sleep 10
done
[[ -n "${result}" ]] || { echo "Home Assistant MCP servers did not list tools" >&2; false; }
echo "${result}"
check_app_log "Home Assistant MCP servers enabled"
require_skill ci-persistence "options change"

log "MCPHub ${expected} (${SOURCE_SHA}) works on Home Assistant OS ${HAOS_VERSION}${stable:+, updated from ${stable}}"
