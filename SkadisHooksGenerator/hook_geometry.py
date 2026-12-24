"""SKADIS hook geometry: pure data and math, no Fusion imports.

Frame used everywhere (millimetres):
  s  across the face (the hook's thickness direction)
  u  along the face's outward normal; u = 0 is the face, u > 0 points at the pegboard
  v  up the face

A profile is a closed polygon of (u, v, fillet_radius) vertices, extruded along s.
A sweep section is a closed polygon of (s, u, fillet_radius) vertices, extruded along v.
Dimensions are measured from the calibrated STLs in the repository root.
"""

import math
from dataclasses import dataclass, field
from enum import Enum

PITCH = 40.0  # SKADIS slot pitch, horizontal and vertical
FIT_TOLERANCE = 0.2  # how far a hook may overhang a face edge: faces from meshes or rounded edges are rarely exact
MAX_EDGE_DROP = 5.0  # body material at most this far below the face's bottom edge (a fillet or chamfer there) is
# cut away along the slide-in path of separate parts; deeper material blocks the path


class Mount(Enum):
    JOINED = "Joined to body"
    INSERT = "Separate part: insert"
    SLIDER = "Separate part: slider"


# Insert hook (skadis_hook_insert.stl). v = 0 is the bottom of the insert tab.
INSERT_WIDTH = 4.4
INSERT_POCKET_WIDTH = 4.6
INSERT_CHAMFER = 1.0
INSERT_STEM_BACK = -4.5

_ARM = [(9.7, 21.4, 2.4), (9.7, 9.4, 0.6), (5.2, 9.4, 0.6), (5.2, 16.85, 1.1)]
_FOOT = [(7.5, -9.1, 0.5), (7.5, -13.6, 0.5)]
_TAB = [(-10.2, 0.0, 0.6), (-10.2, 5.9, 0.5), (-7.0, 9.4, 0.6), (-5.7, 9.4, 0.8), (-5.7, 4.4, 0.0), (-4.5, 4.4, 0.0)]

# Joined mode: only the part in front of the face, embedded 0.5 mm into the body so the join is clean.
EMBED = 0.5
JOINED_ARM = [(-EMBED, 21.4, 0.0)] + _ARM + [(0.0, 16.85, 1.1), (0.0, 15.0, 0.0), (-EMBED, 15.0, 0.0)]
JOINED_FOOT = [(-EMBED, -13.6, 0.0)] + _FOOT[::-1] + [(0.0, -9.1, 1.1), (0.0, -8.0, 0.0), (-EMBED, -8.0, 0.0)]

INSERT_HOOK_WITH_FOOT = (
    [(-4.5, 23.7, 0.0), (0.0, 21.4, 0.0)] + _ARM
    + [(0.0, 16.85, 1.1), (0.0, -9.1, 1.1)] + _FOOT
    + [(-4.5, -13.6, 2.5), (-4.5, 0.0, 0.0)] + _TAB
)
INSERT_HOOK_NO_FOOT = (
    [(-4.5, 23.7, 0.0), (0.0, 21.4, 0.0)] + _ARM
    + [(0.0, 16.85, 1.1), (0.0, 0.0, 0.5)] + _TAB
)

# Pocket cut into the support (support_surface_example_insert.stl), open at the back face and the bottom edge.
INSERT_POCKET = [
    (0.5, -1.0, 0.0), (-10.4, -1.0, 0.0), (-10.4, 6.1, 0.3), (-7.2, 9.78, 0.6), (-5.5, 9.78, 0.9),
    (-5.5, 4.8, 0.0), (-4.5, 4.8, 0.0), (-4.5, 23.95, 0.0), (0.0, 21.56, 0.0), (0.5, 21.56, 0.0),
]
INSERT_POCKET_TOP = 23.95
INSERT_MIN_CAP = 1.0  # material left above the pocket

# Slider hook (skadis_hook_slider.stl). v = 0 is where the rail groove stops, i.e. the support's bottom edge.
SLIDER_WIDTH = 4.8
SLIDER_FILLET = 1.5
SLIDER_PROUD = 0.4  # rail's board side sits this far in front of the support face
SLIDER_RAIL_BELOW = 5.0
SLIDER_GROOVE = (-3.5, -1.8, 0.95)  # u range on the rail, depth into each side


