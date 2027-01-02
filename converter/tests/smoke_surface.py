"""Blender smoke check: static painted surfaces preserve every authored TRS."""
import json
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vfxbridge import bake

folder = Path(sys.argv[sys.argv.index('--')+1])
folder.mkdir(parents=True, exist_ok=False)
scene = bpy.context.scene
job = dict(id=scene['work_id'], frames=[scene.frame_start, scene.frame_end],
           coverFrame=47, surfaceBake=True)
parts, summary = bake.sample(scene, job, folder)
surfaces = {row['material']: row for row in summary['surfaceBakes']}
assert len(surfaces) >= 2
checked, maximum = 0, 0.
for coords, faces, paint, motion in parts:
    entry = surfaces.get(paint[0].material)
    if entry is None:
        continue
    source = scene.objects[entry['object']]
    center = sum((v.co for v in source.data.vertices), Vector())/len(source.data.vertices)
    ids = sorted({0, len(coords)//3, 2*len(coords)//3, len(coords)-1})
    for index, (location, rotation, scale) in enumerate(motion):
        scene.frame_set(job['frames'][0]+index)
        world = source.matrix_world.copy()
        if min(abs(s) for s in world.to_scale()) < 1e-7:
            continue
        rebuilt = Matrix.LocRotScale(Vector(location), Quaternion(rotation), Vector(scale))
        for vertex in ids:
            expected = world @ (Vector(coords[vertex])+center)
            actual = rebuilt @ Vector(coords[vertex])
            maximum = max(maximum, (expected-actual).length)
            checked += 1
assert checked > 500, checked
assert maximum < 1e-4, maximum
result = dict(revision=scene.get('design_revision'), surfaces=list(surfaces),
              checkedVerticesAtFrames=checked, maxWorldError=maximum,
              limitation=summary['surfaceBakeLimitations'])
(folder/'result.json').write_text(json.dumps(result, indent=2), 'utf-8')
print('SURFACE_MOTION_OK', json.dumps(result), flush=True)
