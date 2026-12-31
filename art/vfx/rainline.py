"""ART-VFX-003 · Returning Rainline.

A self-contained, silent procedural light effect.  The scene entry point owns
world/render settings; this module only creates RAIN-prefixed curves, materials,
and animation through the documented ``common`` helpers.
"""
from __future__ import annotations

import math
import random
from typing import Iterable, Sequence, Tuple

try:  # the unified runner imports scripts with art/vfx on sys.path
    from common import camera, glow, curve, keys
except ImportError:  # keep direct package imports useful during local checks
    from .common import camera, glow, curve, keys  # type: ignore


Point = Tuple[float, float, float]


def _mat(name: str, color: Sequence[float], strength: float, energy: float):
    """Create one independently animatable emission material."""
    return glow(name, tuple(color), float(strength) * max(0.05, float(energy)))


def _mat_keys(material, pairs: Iterable[Tuple[int, float]]) -> None:
    """Animate a common.glow emission socket, if present."""
    node = material.node_tree.nodes.get("Emission")
    if node is not None and node.inputs.get("Strength") is not None:
        keys(node.inputs["Strength"], "default_value", list(pairs), linear=True)


def _obj_keys(obj, prop: str, pairs: Iterable[Tuple[int, object]]) -> None:
    keys(obj, prop, list(pairs), linear=True)


def _arc_points(radius: float, start_deg: float, end_deg: float, z: float) -> list[Point]:
    # Seven samples give a legible broken arc while keeping the VFX light.
    count = 7
    return [
        (
            radius * math.cos(math.radians(start_deg + (end_deg - start_deg) * i / count)),
            radius * math.sin(math.radians(start_deg + (end_deg - start_deg) * i / count)),
            z,
        )
        for i in range(count + 1)
    ]


def _zigzag(points: Sequence[Point], jitter: float, rng: random.Random) -> list[Point]:
    return [
        (x + rng.uniform(-jitter, jitter), y + rng.uniform(-jitter, jitter), z)
        for x, y, z in points
    ]


