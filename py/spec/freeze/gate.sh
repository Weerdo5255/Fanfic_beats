#!/usr/bin/env bash
# The freeze gate of design 11.3: checks one index.html for the review fixes the goldens depend on.
# Usage: bash gate.sh <index.html>     prints one line per fix: PASS or FAIL with the evidence.
set -u
f=${1:?index.html}
say() { printf '%-4s %s  %s\n' "$1" "$2" "$3"; }

# P15: engLimits takes the text, scales by a CJK-aware characters-per-token value, and every call passes a text
calls=$(grep -o 'engLimits([^)]*)' "$f" | grep -v '^engLimits(eng' | sort -u | tr '\n' ' ')
untexted=$(grep -o 'engLimits([^),]*)' "$f" | grep -v '^engLimits(eng' | wc -l)
if grep -q 'function engLimits(eng, text)' "$f" && grep -q 'charsPerToken(text)' "$f" \
   && grep -q 'u3000-\\u30ff\\u3400-\\u9fff\\uac00-\\ud7af\\uf900-\\ufaff\\uff00-\\uffef' "$f" && [ "$untexted" -eq 0 ]; then
  say P15 PASS "calls: $calls"
else
  say P15 FAIL "calls: $calls"
fi

# P17: the partial-window re-ask of 2.6
n=$(grep -c 'Beat matches came back for only some events' "$f")
[ "$n" -ge 1 ] && say P17 PASS "re-ask text found $n time(s)" || say P17 FAIL "re-ask text not found"

# P18: llmExtract keeps an empty part as a gap instead of throwing, and jobAnalyse writes the job note of 4.9
body=$(awk '/^async function llmExtract\(/,/^}/' "$f")
throws=$(printf '%s\n' "$body" | grep -c 'No beats came back for part')
gaps=$(printf '%s\n' "$body" | grep -c 'cp.gaps')
note=$(grep -c 'no beats came back for part ${gaps.join' "$f")
if [ "$throws" -eq 0 ] && [ "$gaps" -ge 1 ] && [ "$note" -ge 1 ]; then
  say P18 PASS "llmExtract: no throw, $gaps line(s) with cp.gaps; job note found"
else
  say P18 FAIL "llmExtract throws: $throws, cp.gaps lines: $gaps, job note: $note"
fi

# P23: the print figure of 9.2 in buildHtml
n=$(grep -c 'class="prt"' "$f")
[ "$n" -ge 1 ] && say P23 PASS 'class="prt" found' || say P23 FAIL 'class="prt" not found'
