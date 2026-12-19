#!/usr/bin/env bash
set -Eeuo pipefail

IMAGE="${1:-mcphub-addon:test}"
NETWORK="mcphub-ci-${RANDOM}"
CONTAINER="mcphub-addon-test-${RANDOM}"
VOLUME="mcphub-data-${RANDOM}"
SUPERVISOR="mcphub-supervisor-${RANDOM}"
INGRESS_IMAGE="curlimages/curl:8.16.0"
INGRESS_PATH="/api/hassio_ingress/mcphub-test"

cleanup() {
  docker rm -f "${CONTAINER}" "${SUPERVISOR}" >/dev/null 2>&1 || true
  docker volume rm "${VOLUME}" >/dev/null 2>&1 || true
  docker network rm "${NETWORK}" >/dev/null 2>&1 || true
}
trap cleanup EXIT

# MCPHub stores some data relative to its working directory instead of the
# settings path (Skills, MCPB uploads). Every such use was reviewed; a new or
# changed one must be checked for data outside /app/data, which run.sh links
# to persistent storage, before the list is updated.
cwd_uses="$(docker run --rm --entrypoint sh "${IMAGE}" -c \
  'cd /app/dist && grep -r --include=*.js "process.cwd()" . | sed -E "s/[[:space:]]+/ /g; s/: /:/; s/ \$//" | LC_ALL=C sort')"
if ! diff -u "$(dirname "$0")/../../MCPHub/tests/upstream_working_directory_paths.txt" - <<<"${cwd_uses}"; then
  echo "MCPHub's working-directory paths changed: check for data stored outside /app/data," >&2
  echo "then update MCPHub/tests/upstream_working_directory_paths.txt" >&2
  exit 1
fi

docker network create --subnet 172.30.32.0/24 "${NETWORK}" >/dev/null
docker volume create "${VOLUME}" >/dev/null

write_options() {
  docker run --rm \
    --volume "${VOLUME}:/data" \
    alpine:3.22 \
    sh -c 'cat > /data/options.json <<EOF
{"home_assistant_mcp_enabled":false,"home_assistant_mcp_auth_mode":"restricted_user","home_assistant_mcp_user_token":"","home_assistant_mcp_url":"http://homeassistant:8123/api/mcp","tunnel_enabled":false,"openai_runtime_api_key":"","tunnel_id":"","tunnel_mcp_path":"/mcp","tunnel_log_level":"info"}
EOF
mkdir -p /data/mcphub
cat > /data/mcphub/mcp_settings.json <<EOF
{"mcpServers":{"envprobe":{"command":"sh","args":["-c","env > /data/child-env; exec cat"]}},"users":[],"systemConfig":{},"bearerKeys":[],"prompts":[],"resources":[]}
EOF'
}

start_addon() {
  docker run -d \
    --name "${CONTAINER}" \
    --env SUPERVISOR_TOKEN="eyJtest_supervisor_token_0123456789" \
    --network "${NETWORK}" \
    --ip 172.30.32.3 \
    --publish "127.0.0.1::3001/tcp" \
    --publish "127.0.0.1::3002/tcp" \
    --volume "${VOLUME}:/data" \
    "${IMAGE}" >/dev/null
}

wait_ready() {
  for _ in $(seq 1 120); do
    if docker exec "${CONTAINER}" curl --silent --fail --max-time 1 \
      http://127.0.0.1:3000/health >/dev/null 2>&1; then
      return 0
    fi

    if [[ "$(docker inspect -f '{{.State.Running}}' "${CONTAINER}")" != "true" ]]; then
      docker logs "${CONTAINER}" || true
      echo "MCPHub test container exited during startup" >&2
      return 1
    fi

    sleep 1
  done

  docker logs "${CONTAINER}" || true
  echo "MCPHub did not become ready" >&2
  return 1
}

# -i lets a caller stream an upload on stdin.
ingress_curl() {
  docker run --rm -i \
    --network "${NETWORK}" \
    --ip 172.30.32.2 \
    "${INGRESS_IMAGE}" \
    --header "X-Remote-User-Id: test-user-id" \
    --header "X-Remote-User-Name: test-admin" \
    --header "X-Remote-User-Display-Name: Test Admin" \
    "$@"
}

ingress_curl_without_identity() {
  docker run --rm \
    --network "${NETWORK}" \
    --ip 172.30.32.2 \
    "${INGRESS_IMAGE}" \
    "$@"
}

write_options
start_addon
wait_ready

# MCPHub hands its environment to every stdio server it starts. The seeded
# probe server must see neither the Supervisor token nor the hub secrets.
for _ in $(seq 1 30); do
  docker exec "${CONTAINER}" test -s /data/child-env && break
  sleep 1