def _slider_hook(top_v, lower_hook):
    """Rail from v = -5 up to top_v. Each hook: a 5 mm stem through the board, a foot hanging 8 mm behind it.

    The top hook's stem ends flush with the rail top; the lower hook's stem sits 40 mm below, its bottom
    at v = 0 where the rail groove stops.
    """
    p = SLIDER_PROUD
    pts = [(p - 5.0, -SLIDER_RAIL_BELOW, 1.0), (p, -SLIDER_RAIL_BELOW, 1.0)]
    if lower_hook:
        sb = top_v - 5.0 - PITCH
        pts += [(p, sb, 0.0), (p + 5.0, sb, 0.0), (p + 5.0, sb - 8.0, 1.5), (p + 10.0, sb - 8.0, 1.5),
                (p + 10.0, sb + 5.0, 1.5), (p, sb + 5.0, 0.0)]
    sb = top_v - 5.0
    pts += [(p, sb, 0.0), (p + 5.0, sb, 0.0), (p + 5.0, sb - 8.0, 1.5), (p + 10.0, sb - 8.0, 1.5),
            (p + 10.0, top_v, 0.0), (p - 5.0, top_v, 1.0)]
    return pts


SLIDER_CHANNEL = [
    (-2.75, 0.5, 0.0), (-2.75, -1.5, 0.0), (-1.55, -1.65, 0.0), (-1.55, -2.85, 0.0), (-2.75, -3.0, 0.0),
    (-2.75, -4.116, 0.0), (-1.664, -5.0, 0.0), (1.664, -5.0, 0.0), (2.75, -4.116, 0.0), (2.75, -3.0, 0.0),
    (1.55, -2.85, 0.0), (1.55, -1.65, 0.0), (2.75, -1.5, 0.0), (2.75, 0.5, 0.0),
]


def _groove_sections():
    u0, u1, d = SLIDER_GROOVE
    u0, u1 = u0 + SLIDER_PROUD, u1 + SLIDER_PROUD
    half = SLIDER_WIDTH / 2
    inner, outer = half - d, half + 0.5
    right = [(inner, u0, 0.0), (outer, u0, 0.0), (outer, u1, 0.0), (inner, u1, 0.0)]
    left = [(-s, u, r) for s, u, r in right[::-1]]
    return [right, left]


@dataclass
class Sweep:
    section: list  # (s, u, r) polygon
    v0: float
    v1: float


@dataclass
class HookSpec:
    """Everything the Fusion layer needs to build one hook, in hook-local (s, u, v)."""
    width: float
    profiles: list  # hook body profiles, (u, v, r), extruded over s in [-width/2, width/2]
    pads: list  # (vmin, vmax) stretches of the hook that touch the face; only these need face behind them
    anchor_bottom: bool  # True: v = 0 sits on the face's bottom edge instead of centering
    join: bool
    edge_kind: str = ""  # "chamfer" | "fillet" | ""
    edge_size: float = 0.0
    edge_min_u: float = -1e9  # only side-face edges whose midpoint u exceeds this are treated
    hook_sweep_cuts: list = field(default_factory=list)  # Sweeps cut from the hook body
    target_profile_cuts: list = field(default_factory=list)  # (u, v, r) profiles cut from the target
    target_cut_width: float = 0.0
    target_sweep_cuts: list = field(default_factory=list)  # Sweeps cut from the target body
    min_face_height: float = 0.0
    clear_paths: list = field(default_factory=list)  # (smin, smax, umin, umax, vmin, vmax) boxes the hook
    # passes through while being slid into place; they must hold no material of the target body

    @property
    def footprint(self):
        """(vmin, vmax) over all pads, used to center the grid."""
        return min(p[0] for p in self.pads), max(p[1] for p in self.pads)


def _pad(profile):
    """The stretch of a joined profile that touches the face (u <= 0). The arm's tip hangs lower, but behind the board."""
    vs = [v for u, v, _ in profile if u <= 0]
    return min(vs), max(vs)


