"""Builds design/screens/*.html and design/components.html from design/screens/src.
Needs Jinja2, which the app already uses. Run: python design/tools/build.py
The pages are plain files: they open from disk, without a server."""
import re
import sys
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

DESIGN = Path(__file__).resolve().parent.parent
SRC = DESIGN / "screens" / "src"
OUT = DESIGN / "screens"

env = Environment(loader=FileSystemLoader(SRC), autoescape=True, undefined=StrictUndefined,
                  trim_blocks=True, lstrip_blocks=True)
SPRITE = (DESIGN / "icons.svg").read_text(encoding="utf-8")


def build(name):
    html = env.get_template(name).render(sprite=SPRITE, page=name[:-5])
    html = re.sub(r"\n\s*\n+", "\n", html)
    used = set(re.findall(r'href="#(i-[a-z-]+)"', html))
    known = set(re.findall(r'<symbol id="(i-[a-z-]+)"', SPRITE))
    if used - known:
        sys.exit(f"{name}: no such icon: {', '.join(sorted(used - known))}")
    html = re.sub(r'<symbol id="(i-[a-z-]+)".*?</symbol>\n?',
                  lambda m: m[0] if m[1] in used else "", html, flags=re.S)
    target = (DESIGN if name == "components.html" else OUT) / name
    if name == "components.html":
        html = html.replace('href="../', 'href="')
    target.write_text(html, encoding="utf-8", newline="\n")
    return target.name


if __name__ == "__main__":
    wanted = sys.argv[1:] or [p.name for p in sorted(SRC.glob("*.html")) if not p.name.startswith("_")]
    print("\n".join(build(name) for name in wanted))