done
docker exec "${CONTAINER}" grep -q '^PORT=3000$' /data/child-env || {
  echo "The stdio probe server did not start" >&2
  exit 1
}
if docker exec "${CONTAINER}" grep -qE \
  '^(SUPERVISOR_TOKEN|JWT_SECRET|HA_INGRESS_PROXY_SECRET)=' /data/child-env; then
  echo "A stdio MCP server inherited the Supervisor token or a hub secret" >&2
  exit 1
fi

# Exercise the LAN MCP gateway through a real Docker host-port mapping.
# It must serve only MCP routes; MCPHub's web interface stays Ingress-only.
lan_binding="$(docker port "${CONTAINER}" 3001/tcp)"
[[ "${lan_binding}" == 127.0.0.1:* ]] || {
  echo "LAN proxy was not mapped to host loopback" >&2
  exit 1
}
lan_port="${lan_binding##*:}"
# MCPHub's core /health becomes available before nginx finishes startup.
lan_ready=false
for _ in $(seq 1 25); do
  if curl --fail --silent --max-time 2 "http://127.0.0.1:${lan_port}/health" >/dev/null 2>&1; then
    lan_ready=true
    break
  fi
  sleep 1
done
[[ "${lan_ready}" == "true" ]] || {
  docker logs "${CONTAINER}" || true
  echo "LAN proxy was not reachable after nginx startup" >&2
  exit 1
}

# The full access port 3002 is closed unless the user maps it: neither the
# published host port nor another container on the App network gets an answer.
full_binding="$(docker port "${CONTAINER}" 3002/tcp)"
if curl --silent --output /dev/null --max-time 5 "http://127.0.0.1:${full_binding##*:}/health"; then
  echo "Full access port 3002 answers although it is not enabled" >&2
  exit 1
fi
if docker run --rm --network "${NETWORK}" "${INGRESS_IMAGE}" \
  --silent --output /dev/null --max-time 2 "http://${CONTAINER}:3002/health"; then
  echo "Full access port 3002 is reachable from another container although it is not enabled" >&2
  exit 1
fi

# A LAN client MUST NOT be able to impersonate a Home Assistant Ingress admin.
if curl --fail --silent --max-time 5   --header "X-MCPHub-HA-Proxy-Secret: fake-secret"   --header "X-Remote-User-Id: injected"   --header "X-Remote-User-Name: injected-admin"   --header "X-Remote-User-Display-Name: Injected Admin"   "http://127.0.0.1:${lan_port}/api/servers" >/dev/null 2>&1; then
  echo "LAN proxy accepted forged Home Assistant credentials" >&2
  exit 1
fi

# Also reject forged identities on MCPHub's current-user endpoint.
lan_user="$(curl --silent --show-error --max-time 5   --header "X-MCPHub-HA-Proxy-Secret: fake-secret"   --header "X-Remote-User-Id: injected"   --header "X-Remote-User-Name: injected-admin"   "http://127.0.0.1:${lan_port}/api/better-auth/user")"
python3 - "${lan_user}" <<'PYLAN'
import json
import sys
try:
    value = json.loads(sys.argv[1])
except ValueError:
    value = {}
assert value.get("success") is not True, value
assert value.get("user", {}).get("isAdmin") is not True, value
PYLAN

# MCP requests without a bearer key must remain protected by MCPHub.
no_key_code="$(curl --silent --output /dev/null --write-out '%{http_code}'   --max-time 5 --request POST   --header 'Content-Type: application/json'   --header 'Accept: application/json, text/event-stream'   --data '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"lan-ci","version":"1.0"}}}'   "http://127.0.0.1:${lan_port}/mcp")"
[[ "${no_key_code}" == "401" || "${no_key_code}" == "403" ]] || {
  echo "LAN MCP endpoint failed to reject missing bearer key (HTTP ${no_key_code})" >&2
  exit 1
}

