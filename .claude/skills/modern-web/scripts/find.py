#!/usr/bin/env python3
"""Find a modern-web guide by keyword. Offline, standard library only.

    find.py "confirm dialog"        best matches, with file paths
    find.py --list [category]       every guide, or one category
"""
import json
import pathlib
import re
import sys

GUIDES = pathlib.Path(__file__).resolve().parent.parent / "guides"
SAME = {"modal": "dialog", "popup": "popover", "dropdown": "menu", "nav": "navigation", "navbar": "navigation",
        "colour": "color", "colours": "color", "colors": "color", "sheet": "drawer", "alert": "toast",
        "animation": "motion", "animate": "motion", "font": "typography", "fonts": "typography",
        "loading": "skeleton", "picker": "select", "autosuggest": "combobox"}


def words(text):
    found = set()
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        word = word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word
        found |= {word, SAME.get(word, word)}
    return found


def path(guide):
    return GUIDES / guide["category"] / f"{guide['id']}.md"


def show(guide):
    print(f"{path(guide)}\n    {guide['description'][:220]}")


def main(argv):
    guides = json.loads((GUIDES / "index.json").read_text(encoding="utf-8"))
    if argv[:1] == ["--list"]:
        chosen = [g for g in guides if not argv[1:] or g["category"] == argv[1]]
        for guide in chosen:
            print(f"{guide['category']}/{guide['id']}")
        return 0 if chosen else 1
    asked = words(" ".join(argv))
    if not asked:
        print(__doc__)
        return 2
    ranked = []
    for guide in guides:
        name, about = words(guide["id"].replace("-", " ")), words(guide["description"])
        headings = words(" ".join(re.findall(r"^#+ (.+)$", path(guide).read_text(encoding="utf-8"), re.M)))
        score = 5 * len(asked & name) + 2 * len(asked & about) + len(asked & headings)
        score += 3 * (asked & name == name)  # the whole name was asked for
        if score > 2:
            ranked.append((score, guide["id"], guide))
    for _, _, guide in sorted(ranked, key=lambda r: (-r[0], r[1]))[:6]:
        show(guide)
    if not ranked:
        print("No guide found. Try the plain name of the part (dialog, tabs, card), or --list.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
