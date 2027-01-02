"""Approximate the additive and mineral brushes with opaque native triangles."""
from math import ceil, sqrt
from random import Random

from mathutils import Vector, noise


def node(mat, kind):
    return next((n for n in mat.node_tree.nodes if n.type == kind), None)


def mist(mesh, mask, mat, peak, palette):
    """Distribute fixed, disconnected patches over the authored quad grid.

    Native swatches write depth. Shrinking cells leaves room for geometry behind
    a halo. Keep the distribution in object space so it follows its rigid track.
    """
    color, power = peak
    flow = node(mat, 'TEX_NOISE')
    freq = flow.inputs['Scale'].default_value if flow else 0
    shift = Vector((0, 0, flow.inputs['W'].default_value if flow else 0))
    levels = [(color, min(16., power * f)) for f in (.014, .07, .21, .53, 1.18)]
    weights = [v.value for v in mask.data]
    coords = [v.co.copy() for v in mesh.vertices]
    verts, faces = [], []
    # Subdivide broad cells, limiting the cost of large shock waves. The centre
    # ring in a radial grid has coincident points, so sample inside each cell.
    # Limit the double-sided geometry to 5600 cells (44800 vertices) per brush.
    cap = max(1, min(4, int(sqrt(5600 / len(mesh.polygons)))))
    rand = Random(mesh.name).random
    for p in mesh.polygons:
        a, b, c, d = (coords[i] for i in p.vertices)
        wa, wb, wc, wd = (weights[i] for i in p.vertices)
        if max(wa, wb, wc, wd) <= 0:
            continue
        nu = min(cap, max(1, ceil(max((b-a).length, (c-d).length) / .14)))
        nv = min(cap, max(1, ceil(max((d-a).length, (c-b).length) / .14)))
        for i in range(nu):
            for j in range(nv):
                u, v = (i+.15+.7*rand()) / nu, (j+.15+.7*rand()) / nv
                w = (wa*(1-u)+wb*u)*(1-v) + (wd*(1-u)+wc*u)*v
                centre = a.lerp(b, u).lerp(d.lerp(c, u), v)
                # A spatial proxy for the shader's animated 4D density. Keyed
                # material strength is still sampled separately for every frame.
                density = 1.
                if freq:
                    n = noise.fractal(centre*freq + shift, .8, 2., 4)
                    density = max(.035, min(2.5, .62 + 1.7*n))
                intensity = min(1., w*density)
                if rand() > min(1., 1.4 * intensity**.44):
                    continue
                scale = min(1.08, .48 + .62*intensity**.5 + .18*rand())
                du = (b-a).lerp(c-d, v) * (.5 * scale / nu)
                dv = (d-a).lerp(c-b, u) * (.5 * scale / nv)
                if du.cross(dv).length_squared < 1e-20:
                    continue
                # A skewed diamond breaks up the regular grid. Export both sides
                # with independent normals. Native materials cull back faces.
                cell = (centre-du*1.35 + dv*(rand()-.5), centre-dv*1.26 + du*(rand()-.5),
                        centre+du*1.35 + dv*(rand()-.5), centre+dv*1.26 + du*(rand()-.5))
                level = sum(intensity > t for t in (.035, .105, .245, .54))
                for points in (cell, cell[::-1]):
                    start = len(verts)
                    verts.extend(points)
                    faces.append((start, start+1, start+2, start+3))
                    palette.append(levels[level])
    return verts, faces


def mineral(mesh, mat, peak, camera, world):
    """Sample the authored colour ramp per facet with a fixed reference rim."""
    ramp = node(mat, 'VALTORGB')
    grain = node(mat, 'TEX_NOISE')
    if not ramp or not grain or not node(mat, 'LAYER_WEIGHT'):
        return None
    freq = grain.inputs['Scale'].default_value
    molten = node(mat, 'TEX_VORONOI')
    rim = next((n.inputs[1].default_value for n in mat.node_tree.nodes
                if n.type == 'MATH' and n.operation == 'MULTIPLY' and n.inputs[0].is_linked
                and getattr(n.inputs[0].links[0].from_node, 'operation', '') == 'POWER'), 0.)
    direction = camera.matrix_world.to_3x3().col[2].normalized()
    normal = world.to_3x3().inverted_safe().transposed()
    axes = list(zip(*(v.co for v in mesh.vertices)))
    lower = Vector(tuple(map(min, axes)))
    span = Vector(tuple(map(max, axes))) - lower
    stops = (.38, .48, .53, .58, .65, .75, .85, .97)
    levels = [(tuple(ramp.color_ramp.evaluate(s)[:3]), peak[1]) for s in stops]
    palette = []
    for face in mesh.polygons:
        xyz = Vector([v / max(1e-8, length) for v, length in zip(face.center - lower, span)])
        value = .49 + .22 * noise.fractal(xyz*freq, .8, 2., 4)
        if molten:
            distances, _ = noise.voronoi(xyz * molten.inputs['Scale'].default_value)
            gap = distances[1] - distances[0]
            value = .76*value + .64*max(0., 1-gap/.075)
        facing = abs((normal @ face.normal).normalized().dot(direction))
        value += rim * max(0., 1-facing)**2.4
        palette.append(levels[min(range(len(stops)), key=lambda i: abs(stops[i]-value))])
    return palette


def atmosphere(mesh, mat, peak, camera, world):
    """Keep a Fresnel atmosphere at its limb when the native pass writes depth.

    A transparent additive shell cannot become a complete opaque shell. Sample
    the grazing faces only and keep their density in a small shared palette.
    """
    if not node(mat, 'ADD_SHADER') or not node(mat, 'LAYER_WEIGHT'):
        return None
    direction = camera.matrix_world.to_3x3().col[2].normalized()
    normal = world.to_3x3().inverted_safe().transposed()
    color, power = peak
    nodes = mat.node_tree.nodes
    exponent = next((n.inputs[1].default_value for n in nodes if n.type == 'MATH' and n.operation == 'POWER'
                     and n.inputs[0].is_linked and n.inputs[0].links[0].from_node.type == 'LAYER_WEIGHT'), 4.6)
    feather = next((n.inputs[1].default_value for n in nodes if n.type == 'MATH' and n.operation == 'MULTIPLY'
                    and not n.inputs[1].is_linked and n.inputs[0].is_linked
                    and getattr(n.inputs[0].links[0].from_node, 'operation', '') == 'SUBTRACT'), None)
    palette = [(color, power*v) for v in (.08, .18, .34, .58, .86)]
    vertices, faces, shades = [], [], []
    for face in mesh.polygons:
        facing = abs((normal @ face.normal).normalized().dot(direction))
        if facing > .25:
            continue
        strength = (1-facing)**exponent
        if feather is not None:
            strength *= max(0., min(1., facing*feather))
        if strength < .035:
            continue
        level = min(4, int(strength*5))
        start = len(vertices)
        vertices.extend(mesh.vertices[i].co.copy() for i in face.vertices)
        faces.append(tuple(range(start, len(vertices))))
        shades.append(palette[level])
    return vertices, faces, shades