def hook_spec(mount, bottom_insert, face_height, below=0.0):
    """below: mm of body material under the face's bottom edge that the target cuts reach through."""
    if mount is Mount.JOINED:
        profiles = [JOINED_ARM] + ([JOINED_FOOT] if bottom_insert else [])
        return HookSpec(
            width=INSERT_WIDTH, profiles=profiles, pads=[_pad(p) for p in profiles], anchor_bottom=False,
            join=True, edge_kind="chamfer", edge_size=INSERT_CHAMFER, edge_min_u=0.01,
        )
    if mount is Mount.INSERT:
        prof = INSERT_HOOK_WITH_FOOT if bottom_insert else INSERT_HOOK_NO_FOOT
        return HookSpec(
            width=INSERT_WIDTH, profiles=[prof], pads=[(0.0, INSERT_POCKET_TOP)], anchor_bottom=True,
            join=False, edge_kind="chamfer", edge_size=INSERT_CHAMFER, edge_min_u=INSERT_STEM_BACK + 0.05,
            target_profile_cuts=[[(u, v - below if v < 0 else v, r) for u, v, r in INSERT_POCKET]],
            target_cut_width=INSERT_POCKET_WIDTH, min_face_height=INSERT_POCKET_TOP + INSERT_MIN_CAP,
            clear_paths=[(-INSERT_POCKET_WIDTH / 2, INSERT_POCKET_WIDTH / 2, -10.4, 0.0, -40.0, -0.3 - below)],
        )
    if mount is Mount.SLIDER:
        top = PITCH + 5.0 if bottom_insert else max(face_height, 10.0)
        ch_top = top + 1.0
        return HookSpec(
            width=SLIDER_WIDTH, profiles=[_slider_hook(top, bottom_insert)], pads=[(0.0, face_height)],
            anchor_bottom=True, join=False, edge_kind="fillet", edge_size=SLIDER_FILLET, edge_min_u=-1e9,
            hook_sweep_cuts=[Sweep(sec, 0.0, ch_top) for sec in _groove_sections()],
            target_sweep_cuts=[Sweep(SLIDER_CHANNEL, -1.0 - below, face_height + 1.0)],
            min_face_height=10.0,
            clear_paths=[(-2.4, 2.4, -4.6, 0.0, -top - 5.0, -0.3 - below)]
            + ([(-2.4, 2.4, -4.6, 0.0, face_height + 0.3, top)] if top > face_height + 0.3 else []),
        )
    raise ValueError(mount)


@dataclass
class FaceBox:
    """The face's extents in the (s, v) frame of its plane."""
    smin: float
    smax: float
    vmin: float
    vmax: float

    @property
    def height(self):
        return self.vmax - self.vmin


@dataclass
class Layout:
    origins: list  # (s, v) of each hook's local origin, in the face frame
    errors: list


def _row_columns(cols, rows, spacing, staggered):
    """s of each hook, bottom row first, before centering. Staggered rows sit 20 mm apart on the board's offset
    hole rows. The top row is full; the rows between move half a slot sideways: midway between the full row's hooks
    (one hook fewer) when that lands on a hole, i.e. odd spacing, else 20 mm with every hook."""
    full = [i * spacing * PITCH for i in range(cols)]
    if spacing % 2 and cols > 1:
        offset = [s + spacing * PITCH / 2 for s in full[:-1]]
    else:
        offset = [s + PITCH / 2 for s in full]
    return [offset if staggered and (rows - 1 - j) % 2 else full for j in range(rows)]


def _extent(row_cols):
    ss = [s for row in row_cols for s in row]
    return max(ss) - min(ss)


def _offset_error(axis, room):
    room = max(room, 0.0)
    return f"{axis} offset must be between -{room:.1f} and {room:.1f} mm here."


def layout(spec, box, cols, rows, spacing=1, staggered=False, offset=(0.0, 0.0)):
    """spacing: board slots between neighbouring columns (1 = 40 mm apart), or None for the widest that fits.
    staggered: rows follow the board's staggered holes, 20 mm apart (see _row_columns); else 40 mm, straight.
    offset: (s, v) mm to move the group from center. Separate parts are anchored to the face's bottom edge and
    ignore it."""
    errors = []
    if not spec.join and rows != 1:
        errors.append("Separate parts slide in from the face's bottom edge, so only one row is possible.")
        rows = 1
    staggered = staggered and rows > 1
    if spacing is None:
        spacing = 1
        while cols > 1 and _extent(_row_columns(cols, rows, spacing + 1, staggered)) + spec.width <= box.smax - box.smin:
            spacing += 1
    row_cols = _row_columns(cols, rows, spacing, staggered)
    pitch_v = PITCH / 2 if staggered else PITCH
    if box.height < spec.min_face_height - 1e-6:
        errors.append(f"Face is {box.height:.1f} mm tall; this mount needs at least {spec.min_face_height:.1f} mm.")
    ss = [s for row in row_cols for s in row]
    offset_s, offset_v = (0.0, 0.0) if spec.anchor_bottom else offset
    shift = (box.smin + box.smax) / 2 - (min(ss) + max(ss)) / 2 + offset_s
    row_cols = [[s + shift for s in row] for row in row_cols]
    if spec.anchor_bottom:
        row_v = [box.vmin]
    else:
        fmin, fmax = spec.footprint
        span = fmax - fmin + (rows - 1) * pitch_v
        v_start = (box.vmin + box.vmax) / 2 - span / 2 - fmin + offset_v
        row_v = [v_start + j * pitch_v for j in range(rows)]
        room = (box.height - span) / 2
        if room < -FIT_TOLERANCE:
            errors.append(f"{rows} row(s) need {span:.1f} mm of height; the face has {box.height:.1f} mm.")
        elif abs(offset_v) > max(room, 0.0) + FIT_TOLERANCE:
            errors.append(_offset_error("Vertical", room))
    extent = _extent(row_cols) + spec.width
    room = (box.smax - box.smin - extent) / 2
    if room < -FIT_TOLERANCE:
        errors.append(f"{cols} column(s) need {extent:.1f} mm of width; "
                      f"the face has {box.smax - box.smin:.1f} mm.")
    elif abs(offset_s) > max(room, 0.0) + FIT_TOLERANCE:
        errors.append(_offset_error("Horizontal", room))
    return Layout([(s, v) for v, row in zip(row_v, row_cols) for s in row], errors)


