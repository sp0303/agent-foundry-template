#!/usr/bin/env bash
# Fetch and subset the fonts, then shoot the mockups and build the three sheets.
# UNTESTED: written in a session with no shell. Run: bash render.sh
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT=/home/user/agent-foundry-template/.worktrees/vachandesk-look/apps/vachandesk/design/directions
mkdir -p "$OUT/assets"
cd "$HERE"
[ -d venv ] || python3 -m venv venv
venv/bin/pip install -q fonttools brotli pillow

LATIN='U+0020-007E,U+00A0-00FF,U+2013-2014,U+2018-2019,U+201C-201D,U+2022,U+2026,U+2212'

font() { # package short-name
  local dir latin ext
  dir="$(mktemp -d "$HERE/pkg.XXXXXX")"
  (cd "$dir" && npm pack -q "@fontsource-variable/$1" >/dev/null && tar -xzf ./*.tgz)
  for axis in standard wdth wght; do
    latin="$dir/package/files/$1-latin-$axis-normal.woff2"
    ext="$dir/package/files/$1-latin-ext-$axis-normal.woff2"
    [ -f "$latin" ] && break
  done
  venv/bin/python -I -m fontTools.subset "$latin" --unicodes="$LATIN" --layout-features+=tnum,lnum --flavor=woff2 --output-file="$OUT/assets/$2-latin.woff2"
  venv/bin/python -I -m fontTools.subset "$ext" --unicodes=U+20B9 --layout-features+=tnum,lnum --flavor=woff2 --output-file="$OUT/assets/$2-rupee.woff2"
  cp "$dir/package/LICENSE" "$OUT/assets/$2-LICENSE.txt"
  venv/bin/python -I - "$OUT/assets/$2" <<'PY'
import sys
from fontTools.ttLib import TTFont
base = sys.argv[1]
rupee = TTFont(base + "-rupee.woff2").getBestCmap()
f = TTFont(base + "-latin.woff2")
tags = {r.FeatureTag for r in f["GSUB"].table.FeatureList.FeatureRecord} if "GSUB" in f else set()
widths = {f["hmtx"][f.getBestCmap()[ord(c)]][0] for c in "0123456789"}
print(base.rsplit("/", 1)[-1], "| rupee:", 0x20B9 in rupee, "| tnum feature:", "tnum" in tags, "| digits already equal width:", len(widths) == 1)
PY
}

font ibm-plex-sans plex
font anek-latin anek
font source-serif-4 serif
font source-sans-3 sans

NODE_PATH="$(npm root -g)" node sheets.cjs "$OUT"

venv/bin/python -I - "$OUT" <<'PY'
import os, sys
from PIL import Image
for d in "abc":
    p = f"{sys.argv[1]}/sheet-{d}.png"
    im = Image.open(p).convert("RGB")
    scale = 1.0
    while True:
        small = im.resize((int(im.width * scale), int(im.height * scale)), Image.LANCZOS)
        small.quantize(256, dither=Image.Dither.NONE).save(p, optimize=True)
        if os.path.getsize(p) < 1_500_000:
            break
        scale *= 0.9
    print(p, os.path.getsize(p), "bytes, scaled", round(scale, 2))
PY
