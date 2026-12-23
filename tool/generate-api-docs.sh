#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORKSPACE="$(cd "$ROOT/.." && pwd)"

CAMPC="${CAMPC:-$WORKSPACE/dev/bin/campc}"
DEV_ROOT="${CAMP_DEV_ROOT:-$WORKSPACE/dev}"
OUTPUT_ROOT="${CAMP_API_SRC:-$ROOT/api-src}"

if [ ! -x "$CAMPC" ]; then
	echo "error: campc was not found or is not executable: $CAMPC" >&2
	echo "set CAMPC=/path/to/campc to use a different compiler." >&2
	exit 1
fi

mkdir -p "$OUTPUT_ROOT/stdlib"
"$CAMPC" --version > "$OUTPUT_ROOT/campc-version.txt"

tmp="$(mktemp "${TMPDIR:-/tmp}/camp-api-docs.XXXXXX")"
cleanup() {
	rm -f "$tmp"
}
trap cleanup EXIT

generate_metadata() {
	local output="$1"
	shift

	"$CAMPC" dump metadata "$@" > "$tmp"
	python3 - "$tmp" <<'PY'
import json
import sys
from pathlib import Path

data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
if data.get("format") != "camp.metadata":
    raise SystemExit("metadata output did not use format 'camp.metadata'")
if data.get("version") not in (1, 2):
    raise SystemExit(f"unsupported metadata version: {data.get('version')}")
PY
	cp "$tmp" "$output"
}

generate_metadata "$OUTPUT_ROOT/stdlib/std_api.json" \
	"$DEV_ROOT/lib/std/src/"*.camp \
	--metadata public \
	--nostdlib \
	--declare STD_FILE \
	--declare STD_TIMER \
	--declare STD_PLATFORM_HOOKS \
	--configure STD_FILE=true \
	--configure STD_TIMER=true \
	--configure STD_PLATFORM_HOOKS=false

PACKAGE_ROOT="${CAMP_PACKAGE_ROOT:-$WORKSPACE/pkg.camplang.org}"
if [ -d "$PACKAGE_ROOT" ]; then
	for package in ext-json ext-argparser ext-ansiterm; do
		if [ -d "$PACKAGE_ROOT/$package/src" ]; then
			metadata_name="${package//-/_}_api.json"
			mkdir -p "$OUTPUT_ROOT/packages/$package"
			generate_metadata "$OUTPUT_ROOT/packages/$package/$metadata_name" \
				"$PACKAGE_ROOT/$package/src/"*.camp \
				--metadata public
		fi
	done
fi

echo "generated API metadata in $OUTPUT_ROOT"
