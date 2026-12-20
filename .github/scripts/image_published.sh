#!/usr/bin/env bash
# Usage: image_published.sh <image:tag> <source tree label> <source tree>
# Prints "true" when the tag is published from exactly this source tree and
# "false" when the tag does not exist. Everything else fails: exit 2 for a tag
# built from another source, which must never be replaced, and exit 1 for a
# registry or network error, which must never look like a missing tag.
set -euo pipefail

image="$1" label="$2" tree="$3"
errors="$(mktemp)"
trap 'rm -f "$errors"' EXIT

if existing="$(docker buildx imagetools inspect "$image" \
  --format "{{index .Image.Config.Labels \"${label}\"}}" 2>"$errors")"; then
  [[ "$existing" == "$tree" ]] || { echo "Refusing to replace an existing release: ${image}" >&2; exit 2; }
  echo true
elif grep -qF "${image}: not found" "$errors"; then
  echo false
else
  echo "Cannot check ${image}: $(cat "$errors")" >&2
  exit 1
fi