def sharpened(profiles, size, min_u):
    """Profiles with sharp corners where an edge treatment of `size` cannot follow the rounding.

    A convex corner rounder than `size` (r < size) whose two sides are both treated (midpoint u > min_u) is drawn
    sharp, treated, and rounded afterwards along s. Returns (profiles, [(u, v, r) of those corners]).
    """
    out, corners = [], []
    for poly in profiles:
        n = len(poly)
        area = sum(poly[i - 1][0] * poly[i][1] - poly[i][0] * poly[i - 1][1] for i in range(n))
        sharp = []
        for i, (u, v, r) in enumerate(poly):
            (pu, pv, _), (nu, nv, _) = poly[i - 1], poly[(i + 1) % n]
            convex = ((u - pu) * (nv - v) - (v - pv) * (nu - u)) * area > 0
            if 0 < r < size and convex and (pu + u) / 2 > min_u and (u + nu) / 2 > min_u:
                corners.append((u, v, r))
                r = 0.0
            sharp.append((u, v, r))
        out.append(sharp)
    return out, corners


# ---- polygon with fillets -> lines and three-point arcs ----

def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def _norm(a):
    n = math.hypot(a[0], a[1])
    return (a[0] / n, a[1] / n)


def rounded_segments(poly):
    """Turn (x, y, r) vertices into [('line', p0, p1) | ('arc', p0, mid, p1)] in order, closed."""
    n = len(poly)
    corners = []
    for i in range(n):
        p = poly[i][:2]
        r = poly[i][2]
        prev, nxt = poly[i - 1][:2], poly[(i + 1) % n][:2]
        if r <= 0:
            corners.append((p, p, None))
            continue
        d1, d2 = _norm(_sub(p, prev)), _norm(_sub(nxt, p))
        cos_t = max(-1.0, min(1.0, -(d1[0] * d2[0] + d1[1] * d2[1])))
        theta = math.acos(cos_t)  # interior angle between the two edges
        if theta < 1e-6 or abs(theta - math.pi) < 1e-6:
            corners.append((p, p, None))
            continue
        t = r / math.tan(theta / 2)
        t1 = (p[0] - d1[0] * t, p[1] - d1[1] * t)
        t2 = (p[0] + d2[0] * t, p[1] + d2[1] * t)
        b = _norm((-d1[0] + d2[0], -d1[1] + d2[1]))
        dc = r / math.sin(theta / 2)
        c = (p[0] + b[0] * dc, p[1] + b[1] * dc)
        mid = (c[0] - b[0] * r, c[1] - b[1] * r)
        corners.append((t1, t2, mid))
    segs = []
    for i in range(n):
        t1, t2, mid = corners[i]
        if mid is not None:
            segs.append(("arc", t1, mid, t2))
        nxt_t1 = corners[(i + 1) % n][0]
        if math.dist(t2, nxt_t1) > 1e-6:
            segs.append(("line", t2, nxt_t1))
    return segs


def sample(segs, per_arc=12):
    """Dense point list of a rounded polygon, for tests."""
    pts = []
    for seg in segs:
        if seg[0] == "line":
            pts.append(seg[1])
        else:
            a, m, b = seg[1], seg[2], seg[3]
            # circle through three points
            ax, ay = a
            bx, by = m
            cx, cy = b
            d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
            ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay) + (cx * cx + cy * cy) * (ay - by)) / d
            uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx) + (cx * cx + cy * cy) * (bx - ax)) / d
            a0 = math.atan2(ay - uy, ax - ux)
            am = math.atan2(by - uy, bx - ux)
            a1 = math.atan2(cy - uy, cx - ux)
            r = math.hypot(ax - ux, ay - uy)
            sweep = (a1 - a0) % (2 * math.pi)
            if (am - a0) % (2 * math.pi) > sweep:
                sweep -= 2 * math.pi
            for k in range(per_arc):
                ang = a0 + sweep * k / per_arc
                pts.append((ux + r * math.cos(ang), uy + r * math.sin(ang)))
    return pts