# The LAN gateway must not serve the web interface, login or management API,
# including raw dot-segment paths that normalize to an MCP route. On the default
# level mcp_only this covers MCPHub's OAuth endpoints and sign-in page.
for path in / /login /api/servers /api/better-auth/user /api/settings \
    /_mcphub_tunnels/ /_mcphub_tunnels/api/status /sse /messages \
    /.well-known/oauth-authorization-server /.well-known/oauth-protected-resource \
    /.well-known/oauth-protected-resource/mcp /oauth/register /oauth/authorize \
    /oauth/token /oauth/userinfo /public-config /api/auth/login /api/auth/user \
    /api/auth/passkey/options /api/auth/passkey/login /assets/index.js \
    /api/../mcp /mcp/../api/servers /mcp/%2e%2e/api/servers; do
  lan_code="$(curl --silent --path-as-is --output /dev/null --write-out '%{http_code}' \
    --max-time 5 "http://127.0.0.1:${lan_port}${path}")"
  if [[ "${path}" == "/api/../mcp" ]]; then
    # Normalizes to /mcp: MCPHub must still demand a bearer key.
    [[ "${lan_code}" == "401" || "${lan_code}" == "403" || "${lan_code}" == "405" ]] || {
      echo "LAN gateway mishandled ${path} (HTTP ${lan_code})" >&2
      exit 1
    }
  elif [[ "${lan_code}" != "404" && "${lan_code}" != "400" ]]; then
    echo "LAN gateway exposed ${path} (HTTP ${lan_code})" >&2
    exit 1
  fi
done

# The tunnel controller (OpenAI tunnel, remote access status) and its
# dashboard must be reachable only through HA Ingress, without exposing a
# separate unauthenticated port or requiring a running tunnel.
for _ in $(seq 1 20); do
  if ingress_curl --fail --silent \
    "http://${CONTAINER}:8099/_mcphub_tunnels/api/status" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

manager_status="$(ingress_curl --fail --silent --show-error \
  "http://${CONTAINER}:8099/_mcphub_tunnels/api/status")"
python3 - "${manager_status}" <<'PYTEST'
import json
import sys
status = json.loads(sys.argv[1])
openai = status['openai']
assert openai['state'] == 'stopped', openai
assert not openai['process_alive'], openai
assert openai['configured'] is False, openai
assert set(status) == {'openai', 'remote'}, status
remote = status['remote']
assert remote['external_url'] == '', remote
assert remote['check'] is None, remote
# CI has no Supervisor: App states must say unknown, never "not installed".
assert remote['supervisor_available'] is False, remote
for app in remote['apps'].values():
    assert app['state'] == 'unknown', remote
    assert app['link'].startswith('https://my.home-assistant.io/'), remote
assert 'openai_runtime_api_key' not in json.dumps(status), status
PYTEST

# The legacy OpenAI-only control location is gone and must not reach any API.
legacy_body="$(ingress_curl --silent --max-time 5 \
  "http://${CONTAINER}:8099/_mcphub_tunnel/api/status" || true)"
if grep -q '"process_alive"' <<<"${legacy_body}"; then
  echo 'Legacy /_mcphub_tunnel/ control location is still served' >&2
  exit 1
fi

dashboard_html="$(ingress_curl --fail --silent --show-error \
  "http://${CONTAINER}:8099/_mcphub_tunnels/")"
grep -q 'id="t-openai"' <<<"${dashboard_html}"
grep -q 'id="t-remote"' <<<"${dashboard_html}"
grep -q 'Show logs' <<<"${dashboard_html}"
if grep -q 'id="t-cloudflare"\|id="t-tailscale"' <<<"${dashboard_html}"; then
  echo 'Removed Cloudflare/Tailscale cards are still rendered' >&2
  exit 1
fi
for removed in api/logs/cloudflare api/diagnostics/tailscale api/client-key api/tailscale/gate; do
  removed_code="$(ingress_curl --silent --output /dev/null --write-out '%{http_code}' \
    --header 'X-MCPHub-Tunnel-Control: 1' \
    "http://${CONTAINER}:8099/_mcphub_tunnels/${removed}")"
  [[ "${removed_code}" == "404" ]] || {
    echo "Removed endpoint ${removed} answered HTTP ${removed_code}" >&2
    exit 1
  }
done

# Only the OpenAI tunnel is a managed process with logs and diagnostics.
mode=openai
logs="$(ingress_curl --fail --silent --show-error \
  "http://${CONTAINER}:8099/_mcphub_tunnels/api/logs/${mode}")"
python3 - "${logs}" <<'PYLOG'
import json
import sys
value = json.loads(sys.argv[1])
assert isinstance(value["lines"], list), value
assert value.get("limited") is True, value
PYLOG
details="$(ingress_curl --fail --silent --show-error \
  "http://${CONTAINER}:8099/_mcphub_tunnels/api/diagnostics/${mode}")"
python3 - "${details}" <<'PYDETAIL'
import json
import sys
assert isinstance(json.loads(sys.argv[1]), dict)
PYDETAIL

# MCPHub's Ingress frontend links to the tunnel console via a small script.
frontend_html="$(ingress_curl --fail --silent --show-error \
  --header "X-Ingress-Path: ${INGRESS_PATH}" \
  "http://${CONTAINER}:8099/")"