def build(scene, seed=0, energy=1.0):
    """Build ART-VFX-003 in ``scene``.

    Timeline (24 fps, owned by the unified runner):
      1-10 preflash, 11-20 descending line, 21-32 impact, 33-48 spread,
      49-60 extinguish.  All geometry remains inside an approximately 8.5 BU
      orthographic frame; the largest expanding arc is under 2 BU radius.
    """
    rng = random.Random(seed)
    e = max(0.05, float(energy))

    # Keep a generous orthographic safety margin around the 5 BU fall and
    # 1.9 BU impact ring.  The camera helper does not render or save.
    # 16:9 frame height is only 9/16 of ortho_scale. 12 BU keeps the full
    # 5 BU bolt plus the 1.9 BU floor pulse from clipping the lower edge.
    camera(scene, (8.6, -12.0, 7.6), (0.0, 0.0, 0.0), 12.0)

    # Materials are deliberately per-layer: the same colour family can still
    # have independent timing (preflash, fall, impact, and residual glint).
    purple_flash = _mat("RAIN_MAT_CoolViolet_Flash", (0.23, 0.055, 0.95), 10.0, e)
    purple_line = _mat("RAIN_MAT_CoolViolet_Line", (0.23, 0.055, 0.95), 10.0, e)
    purple_arc = _mat("RAIN_MAT_CoolViolet_Arc", (0.23, 0.055, 0.95), 10.0, e)
    milk_flash = _mat("RAIN_MAT_MilkyWhite_Flash", (0.92, 0.78, 1.00), 12.0, e)
    milk_line = _mat("RAIN_MAT_MilkyWhite_Line", (0.92, 0.78, 1.00), 12.0, e)
    milk_return = _mat("RAIN_MAT_MilkyWhite_Return", (0.92, 0.78, 1.00), 12.0, e)
    milk_arc = _mat("RAIN_MAT_MilkyWhite_Arc", (0.92, 0.78, 1.00), 12.0, e)
    milk_fragment = _mat("RAIN_MAT_MilkyWhite_Fragment", (0.92, 0.78, 1.00), 11.0, e)
    milk_residual = _mat("RAIN_MAT_MilkyWhite_Residual", (0.92, 0.78, 1.00), 12.0, e)
    lilac_line = _mat("RAIN_MAT_LilacEdge_Line", (0.48, 0.16, 1.00), 8.0, e)
    lilac_arc = _mat("RAIN_MAT_LilacEdge_Arc", (0.48, 0.16, 1.00), 8.0, e)
    shard_mat = _mat("RAIN_MAT_Fragment", (0.74, 0.43, 1.00), 9.0, e)

    # === 1-10: restrained pre-flash at the top of the shot ===
    flash = curve(
        "RAIN_Preflash_Cross",
        [(-0.34, 0.0, 0.0), (0.34, 0.0, 0.0)],
        0.025,
        milk_flash,
    )
    _obj_keys(flash, "location", [(1, (0.0, 0.0, 3.00)), (5, (0.0, 0.0, 3.00)), (10, (0.0, 0.0, 2.86))])
    _obj_keys(flash, "scale", [(1, (0.12, 0.12, 0.12)), (5, (1.0, 1.0, 1.0)), (10, (0.30, 0.30, 0.30)), (60, (0.01, 0.01, 0.01))])
    _mat_keys(milk_flash, [(1, 0.0), (3, 1.0), (7, 0.55), (10, 0.10), (49, 0.10), (60, 0.0)])

    pre_dot = curve(
        "RAIN_Preflash_Dot",
        [(0.0, 0.0, -0.08), (0.0, 0.0, 0.08)],
        0.045,
        purple_flash,
    )
    _obj_keys(pre_dot, "location", [(1, (0.0, 0.0, 2.96)), (8, (0.0, 0.0, 2.90)), (12, (0.0, 0.0, 2.75))])
    _obj_keys(pre_dot, "scale", [(1, (0.18, 0.18, 0.18)), (6, (1.0, 1.0, 1.0)), (10, (0.20, 0.20, 0.20)), (60, (0.01, 0.01, 0.01))])
    _mat_keys(purple_flash, [(1, 0.0), (3, 0.55), (6, 1.0), (10, 0.18), (49, 0.18), (60, 0.0)])

    # === 11-20: broken vertical rainline, falling about five BU ===
    spine_segments = [
        [(0.00, 0.00, 1.03), (0.18, -0.02, 0.70), (-0.16, 0.02, 0.35), (0.06, 0.00, 0.08)],
        [(-0.08, 0.03, -0.12), (0.16, 0.00, -0.44), (-0.18, -0.02, -0.77), (0.03, 0.02, -1.03)],
        [(0.36, 0.02, 0.92), (0.47, -0.02, 0.55), (0.31, 0.00, 0.25)],
    ]
    spine_mats = [purple_line, milk_line, lilac_line]
    spine_objs = []
    for idx, base in enumerate(spine_segments):
        obj = curve(
            f"RAIN_FallLine_{idx+1:02d}",
            _zigzag(base, 0.025 if idx != 2 else 0.018, rng),
            0.028 if idx != 1 else 0.034,
            spine_mats[idx],
        )
        spine_objs.append(obj)
        # Top of fall at +3.1, impact endpoint at -1.9: a 5 BU descent.
        _obj_keys(obj, "location", [(1, (0.0, 0.0, 3.00)), (10, (0.0, 0.0, 2.94)), (11, (0.0, 0.0, 2.90)), (20, (0.0, 0.0, -1.90)), (32, (0.0, 0.0, -1.90)), (48, (0.0, 0.0, -1.90)), (60, (0.0, 0.0, -1.90))])
        _obj_keys(obj, "scale", [(1, (0.35, 0.35, 0.35)), (8, (0.72, 0.72, 0.72)), (11, (1.0, 1.0, 1.0)), (20, (1.0, 1.0, 1.0)), (33, (0.45, 0.45, 0.45)), (48, (0.12, 0.12, 0.12)), (60, (0.01, 0.01, 0.01))])
        _mat_keys(spine_mats[idx], [(1, 0.0), (8, 0.65), (11, 1.0), (20, 1.0), (32, 0.95), (48, 0.30), (60, 0.0)])

    # A thin return filament bends upward after impact, making the name readable.
    return_line = curve(
        "RAIN_ReturnFilament",
        [(-0.12, 0.00, 0.0), (0.24, 0.05, 0.28), (-0.02, 0.00, 0.55), (0.24, -0.05, 0.90)],
        0.018,
        milk_return,
    )
    _obj_keys(return_line, "location", [(1, (0.0, 0.0, -1.92)), (20, (0.0, 0.0, -1.92)), (32, (0.0, 0.0, -1.86)), (48, (0.0, 0.0, -1.35)), (60, (0.0, 0.0, -1.28))])
    _obj_keys(return_line, "scale", [(1, (0.06, 0.06, 0.06)), (21, (0.10, 0.10, 0.10)), (32, (0.65, 0.65, 0.65)), (48, (1.0, 1.0, 1.0)), (60, (0.12, 0.12, 0.12))])
    _mat_keys(milk_return, [(1, 0.0), (20, 0.0), (24, 0.40), (33, 0.72), (48, 0.48), (60, 0.0)])

    # === 21-32: three discontinuous ring arcs at impact ===
    arcs = [
        (0.68, -28.0, 102.0, purple_arc, 0.03),
        (1.15, 122.0, 254.0, milk_arc, 0.01),
        (1.62, 276.0, 390.0, lilac_arc, -0.02),
    ]
    for idx, (radius, start, end, mat, z) in enumerate(arcs, start=1):
        arc = curve(
            f"RAIN_ImpactArc_{idx:02d}",
            _arc_points(radius, start, end, z),
            0.024 if idx != 3 else 0.020,
            mat,
            cyclic=False,
        )
        # The strike point is the lower end of the falling line (z ≈ -1.9).
        # Keeping every impact layer on that anchor makes the return motion
        # read as one event instead of a disconnected overlay at world zero.
        _obj_keys(arc, "location", [(1, (0.0, 0.0, -1.90)), (20, (0.0, 0.0, -1.90)), (21, (0.0, 0.0, -1.90)), (32, (0.0, 0.0, -1.90)), (48, (0.0, 0.0, -1.90)), (60, (0.0, 0.0, -1.90))])
        _obj_keys(arc, "scale", [(1, (0.03, 0.03, 0.03)), (20, (0.08, 0.08, 0.08)), (21, (0.14, 0.14, 0.14)), (32, (1.0, 1.0, 1.0)), (48, (1.14, 1.14, 1.14)), (60, (1.16, 1.16, 1.16))])
        _mat_keys(mat, [(1, 0.0), (20, 0.0), (22, 0.72), (27, 1.0), (38, 0.78), (48, 0.38), (60, 0.0)])

    # === 21-48: a handful of launched fragments, never beyond radius 2 BU ===
    for idx in range(5):
        angle = math.radians(18.0 + idx * 68.0 + rng.uniform(-8.0, 8.0))
        length = rng.uniform(0.16, 0.30)
        shard = curve(
            f"RAIN_FlyingShard_{idx+1:02d}",
            [(0.0, 0.0, 0.0), (length, 0.0, rng.uniform(-0.03, 0.03))],
            rng.uniform(0.018, 0.028),
            shard_mat if idx % 2 else milk_fragment,
        )
        # Keep the local shard in XY and launch it radially from the strike point.
        shard.rotation_euler[2] = angle
        dist = 0.78 + idx * 0.18
        target = (math.cos(angle) * dist, math.sin(angle) * dist, rng.uniform(0.18, 0.56))
        _obj_keys(shard, "location", [(1, (0.0, 0.0, -1.88)), (20, (0.0, 0.0, -1.88)), (25, (0.0, 0.0, -1.88)), (33, target), (48, (target[0] * 1.08, target[1] * 1.08, target[2] + 0.10)), (60, (target[0] * 1.08, target[1] * 1.08, target[2] + 0.10))])
        _obj_keys(shard, "scale", [(1, (0.01, 0.01, 0.01)), (20, (0.02, 0.02, 0.02)), (25, (0.35, 0.35, 0.35)), (33, (1.0, 1.0, 1.0)), (48, (0.72, 0.72, 0.72)), (60, (0.01, 0.01, 0.01))])
    _mat_keys(shard_mat, [(1, 0.0), (20, 0.0), (24, 0.55), (32, 1.0), (45, 0.55), (60, 0.0)])

    # === 49-60: all layers taper to a pinprick, then vanish ===
    # Keep a short residual glint to make the last beat legible without adding
    # geometry outside the frame.
    residual = curve(
        "RAIN_ResidualGlint",
        [(-0.20, 0.0, 0.0), (0.20, 0.0, 0.0)],
        0.014,
        milk_residual,
    )
    _obj_keys(residual, "location", [(1, (0.0, 0.0, -1.90)), (48, (0.0, 0.0, -1.90)), (54, (0.0, 0.0, -1.90)), (60, (0.0, 0.0, -1.90))])
    _obj_keys(residual, "scale", [(1, (0.01, 0.01, 0.01)), (45, (0.01, 0.01, 0.01)), (49, (0.35, 0.35, 0.35)), (54, (0.18, 0.18, 0.18)), (60, (0.01, 0.01, 0.01))])
    _mat_keys(milk_residual, [(1, 0.0), (20, 0.0), (32, 0.95), (45, 0.52), (49, 0.35), (54, 0.16), (60, 0.0)])

    return {
        "prefix": "RAIN",
        "timeline": {"preflash": (1, 10), "fall": (11, 20), "impact": (21, 32), "spread": (33, 48), "extinguish": (49, 60)},
        "max_radius_bu": 1.90,
        "fall_span_bu": 5.0,
        "layers": 3,
    }
