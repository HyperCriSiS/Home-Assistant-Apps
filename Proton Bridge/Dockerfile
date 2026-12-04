# Proton Mail Bridge for Home Assistant.
#
# Proton ships Bridge for Linux only as an amd64 package. amd64 therefore uses
# the binary from that release package (a GitHub release asset); aarch64 builds
# the same release tag from Proton's source with Proton's headless
# `make build-nogui` target, following the recipe of
# https://github.com/excavador/proton-bridge. Both run the same version.
#
# Kept current by .github/scripts/update_proton_bridge.py. By hand: change all
# three values (sha256 of the release .deb, commit of the release tag) and add
# a changelog entry. Debian packages are not version pinned (DL3008): the
# pinned base images fix the release and its security updates apply.
ARG BRIDGE_VERSION=3.27.2
ARG BRIDGE_COMMIT=3e9f85aa3c676a573b64b1d90829970ded26dbfa
ARG BRIDGE_DEB_SHA256=cf08332dcc4a332c3592476855e2007e6daadbcdac11fab6af83470a3255a8dc

# The release source, checked against the pinned commit. aarch64 compiles it;
# both architectures take the gRPC interface definition for the web UI from it.
FROM golang:1.26.7-trixie@sha256:978084e7adea0904b6d76cbc9afcb9baeed6ee170eecdc8866566aaa9f22ad0c AS source
ARG BRIDGE_VERSION
ARG BRIDGE_COMMIT
WORKDIR /src
# utils/get_revision.sh reads the version from git, so this is a clone of the tag.
RUN git clone --depth 1 --branch "v${BRIDGE_VERSION}" https://github.com/ProtonMail/proton-bridge.git . \
 && test "$(git rev-parse HEAD)" = "${BRIDGE_COMMIT}"

FROM source AS bridge-arm64
ARG BRIDGE_VERSION
# CGO links libfido2, libcbor and libssl; the secret service backend is always
# compiled in and needs libsecret even though the App uses `pass`.
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get install -y --no-install-recommends libfido2-dev libcbor-dev libssl-dev libsecret-1-dev \
 && rm -rf /var/lib/apt/lists/*
# build-nogui also builds the desktop launcher; only `bridge` is the application.
# Without BRIDGE_APP_VERSION the Makefile reports the release as "<version>+git".
RUN make build-nogui BRIDGE_APP_VERSION="${BRIDGE_VERSION}" \
 && install -m 0755 bridge /usr/local/bin/bridge

FROM debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0 AS bridge-amd64
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
ARG BRIDGE_VERSION
ARG BRIDGE_DEB_SHA256
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*
RUN curl -fsSL -o /tmp/bridge.deb \
      "https://github.com/ProtonMail/proton-bridge/releases/download/v${BRIDGE_VERSION}/protonmail-bridge_${BRIDGE_VERSION}-1_amd64.deb" \
 && echo "${BRIDGE_DEB_SHA256}  /tmp/bridge.deb" | sha256sum -c - \
 && dpkg-deb --fsys-tarfile /tmp/bridge.deb | tar -xO ./usr/lib/protonmail/bridge/bridge > /usr/local/bin/bridge \
 && chmod 0755 /usr/local/bin/bridge \
 && rm /tmp/bridge.deb

# hadolint ignore=DL3006
FROM bridge-${TARGETARCH} AS bridge

# Python stubs for Bridge's gRPC interface, generated with the protoc and gRPC
# plugin of the same Debian release as the runtime's python3-grpcio.
FROM debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0 AS stubs
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get install -y --no-install-recommends protobuf-compiler protobuf-compiler-grpc libprotobuf-dev \
 && rm -rf /var/lib/apt/lists/*
COPY --from=source /src/internal/frontend/grpc/bridge.proto /proto/bridge.proto
RUN mkdir /stubs \
 && protoc -I /proto -I /usr/include --python_out=/stubs --grpc_out=/stubs \
      --plugin=protoc-gen-grpc=/usr/bin/grpc_python_plugin /proto/bridge.proto

FROM debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0
ARG BRIDGE_VERSION
ARG BUILD_VERSION=dev
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
LABEL io.hass.type="app" \
      io.hass.version="${BUILD_VERSION}" \
      org.opencontainers.image.title="Proton Bridge" \
      org.opencontainers.image.licenses="MIT AND GPL-3.0-or-later"

# pass and gnupg form the local keychain that holds Bridge's vault key; socat
# makes Bridge's loopback listeners reachable from Home Assistant.
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates gnupg pass socat tini python3 python3-grpcio python3-protobuf \
      libsecret-1-0 libfido2-1 libcbor0.10 libglib2.0-0t64 libssl3t64 \
 && rm -rf /var/lib/apt/lists/*

COPY --from=bridge /usr/local/bin/bridge /usr/local/bin/bridge
COPY --from=stubs /stubs /app/
COPY run.sh /usr/local/bin/run.sh
COPY ui/ /app/
RUN chmod 0755 /usr/local/bin/run.sh \
 && /usr/local/bin/bridge --version | grep -F "${BRIDGE_VERSION}"

# tini forwards the stop signal to the web UI and reaps gpg-agent and socat.
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["/usr/local/bin/run.sh"]
