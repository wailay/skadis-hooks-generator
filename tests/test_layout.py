"""Check where hook_geometry.layout puts the hooks. Run: python3 tests/test_layout.py. No Fusion needed."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "SkadisHooksGenerator"))
import hook_geometry as hg  # noqa: E402

M = hg.Mount


def place(mount, bottom, width, height, cols=1, rows=1, **options):
    """-> (spec, layout, (smin, smax, vmin, vmax) of the hooks' contact with a width x height face at the origin)."""
    spec = hg.hook_spec(mount, bottom, height)
    lay = hg.layout(spec, hg.FaceBox(0.0, width, 0.0, height), cols, rows, **options)
    ss, vs = zip(*lay.origins)
    f0, f1 = spec.footprint
    return spec, lay, (min(ss) - spec.width / 2, max(ss) + spec.width / 2, min(vs) + f0, max(vs) + f1)


def near(a, b):
    return all(abs(x - y) < 1e-9 for x, y in zip(a, b))


def test_only_contact_needs_face():
    assert near(hg.hook_spec(M.JOINED, False, 50).footprint, (15.0, 21.4))
    assert [round(b - a, 6) for a, b in hg.hook_spec(M.JOINED, True, 50).pads] == [6.4, 5.6]
    assert not place(M.JOINED, False, 20, 6.4)[1].errors
    assert place(M.JOINED, False, 20, 5.9)[1].errors
    assert not place(M.JOINED, True, 20, 35)[1].errors
    assert place(M.JOINED, True, 20, 34)[1].errors


def test_centered_without_offset():
    s0, s1, v0, v1 = place(M.JOINED, True, 100, 60, cols=2)[2]
    assert near((s0 + s1, v0 + v1), (100, 60))


def test_offset_reaches_the_edges_and_no_further():
    room = (100 - 44.4) / 2, (30 - 6.4) / 2
    for sign in (1, -1):
        _, lay, (s0, s1, v0, v1) = place(M.JOINED, False, 100, 30, cols=2, offset=(sign * room[0], sign * room[1]))
        assert not lay.errors
        assert near((s1, v1), (100, 30)) if sign > 0 else near((s0, v0), (0, 0))
        errors = place(M.JOINED, False, 100, 30, cols=2, offset=(sign * (room[0] + 1), sign * (room[1] + 1)))[1].errors
        assert errors == ["Vertical offset must be between -11.8 and 11.8 mm here.",
                          "Horizontal offset must be between -27.8 and 27.8 mm here."]


def test_offset_limit_counts_rows():
    straight, staggered = dict(cols=2, rows=2), dict(cols=2, rows=2, staggered=True)
    assert "-6.8 and 6.8" in place(M.JOINED, False, 100, 60, offset=(0, 20), **straight)[1].errors[0]
    assert "-16.8 and 16.8" in place(M.JOINED, False, 100, 60, offset=(0, 20), **staggered)[1].errors[0]


def test_too_small_face_reports_size_not_offset():
    errors = place(M.JOINED, True, 3, 20, offset=(5, 5))[1].errors
    assert len(errors) == 2 and "row(s) need" in errors[0] and "column(s) need" in errors[1]


def test_separate_parts_ignore_offset():
    for mount in (M.INSERT, M.SLIDER):
        lay = place(mount, True, 60, 30, offset=(50.0, 50.0))[1]
        assert not lay.errors
        assert lay.origins == place(mount, True, 60, 30)[1].origins


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print(f"PASS {name}")
