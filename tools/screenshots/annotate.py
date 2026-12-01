#!/usr/bin/env python3
"""Draws the numbered callouts onto the raw screenshots.

Reads annotations.json (next to this file) and writes one PNG per entry into
the wiki's images/ directory. Each entry:

    "play-page": {                     output name -> images/play-page.png
      "src": "play",                   raw/<src>.png (or a path)
      "crop": [x, y, w, h],            optional: show only this part ...
      "scale": 2,                      ... enlarged this much (default 1)
      "dim": true,                     optional: darken everything outside the boxes
      "marks": [
        {"n": 1, "box": [x, y, w, h], "at": "tl"},
        {"n": 2, "box": [x, y, w, h], "at": "r", "color": "red"},
        {"box": [x, y, w, h]}          a box with no number
      ]
    }

Coordinates are always in the raw screenshot's pixels (800x480), crop or not.
"at" places the number badge on the box: tl, tr, bl, br (corners), t, b, l, r
(edge midpoints) or c (centre); default tl. "badge": [x, y] puts it at an
exact point instead. Badges are kept inside the image.

Needs rsvg-convert (librsvg).

Usage: annotate.py [--wiki DIR] [NAME ...]

    --wiki   the wiki checkout to write images/ into (default:
             ../bitedj-user-wiki next to this repository, or $BITEDJ_WIKI)
"""

import argparse
import base64
import json
import os
import struct
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "raw")
DEFAULT_WIKI = os.environ.get(
    "BITEDJ_WIKI", os.path.normpath(os.path.join(HERE, "..", "..", "..", "bitedj-user-wiki")))
OUT = ""

COLORS = {"yellow": "#ffd21f", "red": "#ff4d4d", "green": "#3ee07a", "cyan": "#29d3ff"}
BADGE_R = 12
STROKE = 3


def png_size(path):
    with open(path, "rb") as handle:
        header = handle.read(24)
    return struct.unpack(">II", header[16:24])


def badge_position(box, at):
    x, y, w, h = box
    points = {
        "tl": (x, y), "tr": (x + w, y), "bl": (x, y + h), "br": (x + w, y + h),
        "t": (x + w / 2, y), "b": (x + w / 2, y + h), "l": (x, y + h / 2),
        "r": (x + w, y + h / 2), "c": (x + w / 2, y + h / 2),
    }
    return points[at]


def render(name, entry):
    src = entry["src"]
    path = src if os.path.isabs(src) else os.path.join(RAW, f"{src}.png")
    width, height = png_size(path)
    cx, cy, cw, ch = entry.get("crop", [0, 0, width, height])
    scale = entry.get("scale", 1)
    unit = 1 / scale  # keeps badges and strokes the same size when enlarged
    with open(path, "rb") as handle:
        data = base64.b64encode(handle.read()).decode()

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="{cw * scale}" height="{ch * scale}" viewBox="{cx} {cy} {cw} {ch}">',
        f'<image x="0" y="0" width="{width}" height="{height}" '
        f'xlink:href="data:image/png;base64,{data}"/>',
    ]
    marks = entry.get("marks", [])
    if entry.get("dim"):
        holes = "".join(
            f'<rect x="{m["box"][0]}" y="{m["box"][1]}" width="{m["box"][2]}" '
            f'height="{m["box"][3]}" rx="{6 * unit}" fill="black"/>' for m in marks)
        parts.append(
            f'<mask id="dim"><rect x="0" y="0" width="{width}" height="{height}" fill="white"/>'
            f'{holes}</mask><rect x="0" y="0" width="{width}" height="{height}" '
            f'fill="black" fill-opacity="0.55" mask="url(#dim)"/>')
    for mark in marks:
        x, y, w, h = mark["box"]
        color = COLORS.get(mark.get("color", "yellow"), mark.get("color", "yellow"))
        parts.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{6 * unit}" fill="none" '
            f'stroke="black" stroke-opacity="0.7" stroke-width="{(STROKE + 2) * unit}"/>'
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{6 * unit}" fill="none" '
            f'stroke="{color}" stroke-width="{STROKE * unit}"/>')
    for mark in marks:
        if "n" not in mark:
            continue
        color = COLORS.get(mark.get("color", "yellow"), mark.get("color", "yellow"))
        r = BADGE_R * unit
        bx, by = mark.get("badge") or badge_position(mark["box"], mark.get("at", "tl"))
        bx = min(max(bx, cx + r + 1 * unit), cx + cw - r - 1 * unit)
        by = min(max(by, cy + r + 1 * unit), cy + ch - r - 1 * unit)
        label = str(mark["n"])
        size = (15 if len(label) == 1 else 12) * unit
        parts.append(
            f'<circle cx="{bx}" cy="{by}" r="{r}" fill="{color}" stroke="black" '
            f'stroke-width="{2 * unit}"/>'
            f'<text x="{bx}" y="{by}" dy="0.35em" text-anchor="middle" '
            f'font-family="DejaVu Sans, Verdana, sans-serif" font-weight="bold" '
            f'font-size="{size}" fill="black">{label}</text>')
    parts.append("</svg>")

    os.makedirs(OUT, exist_ok=True)
    target = os.path.join(OUT, f"{name}.png")
    subprocess.run(["rsvg-convert", "-f", "png", "-o", target],
                   input="".join(parts).encode(), check=True)
    return target


def main():
    global OUT
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--wiki", default=DEFAULT_WIKI)
    parser.add_argument("names", nargs="*", metavar="NAME")
    args = parser.parse_args()
    if not os.path.isdir(args.wiki):
        parser.error(f"no wiki checkout at {args.wiki} (pass --wiki DIR)")
    OUT = os.path.join(os.path.abspath(args.wiki), "images")
    with open(os.path.join(HERE, "annotations.json")) as handle:
        entries = json.load(handle)
    wanted = args.names
    for name, entry in entries.items():
        if name.startswith("_") or (wanted and name not in wanted):
            continue
        print(os.path.relpath(render(name, entry), os.getcwd()))


if __name__ == "__main__":
    main()
