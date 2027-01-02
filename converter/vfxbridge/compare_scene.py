"""Blender worker for evaluated per-corner motion in a pair of native imports."""
import json
import math
from pathlib import Path
import sys
import tempfile


# Absolute limits for these fixtures. Positions use the imported Blender units.
POSITION_TOLERANCE = 1e-4
LINEAR_TOLERANCE = 1e-5
WEIGHT_TOLERANCE = 1e-6


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def read(path):
    return json.loads(path.read_text('utf-8-sig'))


def samples(path, spec):
    """Yield plain arrays only. Opening the next file invalidates all bpy references."""
    import bpy
    import numpy as np

    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    scene = bpy.context.scene
    fps = scene.render.fps / scene.render.fps_base
    clips = {a['name']: a for a in spec['animations']}
    require(fps == spec['fps'] and set(bpy.data.actions.keys()) == clips.keys(),
            f'{path} unexpected fps or actions')
    meshes = sorted((o for o in scene.objects if o.type == 'MESH'), key=lambda o: o.name)
    rigs = [o for o in scene.objects if o.type == 'ARMATURE']
    require(meshes and len(rigs) == int(bool(clips)), f'{path} unexpected meshes or rig')
    rig = rigs[0] if rigs else None
    bones = sorted(rig.data.bones, key=lambda b: b.name) if rig else []
    hierarchy = [(b.name, b.parent.name if b.parent else None) for b in bones]
    rest = np.array([rig.matrix_world @ b.matrix_local for b in bones]).reshape(-1, 4, 4)

    # The bridge can split vertices at seams. Triangle corner order is stable for
    # these fixtures, so compare every corner including coincident ones.
    indices = []
    weights = []
    for obj in meshes:
        corners = np.empty(3 * len(obj.data.loop_triangles), dtype=np.int32)
        obj.data.loop_triangles.foreach_get('vertices', corners)
        require(len(corners) > 0, f'{path} empty mesh')
        indices.append(corners)
        if rig:
            groups = {g.index: g.name for g in obj.vertex_groups if g.name in rig.data.bones}
            per_vertex = [sorted((groups[g.group], g.weight) for g in v.groups if g.group in groups)
                          for v in obj.data.vertices]
            weights.extend(per_vertex[i] for i in corners)
    durations = {}
    for name, clip in clips.items():
        first, last = bpy.data.actions[name].frame_range
        require(abs(last * 1000 / fps - clip['duration_ms']) <= 1,
                f'{path} {name} duration differs from source')
        durations[name] = dict(first=first, last=last, seconds=last / fps, fps=fps)
    end = max([1] + [round(d['last']) for d in durations.values()])
    require((scene.frame_start, scene.frame_end) == (0, end), f'{path} timeline range changed')
    yield hierarchy, rest, weights, durations

    rate = spec.get("substeps", 2)
    for name in clips or [None]:
        last = 0
        if name is not None:
            rig.animation_data.action = bpy.data.actions[name]
            last = durations[name]['last']
        # Sample time zero even when the first stored key starts at frame one.
        for tick in range(math.ceil(last * rate) + 1):
            frame = min(tick / rate, last)
            scene.frame_set(int(frame), subframe=frame % 1)
            graph = bpy.context.evaluated_depsgraph_get()
            pose = np.array([rig.matrix_world @ rig.pose.bones[b.name].matrix
                             for b in bones]).reshape(-1, 4, 4)
            points = []
            for obj, corners in zip(meshes, indices):
                evaluated = obj.evaluated_get(graph)
                xyz = np.empty(3 * len(evaluated.data.vertices), dtype=np.float32)
                evaluated.data.vertices.foreach_get('co', xyz)
                world = np.asarray(evaluated.matrix_world, dtype=np.float32)
                points.append(xyz.reshape(-1, 3)[corners] @ world[:3, :3].T + world[:3, 3])
            world_points = np.concatenate(points) if len(points) > 1 else points[0]
            bounds = np.stack((world_points.min(axis=0), world_points.max(axis=0)))
            yield name, frame, pose, world_points, bounds