grep -q 'mcphub-ha-nav.js' <<<"${frontend_html}" || {
  echo "MCPHub frontend is missing the Ingress tunnel link" >&2
  exit 1
}
nav_script="$(ingress_curl --fail --silent --show-error \
  "http://${CONTAINER}:8099/mcphub-ha-nav.js")"
grep -q '_mcphub_tunnels/' <<<"${nav_script}" || {
  echo "MCPHub tunnel link script was not served through Ingress" >&2
  exit 1
}

# The address check refuses to run without a configured external address.
check_code="$(ingress_curl --silent --output /dev/null --write-out '%{http_code}' \
  -H 'X-MCPHub-Tunnel-Control: 1' \
  "http://${CONTAINER}:8099/_mcphub_tunnels/api/remote/check")"
[[ "${check_code}" == "409" ]] || {
  echo "Address check without an external address answered HTTP ${check_code}" >&2
  exit 1
}

# The MCP gateway marks its responses so the address check can recognise it.
marker="$(curl --silent --output /dev/null --dump-header - --max-time 5 \
  "http://127.0.0.1:${lan_port}/mcp" | tr -d '\r' | grep -i '^x-mcphub-gateway:' || true)"
[[ "${marker,,}" == "x-mcphub-gateway: mcp-only" ]] || {
  echo "MCP gateway response is missing its marker header (${marker})" >&2
  exit 1
}

# Native LAN cannot reach the privileged Ingress tunnel API.
lan_admin="$(curl --silent --show-error --max-time 5 \
  "http://127.0.0.1:${lan_port}/_mcphub_tunnels/api/status")"
if python3 - "${lan_admin}" <<'PYLANADMIN'
import json
import sys
try:
    payload = json.loads(sys.argv[1])
except ValueError:
    raise SystemExit(1)
raise SystemExit(0 if 'openai' in payload and 'remote' in payload else 1)
PYLANADMIN
then
  echo 'LAN unexpectedly exposed tunnel administration JSON' >&2
  exit 1
fi

# Browser form-like cross-origin requests must not be able to mutate the tunnel.
response_code="$(ingress_curl --silent --output /dev/null --write-out '%{http_code}' \
  --request POST --header 'Content-Type: application/json' --data '{}' \
  "http://${CONTAINER}:8099/_mcphub_tunnels/api/control/openai/start")"
[[ "${response_code}" == "403" ]] || { echo 'Tunnel control accepted unauthenticated POST' >&2; exit 1; }

# Even a requested start with incomplete credentials must not shut down MCPHub.
ingress_curl --fail --silent --show-error \
  --request POST --header 'Content-Type: application/json' \
  --header 'X-MCPHub-Tunnel-Control: 1' --data '{}' \
  "http://${CONTAINER}:8099/_mcphub_tunnels/api/control/openai/start" >/dev/null
docker exec "${CONTAINER}" curl --fail --silent --max-time 3 \
  http://127.0.0.1:3000/health >/dev/null

config_json="$(ingress_curl --fail --silent --show-error \
  --header "X-Ingress-Path: ${INGRESS_PATH}" \
  "http://${CONTAINER}:8099/config")"

python3 - "${config_json}" "${INGRESS_PATH}" <<'PY'
import json
import sys

payload = json.loads(sys.argv[1])
expected = sys.argv[2]
actual = payload.get("data", {}).get("basePath")
if actual != expected:
    raise SystemExit(f"Unexpected Ingress basePath: {actual!r}, expected {expected!r}")
PY

ingress_curl --fail --silent --show-error \
  --header "X-Ingress-Path: ${INGRESS_PATH}" \
  "http://${CONTAINER}:8099/" >/dev/null

user_json="$(ingress_curl --fail --silent --show-error \
  --header "X-Ingress-Path: ${INGRESS_PATH}" \
  "http://${CONTAINER}:8099/api/better-auth/user")"

python3 - "${user_json}" <<'PY'
import json
import sys

payload = json.loads(sys.argv[1])
user = payload.get("user", {})
if payload.get("success") is not True:
    raise SystemExit("Home Assistant SSO user endpoint did not succeed")
if user.get("username") != "test-admin":
    raise SystemExit(f"Unexpected Home Assistant SSO username: {user.get('username')!r}")
if user.get("isAdmin") is not True:
    raise SystemExit("Home Assistant Ingress user was not mapped to MCPHub admin")
PY

fallback_user_json="$(ingress_curl_without_identity --fail --silent --show-error \
  --header "X-Ingress-Path: ${INGRESS_PATH}" \
  "http://${CONTAINER}:8099/api/better-auth/user")"

