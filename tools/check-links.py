#!/usr/bin/env python3
"""Checks the wiki's links: every [[Page]] names a page, every image exists,
and every image in images/ is used somewhere. Exit status 1 on a problem.

Usage: check-links.py [WIKI_DIR]

WIKI_DIR is the wiki checkout (default: ../bitedj-user-wiki next to this
repository, or $BITEDJ_WIKI).
"""

import glob
import os
import re
import sys

here = os.path.dirname(os.path.abspath(__file__))
default = os.environ.get("BITEDJ_WIKI", os.path.join(here, "..", "..", "bitedj-user-wiki"))
if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help"):
    print(__doc__)
    sys.exit(0)
root = os.path.normpath(sys.argv[1] if len(sys.argv) > 1 else default)
if not os.path.isdir(root):
    sys.exit(f"no wiki checkout at {root} (pass its path)")

pages = {os.path.basename(p)[:-3]: p for p in glob.glob(os.path.join(root, "*.md"))}
problems = []
used = set()
for name, path in pages.items():
    text = open(path, encoding="utf-8").read()
    for link in re.findall(r"\[\[([^\]|]+)(?:\|[^\]]+)?\]\]", text):
        if link.replace(" ", "-") not in pages:
            problems.append(f"{name}: no page for [[{link}]]")
    for image in re.findall(r"\]\((images/[^)]+)\)", text):
        used.add(image)
        if not os.path.exists(os.path.join(root, image)):
            problems.append(f"{name}: missing {image}")
    for target in re.findall(r"\]\(([A-Z][\w,-]+)(?:#[\w-]+)?\)", text):
        if target not in pages:
            problems.append(f"{name}: no page for link ({target})")
for image in glob.glob(os.path.join(root, "images", "*.png")):
    if os.path.relpath(image, root) not in used:
        problems.append(f"unused image {os.path.relpath(image, root)}")
print("\n".join(problems) or f"{len(pages)} pages, {len(used)} images: all links OK")
sys.exit(1 if problems else 0)
