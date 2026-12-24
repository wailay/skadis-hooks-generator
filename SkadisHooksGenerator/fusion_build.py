"""Turns a hook_geometry.HookSpec into Fusion features on a planar face.

Everything is built in canonical component coordinates (X = s, Y = u, Z = v, cm = mm / 10) and then moved onto
the face in one move feature. A frame is (origin, s, n, v): the face's origin point and unit vectors in the
target body's component space.
"""

import math

import adsk.core
import adsk.fusion

from . import hook_geometry as hg

GROUP_NAME = "SKADIS hooks"
_OP = adsk.fusion.FeatureOperations
_HEALTHY = adsk.fusion.FeatureHealthStates.HealthyFeatureHealthState


def _native(entity):
    return entity.nativeObject or entity


def _cm(mm):
    return adsk.core.ValueInput.createByReal(mm / 10)


def _pt(s, u, v):
    return adsk.core.Point3D.create(s / 10, u / 10, v / 10)


def _collection(items):
    coll = adsk.core.ObjectCollection.create()
    for item in items:
        coll.add(item)
    return coll


def face_frame(face, up_hint=None, flip=False):
    native = _native(face)
    origin = native.pointOnFace
    _, n = native.evaluator.getNormalAtPoint(origin)
    if up_hint:
        line = up_hint.geometry
        up = line.startPoint.vectorTo(line.endPoint)
    else:
        prefs = adsk.core.Application.get().preferences.generalPreferences
        zup = prefs.defaultModelingOrientation == adsk.core.DefaultModelingOrientations.ZUpModelingOrientation
        up = adsk.core.Vector3D.create(0, 0, 1) if zup else adsk.core.Vector3D.create(0, 1, 0)
    if face.assemblyContext:
        to_component = face.assemblyContext.transform2
        to_component.invert()
        up.transformBy(to_component)
    up.normalize()
    along_n = n.copy()
    along_n.scaleBy(up.dotProduct(n))
    up.subtract(along_n)
    if up.length < 1e-3:
        raise ValueError("The face is perpendicular to the up direction; pick an up edge on it.")
    up.normalize()
    if flip:
        up.scaleBy(-1)
    return origin, n.crossProduct(up), n, up


def _at(frame, s, u, v):
    origin, sx, n, vx = frame
    return adsk.core.Point3D.create(*(o + (a * s + b * u + c * v) / 10 for o, a, b, c in
                                      zip(origin.asArray(), sx.asArray(), n.asArray(), vx.asArray())))


def face_box(face, frame):
    origin, s, _, v = frame
    ss, vs = [], []
    for edge in _native(face).edges:
        _, t0, t1 = edge.evaluator.getParameterExtents()
        _, points = edge.evaluator.getStrokes(t0, t1, 0.001)
        for p in points:
            d = origin.vectorTo(p)
            ss.append(d.dotProduct(s) * 10)
            vs.append(d.dotProduct(v) * 10)
    return hg.FaceBox(min(ss), max(ss), min(vs), max(vs))


def _grid(a, b, step=2.0):
    n = max(1, math.ceil((b - a) / step))
    return [a + (b - a) * i / n for i in range(n + 1)]


def edge_drop(face, spec, origins, frame, step=0.25):
    """mm of body material straight under the face's bottom edge in the separate parts' slide-in paths, as a fillet
    or chamfer on that edge leaves; 0 when it runs deeper than hg.MAX_EDGE_DROP (check then reports the path blocked)."""
    body = _native(face).body
    inside = adsk.fusion.PointContainment.PointInsidePointContainment
    drop = 0.0
    for s0, v0 in origins:
        for smin, smax, umin, umax, _, vmax in (p for p in spec.clear_paths if p[5] < 0):
            section = [(s0 + s, u) for s in _grid(smin, smax) for u in _grid(umin, umax)]
            d = 0.0
            while any(body.pointContainment(_at(frame, s, u, v0 + vmax - d)) == inside for s, u in section):
                d += step
                if d > hg.MAX_EDGE_DROP:
                    return 0.0
            drop = max(drop, d)
    return drop