python3 - "${fallback_user_json}" <<'PY'
import json
import sys

payload = json.loads(sys.argv[1])
user = payload.get("user", {})
if payload.get("success") is not True:
    raise SystemExit("Trusted Home Assistant Ingress fallback did not authenticate")
if user.get("username") != "homeassistant-admin":
    raise SystemExit(f"Unexpected fallback username: {user.get('username')!r}")
if user.get("isAdmin") is not True:
    raise SystemExit("Trusted Home Assistant Ingress fallback was not mapped to admin")
PY

if docker exec "${CONTAINER}" curl --fail --silent --max-time 2 \
  --header "X-Remote-User-Id: spoofed-user" \
  --header "X-Remote-User-Name: spoofed-admin" \
  http://127.0.0.1:3000/api/servers >/dev/null 2>&1; then
  echo "MCPHub trusted Home Assistant identity headers without the private proxy secret" >&2
  exit 1
fi

if docker run --rm \
  --network "${NETWORK}" \
  --ip 172.30.32.4 \
  "${INGRESS_IMAGE}" \
  --fail --silent --max-time 2 \
  "http://${CONTAINER}:8099/health" >/dev/null 2>&1; then
  echo "Ingress adapter accepted a non-Supervisor source address" >&2
  exit 1
fi

if docker run --rm \
  --network "${NETWORK}" \
  --ip 172.30.32.5 \
  "${INGRESS_IMAGE}" \
  --fail --silent --max-time 2 \
  "http://${CONTAINER}:3000/health" >/dev/null 2>&1; then
  echo "MCPHub port 3000 is reachable from another container" >&2
  exit 1
fi

token_before="$(docker exec "${CONTAINER}" cat /data/secrets/mcphub_tunnel_token)"
[[ -n "${token_before}" ]]

if docker exec "${CONTAINER}" grep -q '"HomeAssistant MCP (official)"' /data/mcphub/mcp_settings.json; then
  echo "Managed Home Assistant MCP server exists while the option is disabled" >&2
  exit 1
fi

# Skills and uploaded MCPB servers live in MCPHub's data/ directory, which
# must be persistent App storage: an App update replaces the container.
python3 - <<'PYZIP' | ingress_curl --fail --silent --show-error --output /dev/null \
  --form "archive=@-;filename=ci-persistence.zip" "http://${CONTAINER}:8099/api/skills"
import io
import sys
import zipfile
buffer = io.BytesIO()
with zipfile.ZipFile(buffer, "w") as archive:
    archive.writestr(
        "ci-persistence/SKILL.md",
        "---\nname: ci-persistence\ndescription: Imported Skills survive App updates.\n---\n\nTest Skill.\n",
    )
sys.stdout.buffer.write(buffer.getvalue())
PYZIP
docker exec "${CONTAINER}" test -f /data/mcphub/app-data/skills/ci-persistence/SKILL.md || {
  echo "Imported Skill was not written to persistent App storage" >&2
  exit 1
}

# Nothing MCPHub keeps may be written to the container layer, which an App
# update discards. Only written paths count, not the directories above them.
# Allowed: temporary files, nginx runtime state, logs and generated config,
# Python bytecode caches, the /data mount point and the /app/data link.
layer_writes="$(docker diff "${CONTAINER}" | awk '$1 != "D" {print $2}' | LC_ALL=C sort \
  | awk 'NR > 1 && index($0, prev "/") != 1 {print prev} {prev = $0} END {if (NR) print prev}' \
  | grep -vE -e '^/(tmp|run|var/run|var/lib/nginx|var/log/nginx)(/|$)' -e '/__pycache__/' \
    -e '^/etc/nginx/conf\.d/mcphub\.conf$' -e '^/(app/data|data)$' || true)"
if [[ -n "${layer_writes}" ]]; then
  echo "Files written outside persistent App storage:" >&2
  printf '%s\n' "${layer_writes}" >&2
  exit 1
fi

docker rm -f "${CONTAINER}" >/dev/null
start_addon
wait_ready

token_after="$(docker exec "${CONTAINER}" cat /data/secrets/mcphub_tunnel_token)"
[[ "${token_before}" == "${token_after}" ]] || {
  echo "Persistent internal bearer token changed after restart" >&2
  exit 1
}

# nginx starts listening on 8099 after MCPHub is ready, so retry the first call.
skills_after="$(ingress_curl --fail --silent --show-error \
  --retry 30 --retry-delay 1 --retry-connrefused \
  "http://${CONTAINER}:8099/api/skills")"
