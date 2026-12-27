#!/usr/bin/env python3
"""WCAG contrast ratio of hex colours. contrast.py TEXT BACKGROUND [TEXT BACKGROUND ...]"""
import re
import sys


def luminance(colour):
    digits = colour.lstrip("#")
    if len(digits) == 3:
        digits = "".join(d * 2 for d in digits)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", digits):
        raise SystemExit(f"not a hex colour: {colour}")
    parts = [int(digits[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    red, green, blue = (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def ratio(one, two):
    high, low = sorted((luminance(one), luminance(two)), reverse=True)
    return (high + 0.05) / (low + 0.05)


if __name__ == "__main__":
    colours = sys.argv[1:]
    if not colours or len(colours) % 2:
        raise SystemExit(__doc__)
    for text, background in zip(colours[::2], colours[1::2]):
        value = ratio(text, background)
        verdict = "text ok" if value >= 4.5 else "large text and edges only" if value >= 3 else "FAILS"
        print(f"{text} on {background}: {int(value * 100) / 100:.2f}  {verdict}")
