"""Original Cinder Beacon VFX generator (ART-VFX-002).

A soft, hollow crescent of mint-white fire travels across frame, then opens
into a warm cinder bloom. Geometry is built in the local XZ plane so the
whole layered effect can be keyed as a single readable traveling silhouette.
"""

import math
import random

import bpy
from common import camera, glow, curve, keys

PREFIX = "CINDER"


def _sample(points, steps=6):
    """Smooth editable control polylines with deterministic Catmull–Rom samples."""
    if len(points) < 3:
        return points
    sampled = []
    for i in range(len(points)-1):
        p0, p1 = points[max(i-1, 0)], points[i]
        p2, p3 = points[i+1], points[min(i+2, len(points)-1)]
        for j in range(steps):
            t = j / steps
            t2, t3 = t*t, t*t*t
            sampled.append(tuple(.5*((2*b)+(-a+c)*t+(2*a-5*b+4*c-d)*t2+(-a+3*b-3*c+d)*t3)
                                 for a,b,c,d in zip(p0,p1,p2,p3)))
    sampled.append(points[-1])
    return sampled


def _curve(name, points, radius, material):
    # Curves need separate Emission actions: shared sockets made each object's
    # later schedule overwrite the core/wake/curl timing of other objects.
    local_material = material.copy()
    local_material.name = name + " · emission"
    return curve(name, _sample(points), radius, local_material, cyclic=False)


def _mat_strength(mat, energy, pairs):
    socket = mat.node_tree.nodes["Emission"].inputs["Strength"]
    keys(socket, "default_value", [(f, max(0.0, v * energy)) for f, v in pairs])


def _animated_group(obj, energy, loc_pairs, scale_pairs, strength_pairs):
    keys(obj, "location", loc_pairs)
    keys(obj, "scale", scale_pairs)
    _mat_strength(obj.data.materials[0], energy, strength_pairs)


