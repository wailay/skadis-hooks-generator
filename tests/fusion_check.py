"""Live Fusion check of SkadisHooksGenerator.fusion_build. Run it inside Fusion (e.g. through the Fusion MCP) with:

    import importlib.util
    spec = importlib.util.spec_from_file_location("fusion_check", "<repo root>/tests/fusion_check.py")
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module); module.main()

It clears the active design's timeline, builds test bodies, runs every mount x bottom-insert combination through
face_frame / face_box / check / build, and compares each hook's measured bounding box in face coordinates with
where the layout says it must be. The last run's bodies stay in the design for inspection.
"""

import importlib
import os
import sys

import adsk.core
import adsk.fusion

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import SkadisHooksGenerator.hook_geometry as hg  # noqa: E402
import SkadisHooksGenerator.fusion_build as fb  # noqa: E402

importlib.reload(hg)
importlib.reload(fb)
sys.path.insert(0, os.path.join(ROOT, "tests"))
import test_profiles  # noqa: E402
M = hg.Mount
HEALTHY = adsk.fusion.FeatureHealthStates.HealthyFeatureHealthState
results = []


def ok(cond, label):
    results.append(bool(cond))
    print(f"{'PASS' if cond else 'FAIL'} {label}")


def box(comp, x, y, z, dx, dy, dz, name):
    sketch = comp.sketches.add(comp.xYConstructionPlane)
    sketch.sketchCurves.sketchLines.addTwoPointRectangle(
        adsk.core.Point3D.create(x / 10, y / 10, 0), adsk.core.Point3D.create((x + dx) / 10, (y + dy) / 10, 0))
    extrudes = comp.features.extrudeFeatures
    inp = extrudes.createInput(sketch.profiles.item(0), adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
    inp.startExtent = adsk.fusion.OffsetStartDefinition.create(adsk.core.ValueInput.createByReal(z / 10))
    inp.setOneSideExtent(adsk.fusion.DistanceExtentDefinition.create(adsk.core.ValueInput.createByReal(dz / 10)),
                         adsk.fusion.ExtentDirections.PositiveExtentDirection)
    body = extrudes.add(inp).bodies.item(0)
    body.name = name
    return body


def facing(body, direction):
    """Largest planar face of body whose outward normal is direction."""
    d = adsk.core.Vector3D.create(*direction)
    faces = [f for f in body.faces if adsk.core.Plane.cast(f.geometry)
             and f.evaluator.getNormalAtPoint(f.pointOnFace)[1].isParallelTo(d)
             and f.evaluator.getNormalAtPoint(f.pointOnFace)[1].dotProduct(d) > 0]
    return max(faces, key=lambda f: f.area)


def stl_volume(name):
    tris = test_profiles.load_stl(name)
    return abs(sum(t[0] * (t[4] * t[8] - t[5] * t[7]) - t[1] * (t[3] * t[8] - t[5] * t[6])
                   + t[2] * (t[3] * t[7] - t[4] * t[6]) for t in tris)) / 6


def to_face(frame, item):
    """Point or axis-aligned bounding box -> (s, u, v) ranges in mm, exact when the frame is axis-aligned."""
    origin, s, n, v = frame
    point = adsk.core.Point3D.cast(item)
    lo, hi = (point or item.minPoint).asArray(), (point or item.maxPoint).asArray()
    corners = [adsk.core.Point3D.create(*(hi[k] if (i >> k) & 1 else lo[k] for k in range(3))) for i in range(8)]
    coords = [[origin.vectorTo(c).dotProduct(axis) * 10 for c in corners] for axis in (s, n, v)]
    return [(min(c), max(c)) for c in coords]


def union(ranges):
    return [(min(r[k][0] for r in ranges), max(r[k][1] for r in ranges)) for k in range(3)]


def expected(spec, lay):
    us = [u for prof in spec.profiles for u, _, _ in prof]
    vs = [v for prof in spec.profiles for _, v, _ in prof]
    ss = [s for s, _ in lay.origins]
    rv = [v for _, v in lay.origins]
    umin = 0.0 if spec.join else min(us)
    return [(min(ss) - spec.width / 2, max(ss) + spec.width / 2), (umin, max(us)), (min(rv) + min(vs), max(rv) + max(vs))]


def fmt(r):
    return "[" + ", ".join(f"{a:.2f}..{b:.2f}" for a, b in r) + "]"


def scenario(label, comp, face, mount, bottom, cols=1, rows=1, spacing=1, staggered=False,
             offset=(0.0, 0.0)):
    design = comp.parentDesign
    spec, lay, frame, errors = fb.plan(face, mount, bottom, cols, rows, spacing=spacing, staggered=staggered,
                                       offset=offset)
    fbox = fb.face_box(face, frame)
    if errors:
        ok(False, f"{label}: check rejected a valid setup: {errors}")
        return []
    target = fb._native(face).body
    n_before = comp.bRepBodies.count
    warnings = fb.build(face, spec, lay.origins, frame)
    group = design.timeline.item(design.timeline.count - 1)
    items = [group.item(i) for i in range(group.count)] if group.isGroup else []
    unhealthy = [(t.name, t.errorOrWarningMessage) for t in items if t.healthState != HEALTHY]
    ok(group.isGroup and group.name == fb.GROUP_NAME and items and not unhealthy,
       f"{label}: timeline group '{group.name}' with {len(items)} healthy items {unhealthy or ''}")
    new = [comp.bRepBodies.item(i) for i in range(n_before, comp.bRepBodies.count)]
    if spec.join:
        # Points in front of the face, not whole faces: a hook flush with the body's edge shares a face with it.
        points = [r for r in (to_face(frame, x.geometry) for x in target.vertices) if r[1][0] > 0.05]
        measured = union(points)
        measured[1] = (0.0, measured[1][1])
    else:
        measured = union([to_face(frame, b.boundingBox) for b in new])
    want = expected(spec, lay)
    match = all(abs(a - b) < 0.05 for m, w in zip(measured, want) for a, b in zip(m, w))
    bodies = ", ".join(f"{b.name} {b.volume * 1000:.1f} mm3" for b in [target] + new)
    rel = [(a - fbox.smin, b - fbox.smin) for a, b in [measured[0]]] + [measured[1]] + \
          [(measured[2][0] - fbox.vmin, measured[2][1] - fbox.vmin)]
    s_mid = (measured[0][0] + measured[0][1]) / 2 - (fbox.smin + fbox.smax) / 2
    v_mid = (measured[2][0] + measured[2][1]) / 2 - (fbox.vmin + fbox.vmax) / 2
    how = (f"from center: s off {s_mid:+.3f}, v off {v_mid:+.3f}" if spec.join
           else f"bottom-anchored: s off {s_mid:+.3f}, hook v from face bottom {rel[2][0]:.2f}..{rel[2][1]:.2f}")
    ok(match and len(new) == (0 if spec.join else cols),
       f"{label}: face {fbox.smax - fbox.smin:.1f} x {fbox.height:.1f} mm; hook box (s from face left, u, v from "
       f"face bottom) {fmt(rel)}; {how}; bodies: {bodies}" + (f"; warnings: {warnings}" if warnings else "")
       + ("" if match else f"; MISMATCH measured {fmt(measured)} want {fmt(want)}"))
    return new


def rejects(label, face, mount, bottom, cols, rows, needle, spacing=1, offset=(0.0, 0.0)):
    errors = fb.plan(face, mount, bottom, cols, rows, spacing=spacing, offset=offset)[3]
    ok(any(needle in e for e in errors), f"{label}: rejected with {errors}")


def main():
    results.clear()
    design = adsk.fusion.Design.cast(adsk.core.Application.get().activeProduct)
    design.timeline.moveToBeginning()
    design.timeline.deleteAllAfterMarker()
    root = design.rootComponent
    front = (0, -1, 0)

    for i, (mount, bottom) in enumerate([(m, b) for m in M for b in (True, False)]):
        x = i * 100
        if mount is M.JOINED:
            body = box(root, x, 0, 0, 60, 20, 80, f"big {i}")
        else:
            body = box(root, x, 0, 0, 24, 19, 25, f"support {i}")
        new = scenario(f"{mount.value}, bottom insert {'on' if bottom else 'off'}", root, facing(body, front),
                       mount, bottom)
        if mount is M.INSERT and bottom:
            built, stl = new[0].volume * 1000, stl_volume("skadis_hook_insert.stl")
            ok(abs(built - stl) < 0.005 * stl, f"Insert hook volume {built:.1f} mm3 vs STL {stl:.1f} mm3")
    scenario("Joined 2x2 on a big face", root, facing(box(root, 600, 0, 0, 120, 20, 100, "big 2x2"), front),
             M.JOINED, True, cols=2, rows=2)
    wide = facing(box(root, 800, 0, 0, 280, 19, 50, "wide support"), front)
    spread = scenario("Slider, 2 columns spread on a 280 mm face", root, wide, M.SLIDER, True, cols=2, spacing=None)
    ok(len(spread) == 2 and 239.9 < abs(spread[1].boundingBox.minPoint.x - spread[0].boundingBox.minPoint.x) * 10
       < 240.1, "Spread puts the 2 slider hooks 240 mm (6 slots) apart")
    stagger_body = box(root, 800, 400, 0, 101.9, 10, 34.95, "staggered")
    stagger = facing(stagger_body, front)
    rejects("Joined 3x2 straight rows on a 34.95 mm face", stagger, M.JOINED, False, 3, 2, "row(s) need")
    scenario("Joined 3x2 staggered on a 101.9 x 34.95 face", root, stagger, M.JOINED, False, cols=3, rows=2,
             staggered=True)
    front_y = stagger_body.boundingBox.minPoint.y  # the hook tips are the faces furthest in front
    tips = [f for f in stagger_body.faces if adsk.core.Plane.cast(f.geometry) and abs(f.pointOnFace.y - front_y) < 1e-4]
    ok(len(tips) == 5, f"Staggered 3x2 builds 3 + 2 hooks: {len(tips)} hook tips")
    rejects("Insert 2 columns 7 slots apart on a 280 mm face", facing(box(root, 800, 200, 0, 280, 19, 50, "too wide"),
            front), M.INSERT, True, 2, 1, "column(s) need", 7)

    # Offsets and contact-only fit, on thin and stepped faces
    thin = facing(box(root, 0, 400, 0, 60, 3, 6.4, "thin"), front)
    scenario("Joined 2 columns on a 6.4 mm tall face", root, thin, M.JOINED, False, cols=2)
    corner = facing(box(root, 100, 400, 0, 60, 3, 30, "offset"), front)
    rejects("Joined, offset past the top edge", corner, M.JOINED, False, 1, 1, "Vertical offset must", offset=(0, 13))
    scenario("Joined, offset right into the corner", root, corner, M.JOINED, False, offset=(-27.8, 11.8))
    step = box(root, 200, 400, 0, 60, 3, 10, "step")
    cut = adsk.core.ObjectCollection.create()
    cut.add(box(root, 245, 400, 10, 15, 3, 30, "step upper"))
    root.features.combineFeatures.add(root.features.combineFeatures.createInput(step, cut))
    rejects("Joined 2 columns centered on an L-shaped face", facing(step, front), M.JOINED, False, 2, 1, "does not fit")
    scenario("Joined 2 columns moved down on an L-shaped face", root, facing(step, front), M.JOINED, False, cols=2,
             offset=(0, -14))
    window = box(root, 300, 400, 0, 20, 3, 35, "window")
    hole = adsk.core.ObjectCollection.create()
    hole.add(box(root, 305, 395, 8, 10, 13, 18, "window hole"))
    inp = root.features.combineFeatures.createInput(window, hole)
    inp.operation = adsk.fusion.FeatureOperations.CutFeatureOperation
    root.features.combineFeatures.add(inp)
    scenario("Joined with foot around a window in the face", root, facing(window, front), M.JOINED, True)

    probe = box(root, 0, 200, 0, 24, 19, 25, "probe support")
    probe_face = facing(probe, front)
    rejects("Insert with rows=2", probe_face, M.INSERT, True, 1, 2, "only one row")
    rejects("Slider with rows=2", probe_face, M.SLIDER, False, 1, 2, "only one row")
    rejects("Joined 1x1 with foot on a 25 mm face", probe_face, M.JOINED, True, 1, 1, "row(s) need")
    rejects("Insert with 3 columns on a 24 mm face", probe_face, M.INSERT, True, 3, 1, "column(s) need")
    small = box(root, 100, 200, 0, 24, 19, 15, "small support")
    rejects("Insert on a 15 mm tall face", facing(small, front), M.INSERT, True, 1, 1, "needs at least")
    lower = box(root, 200, 200, 0, 24, 19, 20, "overhang")
    upper = box(root, 200, 198, 20, 24, 21, 30, "overhang upper")
    tools = adsk.core.ObjectCollection.create()
    tools.add(upper)
    root.features.combineFeatures.add(root.features.combineFeatures.createInput(lower, tools))
    rejects("Insert under an overhang", facing(lower, front), M.INSERT, True, 1, 1, "cannot be slid in")
    rejects("Slider under an overhang", facing(lower, front), M.SLIDER, True, 1, 1, "cannot be slid in")

    for i, mount in enumerate((M.INSERT, M.SLIDER)):
        rounded = box(root, 300 + i * 100, 200, 0, 24, 19, 30, f"rounded bottom {i}")
        bottom_edge = next(e for e in rounded.edges if all(abs(p.z) < 1e-6 and abs(p.y - 20) < 1e-6 for p in
                                                           (e.startVertex.geometry, e.endVertex.geometry)))
        fillet = root.features.filletFeatures.createInput()
        fillet.edgeSetInputs.addConstantRadiusEdgeSet(adsk.core.ObjectCollection.createWithArray([bottom_edge]),
                                                      adsk.core.ValueInput.createByReal(0.15), False)
        root.features.filletFeatures.add(fillet)
        scenario(f"{mount.value} on a face with a 1.5 mm filleted bottom edge", root, facing(rounded, front), mount, True)

    top = facing(probe, (0, 0, 1))
    try:
        fb.face_frame(top)
        ok(False, "Top face without an up edge must be refused")
    except ValueError as e:
        ok(True, f"Top face without an up edge refused: {e}")
    edge = next(e for e in top.edges if abs(e.geometry.startPoint.vectorTo(e.geometry.endPoint).y) > 0.1)
    _, s, n, v = fb.face_frame(top, edge)
    _, _, _, v_flip = fb.face_frame(top, edge, True)
    ok(abs(abs(v.y) - 1) < 1e-9 and v_flip.isEqualTo(adsk.core.Vector3D.create(-v.x, -v.y, -v.z))
       and abs(s.crossProduct(n).dotProduct(v) - 1) < 1e-9,
       f"Top face with an up edge: v {v.asArray()}, flipped {v_flip.asArray()}, right-handed s, n, v")

    print(f"{sum(results)}/{len(results)} passed")
