FROM docker.io/triliumnext/trilium:v0.108.1

ARG BUILD_VERSION
ARG BUILD_ARCH

LABEL \
    io.hass.name="Trilium Notes" \
    io.hass.description="Hierarchical note-taking application" \
    io.hass.version="${BUILD_VERSION}" \
    io.hass.type="app" \
    io.hass.arch="${BUILD_ARCH}" \
    org.opencontainers.image.source="https://github.com/HyperCriSiS/Home-Assistant-Apps" \
    org.opencontainers.image.version="${BUILD_VERSION}"

# Applies the App options, then runs the upstream start script.
COPY rootfs/ /
CMD ["sh", "/usr/local/bin/ha-start.sh"]
