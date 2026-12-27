#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 2 ]]; then
  echo "usage: verify-release.sh TAG OWNER/REPO" >&2
  exit 2
fi
error_file="$(mktemp)"
trap 'rm -f "$error_file"' EXIT
for attempt in {1..12}; do
  if gh release verify "$1" --repo "$2" --format json 2> "$error_file"; then
    exit 0
  fi
  cat "$error_file" >&2
  if ! { grep -q '^no attestations for tag ' "$error_file" \
      || grep -Fxq "no attestations found for release $1 in ${2#*/}" "$error_file" \
      || grep -Fxq "no attestations found for release $1 in $2" "$error_file"; } \
      || [[ "$attempt" -eq 12 ]]; then
    exit 1
  fi
  echo "Native release attestation not available yet; waiting 10 seconds (attempt $attempt/12)." >&2
  sleep 10
done