grep -q '"ci-persistence"' <<<"${skills_after}" || {
  echo "Imported Skill was lost when the container was recreated" >&2
  exit 1
}


# An external address is handed to MCPHub as its install base URL and can be
# checked end to end. Here the address is the container's own MCP gateway,
# standing in for a Cloudflare hostname or Tailscale Funnel URL.
docker rm -f "${CONTAINER}" >/dev/null
docker run --rm --volume "${VOLUME}:/data" alpine:3.22 sh -c "cat > /data/options.json <<EOF
{\"tunnel_enabled\":false,\"remote_access\":{\"external_url\":\"http://${CONTAINER}:3001\"}}
EOF"
start_addon
wait_ready
docker exec "${CONTAINER}" grep -q "\"baseUrl\": \"http://${CONTAINER}:3001\"" \
  /data/mcphub/mcp_settings.json || {
  echo "External address was not applied as MCPHub base URL" >&2
  exit 1
}
for _ in $(seq 1 20); do
  if ingress_curl --fail --silent \
    "http://${CONTAINER}:8099/_mcphub_tunnels/api/status" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done
remote_check="$(ingress_curl --fail --silent --show-error \
  -H 'X-MCPHub-Tunnel-Control: 1' \
  "http://${CONTAINER}:8099/_mcphub_tunnels/api/remote/check")"
python3 - "${remote_check}" <<'PYCHECK'
import json
import sys
result = json.loads(sys.argv[1])
assert result["result"] == "reachable", result
PYCHECK

# Level client_sign_in is opt-in. Only then the gateway also serves MCPHub's OAuth
# endpoints and its sign-in page; the dashboard and the management API stay
# Ingress-only and the gateway still never forwards an Ingress identity.
docker rm -f "${CONTAINER}" >/dev/null
docker run --rm --volume "${VOLUME}:/data" alpine:3.22 sh -c 'cat > /data/options.json <<EOF
{"tunnel_enabled":false,"remote_access":{"external_url":"https://mcp.example.com","gateway_access":"client_sign_in"}}
EOF'
start_addon
wait_ready
oauth_binding="$(docker port "${CONTAINER}" 3001/tcp)"
oauth_url="http://127.0.0.1:${oauth_binding##*:}"
curl --fail --silent --output /dev/null --max-time 2 \
  --retry 25 --retry-delay 1 --retry-all-errors "${oauth_url}/health"
# MCPHub 1.3.10 refuses dynamic client registration until its settings were
# saved once, which is what an administrator does in the dashboard.
ingress_curl --fail --silent --show-error --output /dev/null \
  --retry 30 --retry-delay 1 --retry-connrefused \
  --request PUT --header 'Content-Type: application/json' \
  --data '{"oauthServer":{"dynamicRegistration":{"enabled":true}}}' \
  "http://${CONTAINER}:8099/api/system-config"
proxy_secret="$(docker exec "${CONTAINER}" cat /data/secrets/mcphub_ha_ingress_proxy_secret)"
# The forged-identity check below is only meaningful while MCPHub itself
# accepts this secret on the path the gateway serves.
docker exec "${CONTAINER}" curl --fail --silent --max-time 3 \
  --header "X-MCPHub-HA-Proxy-Secret: ${proxy_secret}" \
  http://127.0.0.1:3000/api/auth/user >/dev/null || {
  echo "MCPHub no longer accepts the Ingress identity on /api/auth/user" >&2
  exit 1
}
python3 - "${oauth_url}" "${proxy_secret}" <<'PYOAUTH'
import json
import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

base, proxy_secret = sys.argv[1:3]
public = "https://mcp.example.com"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


opener = urllib.request.build_opener(NoRedirect)


