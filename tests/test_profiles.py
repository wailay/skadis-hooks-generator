"""Check the hook profiles in hook_geometry.py against the calibrated STLs.

Run: python3 tests/test_profiles.py
Each check slices an STL mid-thickness, rasterizes both outlines on a 0.1 mm grid, and reports the
area where they disagree. Pure Python, no Fusion needed.
"""

import math
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "SkadisHooksGenerator"))
import hook_geometry as hg  # noqa: E402


def load_stl(name):
    data = open(os.path.join(ROOT, name), "rb").read()
    n = struct.unpack("<I", data[80:84])[0]
    return [struct.unpack("<9f", data[84 + i * 50 + 12:84 + i * 50 + 48]) for i in range(n)]


def slice_segments(tris, axis, c, to_2d):
    segs = []
    for t in tris:
        v = [t[0:3], t[3:6], t[6:9]]
        pts = []
        for i in range(3):
            a, b = v[i], v[(i + 1) % 3]
            da, db = a[axis] - c, b[axis] - c
            if (da < 0) != (db < 0):
                k = da / (da - db)
                pts.append(to_2d([a[j] + k * (b[j] - a[j]) for j in range(3)]))
        if len(pts) == 2:
            segs.append(pts)
    return segs


def inside_segments(p, segs):
    x, y = p
    hit = False
    for (x1, y1), (x2, y2) in segs:
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            hit = not hit
    return hit


def polygon_segments(poly):
    pts = hg.sample(hg.rounded_segments(poly))
    return [(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]


def disagreement(a_segs, b_segs, box, step=0.1):
    (x0, x1), (y0, y1) = box
    bad = both = 0
    worst = []
    y = y0
    while y < y1:
        x = x0
        while x < x1:
            ia, ib = inside_segments((x, y), a_segs), inside_segments((x, y), b_segs)
            if ia != ib:
                bad += 1
                worst.append((x, y))
            if ia or ib:
                both += 1
            x += step
        y += step
    return bad * step * step, both * step * step, worst


def far_disagreement(worst, ref_segs, tol):
    """Disagreeing points farther than tol from the STL outline: real shape errors, not edge noise."""
    def dist(p, segs):
        best = 1e9
        for (x1, y1), (x2, y2) in segs:
            dx, dy = x2 - x1, y2 - y1
            L = dx * dx + dy * dy
            t = 0 if L == 0 else max(0, min(1, ((p[0] - x1) * dx + (p[1] - y1) * dy) / L))
            best = min(best, math.hypot(p[0] - x1 - t * dx, p[1] - y1 - t * dy))
        return best
    return [p for p in worst if dist(p, ref_segs) > tol]


def check(name, ours, theirs, box, tol=0.3):
    bad, total, worst = disagreement(ours, theirs, box)
    far = far_disagreement(worst, theirs, tol)
    ok = not far
    print(f"{'PASS' if ok else 'FAIL'} {name}: {bad:.2f} of {total:.1f} mm^2 differ, "
          f"{len(far)} grid points more than {tol} mm off the STL outline" + (f", e.g. {far[:3]}" if far else ""))
    return ok


def main():
    ok = True
    hook = load_stl("skadis_hook_insert.stl")
    hook_segs = slice_segments(hook, 0, 136.163, lambda p: (p[1] - 108.5, p[2]))
    ok &= check("insert hook vs STL", polygon_segments(hg.INSERT_HOOK_WITH_FOOT), hook_segs, ((-11, 11), (-14.5, 24.5)))

    # Joined profiles must match the STL wherever u >= 0 (the part in front of the face).
    front = [s for s in hook_segs]
    joined = polygon_segments(hg.JOINED_ARM) + polygon_segments(hg.JOINED_FOOT)
    clip = [((0, -20), (0, 30))]
    ok &= check("joined arm+foot vs STL front", joined + clip, front + clip, ((0.05, 11), (-14.5, 24.5)))

    support = load_stl("support_surface_example_insert.stl")
    sup_segs = slice_segments(support, 0, 136.166, lambda p: (p[1] - 108.493, p[2]))
    # The pocket's measured void: below the support's back face, above its bottom edge, outside material.
    pocket = polygon_segments(hg.INSERT_POCKET)
    bad = 0
    for i in range(-110, 1):
        for j in range(0, 245):
            p = (i / 10 + 0.05, j / 10 + 0.05)
            if inside_segments(p, pocket) and inside_segments(p, sup_segs):
                bad += 1
    print(f"{'PASS' if bad < 40 else 'FAIL'} insert pocket void: {bad * 0.01:.2f} mm^2 of pocket overlaps support material")
    ok &= bad < 40

    slider = load_stl("skadis_hook_slider.stl")
    sl_segs = slice_segments(slider, 2, 2.4, lambda p: (116.25 - p[1] + hg.SLIDER_PROUD, p[0] - 111.25))
    ours = polygon_segments(hg.hook_spec(hg.Mount.SLIDER, True, 25.0).profiles[0])
    ok &= check("slider hook vs STL", ours, sl_segs, ((-5, 11), (-9, 46)))

    sup_sl = load_stl("support_surface_example_slider.stl")
    ch_segs = slice_segments(sup_sl, 2, 12.0, lambda p: (p[0] - 9.5, p[1]))
    channel = polygon_segments(hg.SLIDER_CHANNEL)
    clip = [((-4, 0), (4, 0))]
    ok &= check("slider channel vs STL void", channel + clip,
                [s for s in ch_segs if abs(s[0][0]) < 3.5 and abs(s[1][0]) < 3.5] + [((-2.75, 0), (2.75, 0))],
                ((-3.5, 3.5), (-5.5, -0.05)))

    print("ALL PASS" if ok else "SOME FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