def check(face, spec, lay, frame):
    errors = list(lay.errors)
    native = _native(face)
    evaluator, body = native.evaluator, native.body
    half = spec.width / 2 - hg.FIT_TOLERANCE
    inside = adsk.fusion.PointContainment.PointInsidePointContainment
    for i, (s0, v0) in enumerate(lay.origins, 1):
        for s in _grid(s0 - half, s0 + half):
            if not all(evaluator.isParameterOnFace(evaluator.getParameterAtPoint(_at(frame, s, 0, v))[1])
                       for p0, p1 in spec.pads
                       for v in _grid(v0 + p0 + hg.FIT_TOLERANCE, v0 + p1 - hg.FIT_TOLERANCE)):
                errors.append(f"Hook {i} does not fit on the face.")
                break
        for smin, smax, umin, umax, vmin, vmax in spec.clear_paths:
            if any(body.pointContainment(_at(frame, s0 + s, u, v0 + v)) == inside
                   for s in _grid(smin, smax) for u in _grid(umin, umax) for v in _grid(vmin, vmax)):
                errors.append(f"Hook {i} cannot be slid in: body material blocks its path past the face edge.")
                break
    return errors


def plan(face, mount, bottom_insert, cols, rows, up_hint=None, flip=False, spacing=1, staggered=False,
         offset=(0.0, 0.0)):
    """-> (spec, layout, frame, errors); build only when errors is empty. Raises ValueError without an up.
    spacing, staggered and offset are hook_geometry.layout's."""
    frame = face_frame(face, up_hint, flip)
    box = face_box(face, frame)
    spec = hg.hook_spec(mount, bottom_insert, box.height)
    lay = hg.layout(spec, box, cols, rows, spacing, staggered, offset)
    below = edge_drop(face, spec, lay.origins, frame)
    if below:
        spec = hg.hook_spec(mount, bottom_insert, box.height, below)
    return spec, lay, frame, check(face, spec, lay, frame)


def _draw(sketch, poly, to_model):
    lines, arcs = sketch.sketchCurves.sketchLines, sketch.sketchCurves.sketchArcs
    for seg in hg.rounded_segments(poly):
        pts = [sketch.modelToSketchSpace(to_model(*p)) for p in seg[1:]]
        if seg[0] == "line":
            lines.addByTwoPoints(*pts)
        else:
            arcs.addByThreePoints(*pts)


def _extrude(comp, profiles, start, length, op, participants=None):
    """Extrude along the sketch normal (+X on the YZ plane, +Z on the XY plane) from start to start + length mm."""
    extrudes = comp.features.extrudeFeatures
    inp = extrudes.createInput(profiles, op)
    inp.startExtent = adsk.fusion.OffsetStartDefinition.create(_cm(start))
    inp.setOneSideExtent(adsk.fusion.DistanceExtentDefinition.create(_cm(length)),
                         adsk.fusion.ExtentDirections.PositiveExtentDirection)
    if participants:
        inp.participantBodies = participants
    return list(extrudes.add(inp).bodies)


def _grids(origins):
    """Hook origins (s, v) -> [(cols, rows)]: rows that hold the same columns, each group a full grid."""
    groups = {}
    for v in sorted({v for _, v in origins}):
        groups.setdefault(tuple(sorted(s for s, ov in origins if ov == v)), []).append(v)
    return list(groups.items())


def _profile_bodies(comp, polys, width, grids):
    bodies = []
    for cols, rows in grids:
        sketch = comp.sketches.add(comp.yZConstructionPlane)
        sketch.isComputeDeferred = True
        for row in rows:
            for poly in polys:
                _draw(sketch, poly, lambda u, v: _pt(0, u, row + v))
        sketch.isComputeDeferred = False
        profiles = _collection(sketch.profiles)
        bodies += [b for col in cols for b in _extrude(comp, profiles, col - width / 2, width, _OP.NewBodyFeatureOperation)]
    return bodies


def _sweep_bodies(comp, sweeps, grids, op, participants=None):
    bodies = []
    for sweep in sweeps:
        for cols, rows in grids:
            sketch = comp.sketches.add(comp.xYConstructionPlane)
            for col in cols:
                _draw(sketch, sweep.section, lambda s, u: _pt(col + s, u, 0))
            profiles = _collection(sketch.profiles)
            for row in rows:
                bodies += _extrude(comp, profiles, row + sweep.v0, sweep.v1 - sweep.v0, op, participants)
    return bodies


def _mid_u(edge):
    _, t0, t1 = edge.evaluator.getParameterExtents()
    return edge.evaluator.getPointAtParameter((t0 + t1) / 2)[1].y * 10


def _side_edges(bodies, min_u):
    """Side-face (normal along X) edges with midpoint u > min_u, minus convex arcs touching an untreated side edge:
    Fusion cannot run a chamfer out along one."""
    inside = adsk.fusion.PointContainment.PointInsidePointContainment
    edges = []
    for body in bodies:
        for face in body.faces:
            plane = adsk.core.Plane.cast(face.geometry)
            if not plane or abs(plane.normal.x) < 0.999:
                continue
            inward = face.evaluator.getNormalAtPoint(face.pointOnFace)[1]
            inward.scaleBy(-0.001)
            untreated = {e.tempId for e in face.edges if _mid_u(e) <= min_u}
            for edge in face.edges:
                if edge.tempId in untreated:
                    continue
                arc = adsk.core.Arc3D.cast(edge.geometry)
                if arc and any(o.tempId in untreated for vx in (edge.startVertex, edge.endVertex) for o in vx.edges):
                    center = arc.center
                    center.translateBy(inward)
                    if body.pointContainment(center) == inside:  # convex: the arc's center is in the material
                        continue
                edges.append(edge)
    return edges


