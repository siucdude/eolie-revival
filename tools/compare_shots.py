#!/usr/bin/env python3
"""
Compare two folders of pictures from tools/exercise.py ($EXERCISE_SHOTS).

    python3 tools/compare_shots.py BEFORE AFTER [DIFF]

Prints a table and writes before | after | difference side by side into
DIFF. A report for a person to look at: exit code 0 whatever it finds, 2
when there is nothing to compare. Needs python3-pil.
"""

import os
import sys

from PIL import Image, ImageChops

# Colour steps (of 255) and share of pixels that count as noise
TOLERANCE = 24
NOISE = 0.001


def compare(before, after):
    """
        @param before as Image
        @param after as Image
        @return (float, Image): share of changed pixels, their mask
    """
    grey = ImageChops.difference(before, after).convert("L")
    mask = grey.point(lambda value: 255 if value > TOLERANCE else 0)
    changed = mask.histogram()[255]
    return changed / (mask.width * mask.height), mask


def main():
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    before, after = sys.argv[1:3]
    out = sys.argv[3] if len(sys.argv) == 4 else None
    names = [{n for n in os.listdir(folder) if n.endswith(".png")}
             for folder in (before, after)]
    both = sorted(names[0] & names[1])
    rows = []
    for name in both:
        old, new = [Image.open(os.path.join(folder, name)).convert("RGB")
                    for folder in (before, after)]
        if old.size != new.size:
            rows.append((name, "size %dx%d, was %dx%d" % (new.size +
                                                         old.size)))
            mask = None
        else:
            share, mask = compare(old, new)
            if share <= NOISE:
                continue
            rows.append((name, "%.1f %% of it" % (share * 100)))
        if out:
            os.makedirs(out, exist_ok=True)
            parts = [old, new] + ([mask.convert("RGB")] if mask else [])
            sheet = Image.new("RGB", (sum(p.width for p in parts),
                                      max(p.height for p in parts)))
            left = 0
            for part in parts:
                sheet.paste(part, (left, 0))
                left += part.width
            sheet.save(os.path.join(out, name))
    rows += [(name, "new") for name in sorted(names[1] - names[0])]
    rows += [(name, "gone") for name in sorted(names[0] - names[1])]
    lines = ["### Pictures: %d compared, %d look different" % (
        len(both), len(rows)), ""]
    if rows:
        lines += ["| Picture | Changed |", "|---|---|"]
        lines += ["| %s | %s |" % row for row in rows]
        lines += ["", "Before, after and the difference are in the "
                  "`pictures` artifact, folder `diff`."]
    text = "\n".join(lines)
    print(text)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(text + "\n")
    sys.exit(0 if both else 2)


if __name__ == "__main__":
    main()