def build(scene, seed, energy):
    """Create an editable, silent 1–72 frame Cinder Beacon effect."""
    rng = random.Random(seed)
    energy = max(0.05, float(energy))
    # 10 BU horizontal ortho span; moving focal and bloom stay well inside frame.
    camera(scene, (0.0, -15.0, 0.0), (0.0, 0.0, 0.0), 10.0)

    mint = glow(PREFIX + "_MintCore", (0.62, 1.0, 0.83), 5.0)
    cream = glow(PREFIX + "_IvoryRim", (1.0, 0.82, 0.55), 3.2)
    orange = glow(PREFIX + "_Cinder", (1.0, 0.20, 0.045), 3.8)
    violet = glow(PREFIX + "_Violet", (0.42, 0.16, 0.72), 2.4)

    travel = [(1, (-2.75, 0, -.25)), (12, (-2.60, 0, -.12)), (20, (-2.25, 0, .05)),
              (21, (-2.15, 0, .07)), (52, (2.05, 0, .34)), (53, (2.05, 0, .34)),
              (64, (2.10, 0, .38)), (72, (2.15, 0, .40))]
    # Hollow, right-open crescent; no pointed projectile silhouette.
    core = _curve(PREFIX + "_HollowCrescentCore",
        [(-.56, 0, -.68, .12), (-.93, 0, -.34, .72), (-.96, 0, .10, 1),
         (-.69, 0, .56, .83), (-.22, 0, .79, .42), (.30, 0, .70, .08)], .105, mint)
    _animated_group(core, energy, travel,
        [(1, (.05,)*3), (12, (.20,)*3), (20, (.83,)*3), (21, (1,)*3),
         (52, (1,)*3), (53, (.86,)*3), (64, (.15,)*3), (72, (.01,)*3)],
        [(1, 0), (12, .15), (20, .85), (21, 1), (48, 1.05), (52, 1.20),
         (53, 1.55), (56, 1.15), (64, .40), (72, .02)])

    inner = _curve(PREFIX + "_WarmInnerFilament",
        [(-.47, -.04, -.48, .10), (-.70, -.04, -.10, .7), (-.62, -.04, .30, .9),
         (-.28, -.04, .53, .55), (.08, -.04, .48, .05)], .035, cream)
    _animated_group(inner, energy, travel,
        [(1, (.001,)*3), (20, (.85,)*3), (21, (1,)*3), (52, (1,)*3),
         (53, (1.16,)*3), (64, (.1,)*3), (72, (.001,)*3)],
        [(1, 0), (18, .25), (21, .65), (52, .75), (53, 1.15), (64, .18), (72, 0)])
    violet_arc = _curve(PREFIX + "_VioletBrokenArc",
        [(.08, .06, -.58, .1), (.49, .06, -.36, .8), (.62, .06, .04, .75),
         (.43, .06, .41, .08)], .045, violet)
    _animated_group(violet_arc, energy, travel,
        [(1, (.001,)*3), (20, (.8,)*3), (21, (1,)*3), (52, (1,)*3),
         (53, (1.12,)*3), (64, (.1,)*3), (72, (.001,)*3)],
        [(1, 0), (20, .45), (21, .52), (52, .55), (53, .95), (64, .08), (72, 0)])

    # Long, tapered heat wakes anchor the movement; the two tones remain distinct.
    for name, points, mat, radius in [
        (PREFIX + "_WakeUpper", [(-.35, .10, .36, .02), (-.90, .10, .62, .52),
          (-1.55, .10, .48, .22), (-2.15, .10, .70, .01)], mint, .055),
        (PREFIX + "_WakeLower", [(-.30, .13, -.30, .02), (-.90, .13, -.62, .50),
          (-1.48, .13, -.40, .18), (-2.00, .13, -.72, .01)], orange, .045),
    ]:
        obj = _curve(name, points, radius, mat)
        _animated_group(obj, energy, travel,
            [(1, (.001,)*3), (15, (.45,)*3), (21, (1,)*3), (48, (1,)*3),
             (53, (.72,)*3), (61, (.12,)*3), (72, (.001,)*3)],
            [(1, 0), (20, .25), (30, .48), (48, .35), (53, .75), (61, .12), (72, 0)])

    # The frame-53 bloom: warm outward curls peak together, then contract to embers.
    for i in range(7):
        ang = i * math.tau / 7.0 + rng.uniform(-.16, .16)
        r0, r1 = rng.uniform(.35, .62), rng.uniform(.92, 1.28)
        bend = rng.uniform(-.22, .22)
        points = [(math.cos(ang)*r0, -.10, math.sin(ang)*r0, .10),
                  (math.cos(ang+bend)*(r0+r1)*.53, -.10,
                   math.sin(ang+bend)*(r0+r1)*.53, .72),
                  (math.cos(ang)*r1, -.10, math.sin(ang)*r1, .02)]
        mat = orange if i % 3 else cream
        obj = _curve(f"{PREFIX}_BloomCurl_{i:02d}", points, rng.uniform(.035, .060), mat)
        _animated_group(obj, energy,
            [(1, (2.05, 0, 0)), (48, (2.05, 0, 0)), (52, (2.05, 0, 0)),
             (53, (2.05, 0, 0)), (64, (2.05, 0, 0)), (72, (2.05, 0, 0))],
            [(1, (.001,)*3), (48, (.001,)*3), (52, (.18,)*3), (53, (1,)*3),
             (57, (.72,)*3), (64, (.08,)*3), (72, (.001,)*3)],
            [(1, 0), (51, 0), (53, 1.10), (57, .62), (64, .08), (72, 0)])

    for i in range(14):
        angle, radius = rng.uniform(0, math.tau), rng.uniform(.34, 1.18)
        dx, dz, y = math.cos(angle)*radius, math.sin(angle)*radius, rng.uniform(-.18, .02)
        size = rng.uniform(.025, .060)
        obj = _curve(f"{PREFIX}_Ember_{i:02d}",
            [(dx-size, y, dz-size*.35, .08), (dx, y, dz, 1),
             (dx+size, y, dz+size*.35, .04)], size*.38, orange if i % 4 else violet)
        drift = rng.uniform(.12, .42)
        _animated_group(obj, energy,
            [(1, (2.05, 0, 0)), (50, (2.05, 0, 0)), (53, (2.05, 0, 0)),
             (64, (2.05+math.cos(angle)*drift, 0, math.sin(angle)*drift)),
             (72, (2.05+math.cos(angle)*drift*1.35, 0, math.sin(angle)*drift*1.35))],
            [(1, (.001,)*3), (50, (.001,)*3), (53, (1,)*3), (60, (.68,)*3),
             (68, (.28,)*3), (72, (.001,)*3)],
            [(1, 0), (52, 0), (53, rng.uniform(.8, 1.25)), (60, .55), (68, .18), (72, 0)])

    for i in range(5):
        x, z = rng.uniform(-1, 1), rng.uniform(-1.45, 1.45)
        obj = _curve(f"{PREFIX}_DriftMote_{i:02d}",
            [(x, .22, z, .1), (x+.025, .22, z+.045, 1), (x+.05, .22, z, .1)], .018, cream)
        _animated_group(obj, energy, travel,
            [(1, (.001,)*3), (20, (.5,)*3), (21, (.7,)*3), (52, (.7,)*3),
             (53, (1,)*3), (64, (.18,)*3), (72, (.001,)*3)],
            [(1, 0), (20, .18), (52, .20), (53, .45), (64, .08), (72, 0)])

    scene.frame_set(1)
