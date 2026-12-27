#!/usr/bin/env python3
"""Check that agents, skills and the sync list fit together. Standard library only."""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOLS = {"Read", "Grep", "Glob", "Edit", "Write", "Bash", "Skill", "WebFetch", "WebSearch"}
READ_ONLY = {"qa-reviewer", "security-engineer"}
SKIP = ("modern-web/guides/", "systematic-debugging/", "frontend-design/", "secure-web-review/references/")


def header(path):
    found = re.match(r"---\n(.*?)\n---\n", path.read_text(encoding="utf-8"), re.S)
    if not found:
        return None
    fields, last = {}, None
    for line in found.group(1).splitlines():
        item = re.match(r"\s+- (.+)", line)
        if item and last:
            fields[last] = (fields[last] or []) + [item.group(1).strip()]
        elif ":" in line:
            last, value = line.split(":", 1)
            fields[last] = value.strip()
    return fields


def main():
    bad = []
    skills = {}
    for path in sorted((ROOT / ".claude/skills").glob("*/SKILL.md")):
        fields = header(path) or {}
        name = path.parent.name
        skills[name] = path
        if fields.get("name") != name:
            bad.append(f"{name}: header name is {fields.get('name')!r}")
        if not 40 <= len(fields.get("description", "")) <= 1024:
            bad.append(f"{name}: description missing, too short or over 1024 characters")
    used = set()
    for path in sorted((ROOT / ".claude/agents").glob("*.md")):
        fields = header(path) or {}
        if fields.get("name") != path.stem:
            bad.append(f"{path.stem}: header name is {fields.get('name')!r}")
        tools = {t.strip() for t in fields.get("tools", "").split(",") if t.strip()}
        if not tools or tools - TOOLS:
            bad.append(f"{path.stem}: unknown or missing tools {sorted(tools - TOOLS)}")
        if path.stem in READ_ONLY and tools & {"Edit", "Write"}:
            bad.append(f"{path.stem}: a reviewer must not be able to edit")
        wanted = fields.get("skills") or []
        used.update(wanted)
        bad += [f"{path.stem}: no skill called {s}" for s in wanted if s not in skills]
        if wanted and "Skill" not in tools:
            bad.append(f"{path.stem}: has skills but not the Skill tool")
    # Every file a skill or agent names must exist.
    for path in [*(ROOT / ".claude/skills").rglob("*.md"), *(ROOT / ".claude/agents").glob("*.md"), *(ROOT / ".claude/commands").glob("*.md")]:
        place = path.relative_to(ROOT).as_posix()
        if any(s in place for s in SKIP):
            continue
        for ref in re.findall(r"(?:\.claude/skills/)?[\w-]+/(?:scripts|references)/[\w.-]+\.\w+|(?<![\w/])references/[\w.-]+\.\w+", path.read_text(encoding="utf-8")):
            near = path.parent if path.name == "SKILL.md" else path.parent.parent
            if not any((base / ref).exists() for base in (ROOT, ROOT / ".claude/skills", near)):
                bad.append(f"{place}: names {ref}, which does not exist")
    guides = {p.stem for p in (ROOT / ".claude/skills/modern-web/guides").rglob("*.md")}
    for place in ("modern-web/SKILL.md", "product-ui/references/app-patterns.md"):
        text = (ROOT / ".claude/skills" / place).read_text(encoding="utf-8")
        named = re.findall(r"`([a-z]+(?:-[a-z]+)+)`", text)
        bad += [f"{place}: no guide called {n}" for n in named if n not in guides | set(skills) | {"light-dark", "field-sizing"}]
    listed = (ROOT / "scripts/sync-foundry.sh").read_text(encoding="utf-8").split("SYNCED_PATHS=(")[1].split(")")[0].split()
    bad += [f"sync list: {p} does not exist" for p in listed if not (ROOT / p).exists()]
    print("\n".join(bad) or f"ok: {len(skills)} skills, {len(list((ROOT / '.claude/agents').glob('*.md')))} agents")
    unused = sorted(set(skills) - used - {"systematic-debugging"})
    if unused:
        print("not preloaded by any agent:", ", ".join(unused))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
