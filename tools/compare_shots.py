#!/usr/bin/env python3
"""
Compare pictures from tools/exercise.py ($EXERCISE_SHOTS) of two versions.

    python3 tools/compare_shots.py BEFORE AFTER [DIFF]

Each folder holds one folder per run (1, 2, ...). A picture counts as
different only when no run of one side matches a run of the other.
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


def pictures(folder):
    """
        A side is a folder of runs: folder/1/*.png, folder/2/*.png
        @return {name: [Image]}
    """
    found = {}
    for run in sorted(os.listdir(folder)):
        for name in sorted(os.listdir(os.path.join(folder, run))):
            if name.endswith(".png"):
                image = Image.open(os.path.join(folder, run, name))
                # Widgets are partly see-through: put them on grey, or
                # dark text is black on black
                image = image.convert("RGBA")
                back = Image.new("RGBA", image.size, (200, 200, 200, 255))
                back.alpha_composite(image)
                found.setdefault(name, []).append(back.convert("RGB"))
    return found


def closest(olds, news):
    """
        The two runs of each side that look most alike. Lists fill and focus
        moves while a picture is taken, so one run alone differs by chance.
        @return (float, Image, Image, Image or None)
    """
    best = None
    for old in olds:
        for new in news:
            share, mask = (1.0, None) if old.size != new.size else \
                compare(old, new)
            if best is None or share < best[0]:
                best = (share, old, new, mask)
    return best


def main():
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    before, after = pictures(sys.argv[1]), pictures(sys.argv[2])
    out = sys.argv[3] if len(sys.argv) == 4 else None
    both = sorted(set(before) & set(after))
    rows = []
    for name in both:
        share, old, new, mask = closest(before[name], after[name])
        if share <= NOISE:
            continue
        rows.append((name, "%.1f %% of it" % (share * 100) if mask else
                     "size %dx%d, was %dx%d" % (new.size + old.size)))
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
    rows += [(name, "new") for name in sorted(set(after) - set(before))]
    rows += [(name, "gone") for name in sorted(set(before) - set(after))]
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
