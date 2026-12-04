# Third-party components

This Home Assistant wrapper includes third-party software.

## Proton Mail Bridge

- Project: https://github.com/ProtonMail/proton-bridge
- Version currently packaged: 3.27.2 (release tag commit 3e9f85aa3c676a573b64b1d90829970ded26dbfa)
- License: GNU General Public License v3.0, see `LICENSE-PROTON-BRIDGE`
- amd64 uses the binary from Proton's release package (GitHub release asset).
  aarch64 is compiled from the same release tag with Proton's `make build-nogui` target, the approach of
  https://github.com/excavador/proton-bridge. The web UI talks to Bridge through
  Python stubs generated from Bridge's `bridge.proto`.

## Debian packages

- Project: https://www.debian.org
- Version currently packaged: Debian 13 (trixie) packages `pass`, `gnupg`, `socat`,
  `python3-grpcio` and `python3-protobuf`
- License: the license of each package, listed in `/usr/share/doc/<package>/copyright` in the image

The MIT license in this App directory applies to the wrapper code maintained here.
Third-party components retain their own licenses and copyright notices.
