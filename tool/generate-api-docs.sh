#!/usr/bin/env bash
# Writes the API JSON in api-src/ from a Camp release.
#
#   CAMP_RELEASE  the unpacked release archive for this machine
#   CAMP_SOURCE   a checkout of the compiler's repository at the commit that the release's VERSION file names
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUTPUT_ROOT="${CAMP_API_SRC:-$ROOT/api-src}"
: "${CAMP_RELEASE:?set CAMP_RELEASE to the folder of an unpacked Camp release}"
: "${CAMP_SOURCE:?set CAMP_SOURCE to a checkout of the release commit}"

CAMPC="$CAMP_RELEASE/bin/campc"
CONVERT="$ROOT/tool/api-docs/convert_api.py"
unset CAMP_HOME

tmp="$(mktemp -d "${TMPDIR:-/tmp}/camp-api-docs.XXXXXX")"
trap 'rm -rf "$tmp"' EXIT

mkdir -p "$OUTPUT_ROOT/stdlib"
version="$("$CAMPC" --version)"
# The pages show the release, without the commit that follows it.
printf '%s\n' "${version%%+*}" > "$OUTPUT_ROOT/campc-version.txt"
python3 "$CONVERT" "$CAMPC" "$CAMP_RELEASE/lib/std/std.wir" "$OUTPUT_ROOT/stdlib/std_api.json"

for package in ext-json ext-argparser ext-ansiterm; do
	metadata_name="${package//-/_}_api.json"
	mkdir -p "$OUTPUT_ROOT/packages/$package"
	"$CAMPC" build "$CAMP_SOURCE/projects/$package/package.campbuild" --output "$tmp/$package.wir"
	python3 "$CONVERT" "$CAMPC" "$tmp/$package.wir" "$OUTPUT_ROOT/packages/$package/$metadata_name"
done

echo "generated API metadata in $OUTPUT_ROOT"
