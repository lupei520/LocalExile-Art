"""Sample the POINT Radiance meshes and morphs authored by art/spells/loom.py."""
import bpy
import numpy as np
from mathutils import Vector


def palette(rgb, limit=16):
    """Deterministic variance splits in square-root space, retaining HDR energy."""
    tones = np.sqrt(rgb)
    buckets = [np.arange(len(tones))]
    while len(buckets) < limit:
        # Split the cluster with the largest remaining squared error.
        scores = [np.var(tones[b], axis=0)*len(b) for b in buckets]
        i, axis = divmod(int(np.argmax(scores)), 3)
        if scores[i][axis] < 1e-8:
            break
        group = buckets.pop(i)
        values = tones[group, axis]
        left = values <= values.mean()
        if left.all() or not left.any():
            buckets.append(group)
            break
        buckets.extend((group[left], group[~left]))
    labels = np.empty(len(rgb), dtype=np.int32)
    swatches = []
    for i, group in enumerate(buckets):
        color = rgb[group].mean(axis=0)
        peak = max(float(color.max()), 1.)
        swatches.append((tuple(map(float, color/peak)), min(16., peak)))
        labels[group] = i
    return [swatches[i] for i in labels]


def surface(mesh, peak):
    layer = mesh.color_attributes.get('Radiance')
    if not layer or layer.domain != 'POINT' or layer.data_type != 'FLOAT_COLOR':
        raise ValueError(f'{mesh.name}: expected POINT FLOAT_COLOR Radiance')
    rgba = np.empty((len(mesh.vertices), 4), dtype=np.float32)
    layer.data.foreach_get('color', rgba.ravel())
    # Alpha in this attribute is absorption. Only object alpha multiplies light.
    rgb = np.maximum(rgba[:, :3], 0.) * peak
    if not np.isfinite(rgb).all():
        raise ValueError(f'{mesh.name}: non-finite radiance')
    loops = np.empty(len(mesh.loops), dtype=np.int32)
    mesh.loops.foreach_get('vertex_index', loops)
    offsets = np.empty(len(mesh.polygons), dtype=np.int32)
    mesh.polygons.foreach_get('loop_start', offsets)
    ends = np.append(offsets[1:], len(loops))
    light = rgb[loops]
    average = np.add.reduceat(light, offsets, axis=0)/(ends-offsets)[:, None]
    # Native swatches are opaque. Exclude the transparent fringe on both sides
    # of soft ribbons and the faint outer rings of a light pool.
    intensity = light.max(axis=1)
    fringe = np.minimum.reduceat(intensity, offsets) <= 1e-6
    bright = average.max(axis=1)
    # Mixed meshes also contain broad dim halos in front of luminous cores.
    # Cull these by relative intensity without erasing standalone light pools.
    # The two centre strips of a ribbon sit between two dark shoulders.
    # Retain their dim tips, including those in a bright mixed mesh.
    ribbons = np.zeros(len(bright), dtype=bool)
    shoulders = fringe[:-3] & ~fringe[1:-2] & ~fringe[2:-1] & fringe[3:]
    ribbons[1:-2] |= shoulders
    ribbons[2:-1] |= shoulders
    cutoff = min(.58, bright.max()*.40)
    keep = np.flatnonzero(~fringe & (bright >= np.where(ribbons, min(cutoff, .14), cutoff)))
    if not len(keep) and bright.max() > 0:
        keep = np.flatnonzero(bright >= bright.max()*.48)
    selected, colors = [], []
    skip = -1
    for i in keep:
        if i == skip:
            continue
        face = loops[offsets[i]:ends[i]]
        # loom.Mesh.stroke builds five points per row with two equally lit
        # central quads. Join just those coplanar-width halves along the spine.
        a = face[0]
        if (0 < i < len(ends)-2 and fringe[i-1] and fringe[i+2] and not fringe[i+1]
                and tuple(face) == (a, a+1, a+6, a+5)
                and tuple(loops[offsets[i+1]:ends[i+1]]) == (a+1, a+2, a+7, a+6)
                and np.allclose(average[i], average[i+1])):
            face = (a, a+2, a+7, a+5)
            skip = i+1
        selected.append(face)
        colors.append(average[i])
    if not selected:
        return None
    used, ids = np.unique(np.concatenate(selected), return_inverse=True)
    faces = [tuple(map(int, face)) for face in np.split(ids, np.cumsum(list(map(len, selected)))[:-1])]
    # Recover some of the additive light lost to opaque, depth-tested surfaces.
    colors = np.asarray(colors)
    return used, faces, colors * (1. + np.minimum(2., colors.max(axis=1, keepdims=True)))