def _add_checked(features, inp):
    feature = features.add(inp)
    if feature.healthState != _HEALTHY:
        message = feature.errorOrWarningMessage
        feature.deleteMe()
        raise RuntimeError(message)


def _treat_edges(comp, bodies, spec, corners):
    """Chamfer or fillet the hook side edges, then round the corners drawn sharp ((u, v, r) in model mm).
    Returns warnings."""
    def treat(targets):
        edges = _collection(_side_edges(targets, spec.edge_min_u))
        if spec.edge_kind == "chamfer":
            inp = comp.features.chamferFeatures.createInput2()
            inp.chamferEdgeSets.addEqualDistanceChamferEdgeSet(edges, _cm(spec.edge_size), False)
            _add_checked(comp.features.chamferFeatures, inp)
        else:
            inp = comp.features.filletFeatures.createInput()
            inp.edgeSetInputs.addConstantRadiusEdgeSet(edges, _cm(spec.edge_size), False)
            _add_checked(comp.features.filletFeatures, inp)

    warnings = []
    if spec.edge_kind:
        try:
            treat(bodies)
        except RuntimeError:
            for i, body in enumerate(bodies, 1):
                try:
                    treat([body])
                except RuntimeError as e:
                    warnings.append(f"{spec.edge_kind.capitalize()} skipped on hook body {i}: {e}")
    if corners:
        def at(p):
            return round(p.y * 10, 3), round(p.z * 10, 3)

        inp = comp.features.filletFeatures.createInput()
        for radius in {r for _, _, r in corners}:
            keys = {(round(u, 3), round(v, 3)) for u, v, r in corners if r == radius}
            edges = [e for body in bodies for e in body.edges
                     if at(e.startVertex.geometry) == at(e.endVertex.geometry) and at(e.startVertex.geometry) in keys]
            inp.edgeSetInputs.addConstantRadiusEdgeSet(_collection(edges), _cm(radius), False)
        try:
            _add_checked(comp.features.filletFeatures, inp)
        except RuntimeError as e:
            warnings.append(f"Corner rounding skipped: {e}")
    return warnings


def build(face, spec, origins, frame, name="SKADIS hook"):
    """Build the hooks at origins (face-frame (s, v) mm). Returns warnings."""
    target = _native(face).body
    comp = target.parentComponent
    design = comp.parentDesign
    parametric = design.designType == adsk.fusion.DesignTypes.ParametricDesignType
    start = design.timeline.markerPosition if parametric else 0
    grids = _grids(origins)
    rows = sorted({v for _, v in origins})

    profiles, corners = hg.sharpened(spec.profiles, spec.edge_size, spec.edge_min_u)
    hooks = _profile_bodies(comp, profiles, spec.width, grids)
    warnings = _treat_edges(comp, hooks, spec, [(u, row + v, r) for row in rows for u, v, r in corners])
    _sweep_bodies(comp, spec.hook_sweep_cuts, grids, _OP.CutFeatureOperation, hooks)
    tools = []
    if spec.target_profile_cuts:
        tools += _profile_bodies(comp, spec.target_profile_cuts, spec.target_cut_width, grids)
    tools += _sweep_bodies(comp, spec.target_sweep_cuts, grids, _OP.NewBodyFeatureOperation)

    origin, s, n, v = frame
    matrix = adsk.core.Matrix3D.create()
    matrix.setWithCoordinateSystem(origin, s, n, v)
    move = comp.features.moveFeatures.createInput2(_collection(hooks + tools))
    move.defineAsFreeMove(matrix)
    comp.features.moveFeatures.add(move)

    combine = comp.features.combineFeatures.createInput(target, _collection(hooks if spec.join else tools))
    combine.operation = _OP.JoinFeatureOperation if spec.join else _OP.CutFeatureOperation
    combine.isKeepToolBodies = False
    comp.features.combineFeatures.add(combine)
    if not spec.join:
        for i, body in enumerate(hooks, 1):
            body.name = f"{name} {i}"

    if parametric and design.timeline.markerPosition - start > 1:
        design.timeline.timelineGroups.add(start, design.timeline.markerPosition - 1).name = GROUP_NAME
    return warnings
