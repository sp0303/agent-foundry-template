#!/bin/sh
# Fetch OFL fonts, subset them into design/directions/assets/ with their licences.
set -e
S=/tmp/claude-0/s/236134186299/scratchpad/look-smriti
A=/home/user/agent-foundry-template/.worktrees/smriticare-look/apps/smriticare/design/directions/assets
mkdir -p "$S/pk" "$A"
[ -x "$S/venv/bin/pyftsubset" ] || { python3 -m venv "$S/venv"; "$S/venv/bin/pip" install -q fonttools brotli; }
LATIN="U+0020-007E,U+00A0-00FF,U+2013,U+2014,U+2018,U+2019,U+201C,U+201D,U+2022,U+2026,U+20B9,U+2212"
DEVA="U+0900-097F,U+200C,U+200D,U+25CC"
get() { # package, file pattern, output name, unicodes
  d="$S/pk/$1"; mkdir -p "$d"
  (cd "$d" && timeout 50 npm pack "@fontsource-variable/$1" --silent >/dev/null && tar -xzf ./*.tgz)
  f=$(ls "$d"/package/files/$2 | head -1)
  "$S/venv/bin/pyftsubset" "$f" --unicodes="$4" --flavor=woff2 --layout-features='*' --output-file="$A/$3.woff2"
  cp "$d/package/LICENSE" "$A/$3.LICENSE.txt"
  echo "$3 $(wc -c < "$A/$3.woff2") bytes"
}
get atkinson-hyperlegible-next '*-latin-wght-normal.woff2' atkinson "$LATIN"
get anek-latin '*-latin-standard-normal.woff2' anek-latin "$LATIN"
get anek-devanagari '*-devanagari-standard-normal.woff2' anek-deva "$DEVA"
get bricolage-grotesque '*-latin-wght-normal.woff2' bricolage "$LATIN"
get noto-sans-devanagari '*-devanagari-wght-normal.woff2' noto-deva "$DEVA"
