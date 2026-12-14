#!/usr/bin/env bash
# Run on a disposable CI Docker host, with the freshly built image loaded.
set -euo pipefail
tests="$(cd "$(dirname "$0")" && pwd)"
cleanup() {
    result=$?
    if [[ "$result" -ne 0 ]]; then
        docker logs calibre-aio-boot || true
        docker logs calibre-aio-supervisor || true
    fi
    docker rm -f calibre-aio-boot calibre-aio-supervisor >/dev/null 2>&1 || true
    docker network rm calibre-aio-boot-net >/dev/null 2>&1 || true
    docker volume rm calibre-aio-boot-data calibre-aio-boot-share >/dev/null 2>&1 || true
    exit "$result"
}
trap cleanup EXIT
docker network create --subnet 172.30.32.0/24 calibre-aio-boot-net
docker volume create calibre-aio-boot-data
docker volume create calibre-aio-boot-share
docker run --rm --entrypoint bash -v calibre-aio-boot-data:/data \
    -v "$tests:/aio-tests:ro" calibre-aio:test -c \
    'cp /aio-tests/boot-options.json /data/options.json; chmod 600 /data/options.json'
docker run -d --name calibre-aio-supervisor --network calibre-aio-boot-net \
    --network-alias supervisor --ip 172.30.32.2 --entrypoint python3 \
    -v "$tests:/aio-tests:ro" calibre-aio:test /aio-tests/fake_supervisor.py
docker run -d --name calibre-aio-boot --network calibre-aio-boot-net --ip 172.30.32.3 \
    -e SUPERVISOR_TOKEN=ci-fixture-only \
    -v calibre-aio-boot-data:/data -v calibre-aio-boot-share:/share \
    -v "$tests:/aio-tests:ro" calibre-aio:test
probe() {
    docker exec -e AIO_PROBE_HOST=calibre-aio-boot calibre-aio-supervisor \
        python3 /aio-tests/probe_container.py
    docker exec calibre-aio-boot python3 -c \
        'import urllib.request, urllib.error
try:
    urllib.request.urlopen("http://127.0.0.1:8084/")
except urllib.error.HTTPError as error:
    assert error.code == 403
else:
    raise AssertionError("Non-Supervisor peer was accepted")'
    docker exec calibre-aio-boot test -L /config
    docker exec calibre-aio-boot test -f /data/config/app.db
    docker exec calibre-aio-boot sh -c \
        'test "$(readlink /data/config/processed_books)" = /share/calibre-aio/processed'
    docker exec calibre-aio-boot sh -c \
        'test "$(readlink /data/shelfmark-audiobooks)" = /share/calibre-aio/audiobooks'
    docker exec calibre-aio-boot test -f /calibre-library/metadata.db
    docker exec calibre-aio-boot /command/s6-setuidgid abc \
        python3 /opt/ha-cwa/library_permissions.py check
}
probe
# Exercise the actual unprivileged watcher, not a root-run ingest processor.
docker exec calibre-aio-boot /command/s6-setuidgid abc env 'AIO_SSO_OPTIONS={"enabled":true}' \
    /app/shelfmark/.venv/bin/python /aio-tests/probe_delivery.py
wait_for_book() {
    docker exec calibre-aio-boot python3 -c \
        'import sqlite3,time
for attempt in range(120):
    with sqlite3.connect("/calibre-library/metadata.db") as db:
        found=db.execute("SELECT id FROM books WHERE title = ?", ("Calibre AIO Smoke Book",)).fetchone()
    if found: break
    time.sleep(1)
else: raise AssertionError("Watcher did not import the Shelfmark-delivered EPUB")'
}
wait_for_book
# CWA's post-import follow-up calls its internal endpoints past the SSO layer.
for attempt in $(seq 1 60); do
    if docker logs calibre-aio-boot 2>&1 | grep -E 'follow-up endpoint .* returned'; then
        echo 'CWA internal follow-up calls were rejected' >&2
        exit 1
    fi
    docker logs calibre-aio-boot 2>&1 | grep -q 'Post-batch follow-up completed' && break
    [[ "$attempt" -lt 60 ]] || { echo 'CWA post-import follow-up did not complete' >&2; exit 1; }
    sleep 2
done

docker exec calibre-aio-boot sh -c 'printf persistent > /data/config/boot-probe'
# Model an existing library left root-owned by an earlier app version.
docker exec calibre-aio-boot chown root:root /calibre-library/metadata.db
docker restart calibre-aio-boot
probe
wait_for_book
docker exec calibre-aio-boot grep -qx persistent /data/config/boot-probe

# A default installation must boot safely, rather than loop on an empty admin.
docker exec calibre-aio-boot python3 -c \
    'import json; p="/data/options.json"; d=json.load(open(p)); d["sso"]["admin_username"]=""; open(p,"w").write(json.dumps(d))'
docker restart calibre-aio-boot
docker exec calibre-aio-supervisor python3 -c \
    'import json,time,urllib.request,urllib.error
for attempt in range(120):
    try:
        root=urllib.request.urlopen("http://calibre-aio-boot:8084/").read()
        request=urllib.request.Request("http://calibre-aio-boot:8084/shelfmark/api/auth/check",headers={"X-Remote-User-Id":"a"*32,"X-Remote-User-Name":"ha_admin","X-Remote-User-Groups":"system-admin"})
        auth=json.load(urllib.request.urlopen(request))
        assert b"data-setup-required=\"true\"" in root
        assert b"src=\"about:blank\"" in root
        assert auth["is_admin"] is False
        break
    except (OSError,AssertionError): time.sleep(1)
else: raise AssertionError("Empty-admin setup did not become ready")'
echo 'Real /init first boot and restart passed with persistent storage and production ingress ACL'