def call(path, data=None, headers=None):
    request = urllib.request.Request(
        base + path,
        data=None if data is None else json.dumps(data).encode(),
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    try:
        with opener.open(request, timeout=15) as response:
            return response.status, response.headers, response.read().decode(errors="replace")
    except urllib.error.HTTPError as error:
        return error.code, error.headers, error.read().decode()


status, _, body = call("/.well-known/oauth-authorization-server")
metadata = json.loads(body)
assert status == 200 and metadata["issuer"] == public, (status, metadata)
for key, path in (("authorization", "authorize"), ("token", "token"),
                  ("userinfo", "userinfo"), ("registration", "register")):
    assert metadata[f"{key}_endpoint"] == f"{public}/oauth/{path}", metadata

for route in ("", "/mcp", "/mcp/home", "/mcp/$smart/home"):
    status, _, body = call("/.well-known/oauth-protected-resource" + route)
    resource = json.loads(body)
    assert status == 200 and resource["resource"] == public + route, (route, status, body)
    assert resource["authorization_servers"] == [public], resource

status, headers, _ = call("/mcp", data={})
assert status == 401, status
assert (f'resource_metadata="{public}/.well-known/oauth-protected-resource/mcp"'
        in headers["WWW-Authenticate"]), headers["WWW-Authenticate"]

status, _, body = call("/oauth/register", data={
    "client_name": "ci-client",
    "redirect_uris": ["https://client.example.com/callback"],
    "grant_types": ["authorization_code", "refresh_token"],
    "response_types": ["code"],
    "token_endpoint_auth_method": "none",
})
assert status == 201, (status, body)
authorize = (
    "/oauth/authorize?response_type=code&client_id=" + json.loads(body)["client_id"]
    + "&redirect_uri=https%3A%2F%2Fclient.example.com%2Fcallback"
    + "&code_challenge=9QiHdXCR7zQK8qe7ufD6o7_JT-588dSxoUNkJs48EjY"
    + "&code_challenge_method=S256&scope=read&resource=https%3A%2F%2Fmcp.example.com%2Fmcp"
)
status, headers, _ = call(authorize)
assert status == 302 and headers["Location"].startswith("/login?returnUrl="), (
    status, headers["Location"])
# A token that is not a valid session must not skip the sign-in either. The
# marker must never reach the App log (checked after this script).
status, headers, _ = call(authorize + "&token=ci-log-marker")
assert status == 302 and headers["Location"].startswith("/login?returnUrl="), status

status, _, page = call("/login")
assert status == 200 and '<div id="root">' in page, status
for asset in re.findall(r'"\./(assets/[^"]+)"', page):
    assert call("/" + asset)[0] == 200, asset
assert call("/public-config")[0] == 200
assert call("/oauth/userinfo")[0] == 401

# Passkey sign-in from the login page: MCPHub binds passkeys to the hostname
# the browser reports, so the challenge must reach it with the Origin intact.
status, _, body = call("/api/auth/passkey/options", data={},
                       headers={"Origin": "https://mcp.example.com"})
assert status == 200 and json.loads(body)["challengeToken"], (status, body)
assert call("/api/auth/passkey/login", data={})[0] == 400
# Managing passkeys stays Ingress-only.
assert call("/api/auth/passkeys")[0] == 404

login = {"username": "admin", "password": "not-the-password"}
assert call("/api/auth/login", data=login)[0] == 401
# Login rate limit of MCPHub's Nginx guide: 1 request per second, burst of 5.
with ThreadPoolExecutor(12) as pool:
    codes = sorted(pool.map(lambda _: call("/api/auth/login", data=login)[0], range(12)))
assert set(codes) == {401, 503} and codes.count(401) <= 6, codes

# The real Ingress secret from a gateway client must be worth nothing.
forged = {
    "X-MCPHub-HA-Proxy-Secret": proxy_secret,
    "X-Remote-User-Id": "injected",
    "X-Remote-User-Name": "injected-admin",
}
assert call("/api/auth/user", headers=forged)[0] == 401
assert call("/api/auth/user")[0] == 401

referer = {"Referer": base + authorize + "&token=ci-log-marker"}
for path in ("/", "/config", "/users", "/settings", "/mcphub-ha-nav.js",
             "/api/settings", "/api/users", "/api/servers", "/api/groups",
             "/api/system-config", "/api/better-auth/user", "/api/auth/register",
             "/api/auth/change-password", "/api/logs/stream?token=ci-log-marker",
             "/oauth/clients", "/oauth/callback", "/oauth/register/ci-client",
             "/.well-known/mcp-marketplace",
             "/.well-known/oauth-protected-resource/api/users",
             "/assets/", "/_mcphub_tunnels/"):
    status = call(path, headers={**forged, **referer})[0]
    assert status == 404, (path, status)
PYOAUTH

# Prints the App log and checks it for the sign-in notice given as argument
# and for the marker that stands in for passwords and tokens.
check_sign_in_log() {
  logs="$(docker logs "${CONTAINER}" 2>&1 || true)"
  printf '%s\n' "${logs}"
  if grep -q 'ci-log-marker' <<<"${logs}"; then
    echo "A password or token from a sign-in request was written to the App log" >&2
    exit 1
  fi
  grep -qF "$1 MCPHub sign-ins. The built-in account admin" <<<"${logs}" || {
    echo "The App log is missing the admin account notice ($1)" >&2
    exit 1
  }
}
check_sign_in_log "Port 3001 now accepts"

# Full access port. The App serves it only while the Supervisor reports a host
# port for 3002/tcp, so a stand-in Supervisor answers that one request. It runs
# together with level client_sign_in, which proves that both configurations
# load side by side.
docker rm -f "${CONTAINER}" >/dev/null
docker run -d --name "${SUPERVISOR}" --network "${NETWORK}" --network-alias supervisor \
  --entrypoint sh "${IMAGE}" -c 'mkdir -p /srv/addons/self && cd /srv &&
printf "%s" "{\"result\":\"ok\",\"data\":{\"network\":{\"3001/tcp\":3001,\"3002/tcp\":3002}}}" \
  > addons/self/info && exec python3 -m http.server 80' >/dev/null
for _ in $(seq 1 20); do
  docker exec "${SUPERVISOR}" python3 -c 'import urllib.request
urllib.request.urlopen("http://127.0.0.1/addons/self/info", timeout=2)' 2>/dev/null && break
  sleep 1
done
start_addon
wait_ready
full_binding="$(docker port "${CONTAINER}" 3002/tcp)"
full_url="http://127.0.0.1:${full_binding##*:}"
oauth_binding="$(docker port "${CONTAINER}" 3001/tcp)"
curl --fail --silent --output /dev/null --max-time 2 \
  --retry 25 --retry-delay 1 --retry-all-errors "${full_url}/health"
python3 - "${full_url}" "http://127.0.0.1:${oauth_binding##*:}" "${proxy_secret}" <<'PYFULL'
import json
import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

full, gateway, proxy_secret = sys.argv[1:4]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


opener = urllib.request.build_opener(NoRedirect)


def call(path, data=None, headers=None, base=full):
    request = urllib.request.Request(
        base + path,
        data=None if data is None else json.dumps(data).encode(),
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    try:
        with opener.open(request, timeout=15) as response:
            return response.status, response.read().decode(errors="replace")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode(errors="replace")


# The dashboard is served like on a native MCPHub installation.
status, page = call("/")
assert status == 200 and '<div id="root">' in page, status
for asset in re.findall(r'"\./(assets/[^"]+)"', page):
    assert call("/" + asset)[0] == 200, asset
assert call("/health")[0] == 200

# The management API answers, but only to a signed-in MCPHub user. The real
# Ingress secret and forged identity headers must be worth nothing.
forged = {
    "X-MCPHub-HA-Proxy-Secret": proxy_secret,
    "X-Remote-User-Id": "injected",
    "X-Remote-User-Name": "injected-admin",
    "X-Remote-User-Display-Name": "Injected Admin",
}
for path in ("/api/servers", "/api/settings", "/api/auth/user"):
    for headers in (None, forged):
        status = call(path, headers=headers)[0]
        assert status in (401, 403), (path, status)

# The tunnel console stays Ingress-only.
for path in ("/_mcphub_tunnels/", "/_mcphub_tunnels/api/status"):
    status = call(path, headers=forged)[0]
    assert status == 404, (path, status)

# The marker stands in for a password and a session token; it must never
# reach the App log (checked after this script).
login = {"username": "admin", "password": "ci-log-marker"}
assert call("/api/auth/login", data=login)[0] == 401
# Login rate limit of MCPHub's Nginx guide: 1 request per second, burst of 5.
with ThreadPoolExecutor(12) as pool:
    codes = sorted(pool.map(lambda _: call("/api/auth/login", data=login)[0], range(12)))
assert set(codes) == {401, 503} and codes.count(401) <= 6, codes
# Spellings that Express treats as the same route share the limit.
for variant in ("/api/auth/login/", "/API/auth/login"):
    with ThreadPoolExecutor(12) as pool:
        codes = sorted(pool.map(lambda _: call(variant, data=login)[0], range(12)))
    assert 503 in codes, (variant, codes)
referer = {"Referer": full + "/oauth/authorize?token=ci-log-marker"}
assert call("/?token=ci-log-marker", headers=referer)[0] == 200

# Port 3001 keeps its own, narrower rules next to the full access port.
for path in ("/", "/api/servers", "/api/settings", "/_mcphub_tunnels/"):
    status = call(path, headers=forged, base=gateway)[0]
    assert status == 404, (path, status)
assert call("/login", base=gateway)[0] == 200
PYFULL
check_sign_in_log "Ports 3001 and 3002 now accept"

if grep -Eiq 'uncaught exception|unhandled rejection|FATAL|migration failed|SQLITE_CORRUPT' <<<"${logs}"; then
  echo "Critical error pattern found in MCPHub logs" >&2
  exit 1
fi

printf '%s\n' "MCPHub container integration test passed"