def coordinates(mesh):
    xyz = np.empty((len(mesh.vertices), 3), dtype=np.float32)
    mesh.vertices.foreach_get('co', xyz.ravel())
    return xyz


def sample_spell(scene, job, camera, radiance, track, epsilon):
    first, last = job['frames']
    objects = [o for o in scene.objects if o.type in ('MESH', 'CURVE')]
    for ob in objects:
        if ob.type != 'MESH' or ob.modifiers or len(ob.data.materials) != 1 or not ob.active_material:
            raise ValueError(f'{ob.name}: expected an unmodified Spell Atlas mesh')
    materials = {o.active_material for o in objects}
    history = {o: [] for o in objects}
    poses = {o: {} for o in objects if o.data.shape_keys}
    for f in range(first, last+1):
        scene.frame_set(f)
        deps = bpy.context.evaluated_depsgraph_get()
        gains = {m: radiance(m)[1] for m in materials}
        for ob in objects:
            gain = 0. if ob.hide_render else max(0., ob.color[3])*gains[ob.active_material]
            history[ob].append((ob.matrix_world.copy(), 0., 1., 1., gain))
            if gain and ob in poses:
                poses[ob][f-first] = coordinates(ob.evaluated_get(deps).data)
    scene.frame_set(job['coverFrame'])
    surfaces, omitted = {}, []
    for ob, rows in history.items():
        peak = max(row[4] for row in rows)
        data = surface(ob.data, peak) if peak else None
        if data is None:
            omitted.append(ob.name)
        else:
            surfaces[ob] = data
    if not surfaces:
        raise ValueError('spell has no visible radiance')
    swatches = iter(palette(np.concatenate([data[2] for data in surfaces.values()])))
    parts, morphs = [], []
    for ob, (used, faces, colors) in surfaces.items():
        mats = [next(swatches) for _ in colors]
        rows = history[ob]
        if ob not in poses:
            points = coordinates(ob.data)[used]
            center = points.mean(axis=0)
            parts.append(((points-center).tolist(), faces, mats, track(rows, Vector(center), 0., 1.)))
            continue
        # Each sampled pose is one rigid bone across all colour regions. Follow
        # the actual centroid even between poses, especially on long projectiles.
        samples = poses.pop(ob)
        visible = list(samples)
        centers = {t: Vector(points[used].mean(axis=0)) for t, points in samples.items()}
        count = min(len(visible), len(ob.data.shape_keys.key_blocks), max(3, 15800//len(used)))
        frames = []
        bounds = np.rint(np.linspace(0, len(visible), count+1)).astype(int)
        for start, end in zip(bounds, bounds[1:]):
            interval = visible[start:end]
            pose = int(interval[len(interval)//2])
            frames.append(first+pose)
            points = samples[pose][used]
            center = centers[pose]
            motion = track(rows, center, 0., 1.)
            for t, (_, rot, scale) in enumerate(motion):
                if t < interval[0] or t > interval[-1]:
                    scale = (epsilon,)*3
                motion[t] = (tuple(rows[t][0] @ centers.get(t, center)), rot, scale)
            parts.append(((points-np.array(center)).tolist(), faces, mats, motion))
        morphs.append(dict(name=ob.name, shapeKeys=len(ob.data.shape_keys.key_blocks)-1, poseFrames=frames))
    return parts, dict(camera=camera, objects=len(objects), tracks=len(parts), inactive=omitted,
                       proceduralMaterials=sorted(m.name for m in materials), morphs=morphs,
                       paletteSize=len({m for _, _, mats, _ in parts for m in mats}))
