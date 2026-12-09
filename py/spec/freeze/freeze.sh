#!/usr/bin/env bash
# Freezes the goldens of design 11.3 from fix3 at 3e0c07b (the copies in src/) into out/, and with --install copies
# them, the patched index.html copies and their diffs into <repo>/tests/golden/.
# Usage: bash freeze.sh <repo> [--install]
#   <repo>  the Python port checkout: DESIGN.md feeds strings/fates.json, tests/test_jscompat.py is checked against
#           the jscompat value table.
# Needs Node 22 and acorn/acorn-walk (strings-harness/extract.mjs). Each harness reads its index.html default:
# src/index.html, or patched/index.p15-p18.html (llm-harness), or patched/index.p23.html (exports-harness).
set -euo pipefail
repo=${1:?repo}
here=$(cd "$(dirname "$0")" && pwd)
spec=$(dirname "$here")
out=$here/out
export TZ=UTC LANG=en_US.UTF-8

python3 "$here/make_patched.py"
for f in src/index.html patched/index.p15-p18.html patched/index.p23.html; do
  echo "gate: $f"
  bash "$here/gate.sh" "$here/$f"
done

mkdir -p "$out"/{quickscore,map,exports,llm,tabs,core,jscompat,constants,strings}
cd "$spec/quickscore_harness"
python3 gen.py 1 60 "$out/quickscore/cases_seed1.json"
node run_js.mjs "$out/quickscore/cases_seed1.json" "$out/quickscore/golden_seed1.json"
cd "$spec/map-harness"
OUT_DIR="$out/map" node replay.mjs
cp golden-chrome.json overpass-metrics.json "$out/map/"          # Chrome measurements, carried over (SOURCE.md)
cd "$spec/exports-harness"
OUT_DIR="$out/exports" node golden.mjs
cd "$spec/tabs-harness"
OUT_DIR="$out/tabs" node golden.mjs
cd "$spec/core-harness"
OUT_DIR="$out/core" node core.mjs
cd "$spec/llm-harness"
node golden.mjs > "$out/llm/golden.json"
node schemas.mjs > "$out/llm/sch.json"
node listing.mjs > "$out/llm/listing.json"
cd "$spec/jscompat-harness"
python3 check_cases.py "$repo"
node stringify.mjs > "$out/jscompat/stringify.json"
cd "$spec/constants-harness"
node shared.mjs > "$out/constants/shared.json"
cd "$spec/strings-harness"
node extract.mjs > "$out/strings/fix3-literals.json"
python3 fates.py "$repo/docs/port/DESIGN.md" "$out/strings/fix3-literals.json" > "$out/strings/fates.json"

if [ "${2:-}" = --install ]; then
  dest=$repo/tests/golden
  for d in quickscore map exports llm tabs core jscompat constants strings; do
    mkdir -p "$dest/$d"
    cp "$out/$d"/*.json "$dest/$d/"
  done
  mkdir -p "$dest/patched"
  cp "$here"/patched/*.html "$here"/patches/*.diff "$dest/patched/"
fi
(cd "$out" && sha256sum */*.json)