def cached_samples(path, spec):
    """Finish the first scene before opening another. Spill samples to disk after 64 MiB."""
    import numpy as np

    source = samples(path, spec)
    meta = next(source)
    frames = []
    with tempfile.SpooledTemporaryFile(max_size=64 * 1024 * 1024) as stream:
        for clip, frame, pose, points, bounds in source:
            frames.append((clip, frame, pose, bounds, points.shape))
            stream.write(points.astype(np.float32, copy=False).tobytes())
        stream.seek(0)
        yield meta
        for clip, frame, pose, bounds, shape in frames:
            data = stream.read(math.prod(shape) * 4)
            yield clip, frame, pose, np.frombuffer(data, dtype=np.float32).reshape(shape), bounds


def compare(first, second, spec, *, require_movement=False):
    import numpy as np

    name = spec['name']
    before = cached_samples(first, spec)
    after = samples(second, spec)
    bones, rest, weights, durations = next(before)
    bones2, rest2, weights2, durations2 = next(after)
    require(durations == durations2, f'{name} timing changed {durations} to {durations2}')
    require(bones == bones2 and len(weights) == len(weights2), f'{name} rig or weights changed')
    errors = {}

    def check(metric, value, tolerance, at=''):
        require(math.isfinite(value) and value <= tolerance,
                f'{name} {at} {metric} error {value} > {tolerance}')
        errors[metric] = max(float(value), errors.get(metric, 0))

    def matrices(a, b, at):
        # The 3x3 part checks rotation and scale together, even for collapsed bones.
        check('rotationScale', np.abs(a[:, :3, :3] - b[:, :3, :3]).max(initial=0), LINEAR_TOLERANCE, at)
        check('translation', np.abs(a[:, :3, 3] - b[:, :3, 3]).max(initial=0), POSITION_TOLERANCE, at)

    matrices(rest, rest2, 'bind')
    for i, (lhs, rhs) in enumerate(zip(weights, weights2)):
        require(lhs and len(lhs) == len(rhs), f'{name} corner {i} skin influence count changed')
        for (bone, w), (other, v) in zip(lhs, rhs):
            require(bone == other, f'{name} corner {i} changed bone {bone} to {other}')
            check('weight', abs(w - v), WEIGHT_TOLERANCE, i)
    count = 0
    movement = {}
    for row, other in zip(before, after, strict=True):
        clip, frame, pose, points, bounds = row
        at = f'{clip or "static"} frame {frame}'
        require(row[:2] == other[:2] and points.shape == other[3].shape, f'{name} {at} mismatch')
        matrices(pose, other[2], at)
        check('world', np.abs(points - other[3]).max(), POSITION_TOLERANCE, at)
        check('bounds', np.abs(bounds - other[4]).max(), POSITION_TOLERANCE, at)
        if frame == 0:
            initial = points
        if clip:
            movement[clip] = max(movement.get(clip, 0), float(np.abs(points - initial).max()))
        count += 1
    require(count and (not require_movement or all(movement[c] > POSITION_TOLERANCE for c in durations)), f'{name} motion is frozen')
    return dict(name=name, samples=count, bones=len(bones), durations=durations,
                maxMovement=movement, errors=errors)


def main(folder):
    job = read(folder/'job.json')
    for row in job['assets']:
        name = row['name']
        try:
            result = compare(Path(row['first']), Path(row['second']), row)
            result['ok'] = True
            print(name, result['samples'], result['errors'], flush=True)
        except Exception as exc:
            result = dict(name=name, ok=False, error=str(exc) or type(exc).__name__)
            print(name, result['error'], flush=True)
        (folder / row['output']).write_text(json.dumps(result, indent=2, allow_nan=False), 'utf-8')


if __name__ == '__main__':
    main(Path(sys.argv[sys.argv.index('--')+1]))
