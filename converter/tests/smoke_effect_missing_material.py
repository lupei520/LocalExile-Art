"""Retain source geometry but omit unimplemented native effect surfaces.

The fixture is an authored GLB with opaque fallback materials. Import failures
must become explicit transparent surfaces, and remain so after a fresh reopen.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

CASES = ('valid', 'missing', 'unsupported')
MISSING = 'Missing native effect material source: Metadata/Synthetic/missing.mat'


def build(folder):
    import bpy
    from vfxbridge.import_scene import import_asset

    bpy.ops.wm.read_factory_settings(use_empty=True)
    work = folder/'work'/'surfaces'
    work.mkdir(parents=True)
    entries = []
    for i, name in enumerate(CASES):
        bpy.ops.mesh.primitive_plane_add(size=1.5, location=((i-1)*2., 0., 0.))
        obj = bpy.context.object
        obj.name = name
        material = bpy.data.materials.new(name)
        material.use_nodes = True
        material['poe_material'] = 'Metadata/Synthetic/'+name+'.mat'
        bsdf = next(n for n in material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
        bsdf.inputs['Base Color'].default_value = (.3, .4, .5, 1.)
        obj.data.materials.append(material)
        entry = dict(name=name, path=material['poe_material'])
        if name == 'missing':
            entry['effectGraphError'] = MISSING
        elif name == 'unsupported':
            graph = dict(nodes=[dict(type='UnimplementedSyntheticEffect', index=0)],
                         links=[dict(src=dict(type='UnimplementedSyntheticEffect', index=0, variable='output'),
                                     dst=dict(type='AlbedoColor', stage='Texturing', variable='input'))])
            entry['effectGraph'] = dict(document=dict(graphinstances=[dict(parent='g')]),
                                        graphs={'g': graph}, textures={})
            entry['sourceMaterial'] = '{"synthetic": "source graph is deliberately unsupported"}'
        entries.append(entry)
    bpy.ops.export_scene.gltf(filepath=str(work/'native.glb'), export_format='GLB',
                              export_extras=True, export_animations=False)
    job = dict(name='surfaces', kind='effect', fps=60, glb='work/surfaces/native.glb',
               materials=entries, actions={}, warnings=[], runtime={},
               native=dict(triangles=6, skins=[], animations=[]))
    (folder/'job.json').write_text(json.dumps(job, indent=2), 'utf-8')
    import_asset(folder, job)


def verify(folder):
    import bpy
    from bpy_extras.object_utils import world_to_camera_view
    from vfxbridge.import_scene import inspect_scene

    scene = bpy.context.scene
    job = json.loads((folder/'job.json').read_text('utf-8'))
    report = inspect_scene(job)
    assert report['vertices'] == 12 and report['triangles'] == 6, report
    assert len(report['meshes']) == 3, report
    materials = {row['name']: row for row in report['materials']}
    for name in CASES:
        row = materials[name]
        assert row['sceneUsers'] == [name] and row['scenePolygonCount'] == 2, row
        mat = bpy.data.materials[name]
        assert any(n.type == 'BSDF_PRINCIPLED' for n in mat.node_tree.nodes), name
        output = next(n for n in mat.node_tree.nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output)
        source = output.inputs['Surface'].links[0].from_node
        if name == 'valid':
            assert not row['previewOmitted'] and not row['effectGraphError'], row
            assert source.type == 'BSDF_PRINCIPLED', source.type
        else:
            assert row['previewOmitted'] and row['effectGraphError'], row
            assert row['previewOmissionReason'] == row['effectGraphError'], row
            assert source.type == 'BSDF_TRANSPARENT', source.type
    assert materials['missing']['effectGraphError'] == MISSING
    assert 'UnimplementedSyntheticEffect' in materials['unsupported']['effectGraphError']
    assert any(t.name.startswith('unsupported.source.mat') for t in bpy.data.texts)
    try:
        scene.render.engine = 'CYCLES'
    except TypeError as exc:
        raise RuntimeError(str(exc)) from exc
    scene.cycles.samples = 4
    scene.cycles.use_denoising = False
    scene.render.film_transparent = True
    scene.render.resolution_x = 600
    scene.render.resolution_y = 200
    scene.render.resolution_percentage = 100
    camera = bpy.data.objects.new('Verification camera', bpy.data.cameras.new('Verification camera'))
    scene.collection.objects.link(camera)
    camera.location = (0., 0., 10.)
    camera.data.type = 'ORTHO'
    camera.data.ortho_scale = 6.
    scene.camera = camera
    scene.render.image_settings.file_format = 'OPEN_EXR'
    scene.render.image_settings.color_depth = '32'
    scene.render.filepath = str(folder/'surfaces.exr')
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(scene.render.filepath, check_existing=False)
    width, height = image.size
    pixels = list(image.pixels)
    samples = []
    for i, name in enumerate(CASES):
        from mathutils import Vector
        pos = world_to_camera_view(scene, camera, Vector(((i-1)*2., 0., 0.)))
        x, y = round(pos.x*width), round(pos.y*height)
        rgba = pixels[(y*width+x)*4:(y*width+x)*4+4]
        want = 1. if name == 'valid' else 0.
        samples.append(dict(name=name, rgba=rgba, expectedAlpha=want, ok=abs(rgba[3]-want)<1e-6))
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_depth = '8'
    bpy.data.images['Render Result'].save_render(str(folder/'surfaces.png'), scene=scene)
    result = dict(ok=all(row['ok'] for row in samples), reopened=True, report=report, samples=samples,
                  boundary='Missing or unsupported native effect surfaces are explicit omissions; no visual acceptance claim')
    (folder/'verification.json').write_text(json.dumps(result, indent=2), 'utf-8')
    if not result['ok']:
        raise AssertionError(result)


def main():
    if '--' in sys.argv:
        operation, folder = sys.argv[sys.argv.index('--')+1:]
        {'build': build, 'verify': verify}[operation](Path(folder))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    folder = parser.parse_args().out.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    from vfxbridge.common import blender
    script = Path(__file__).resolve()
    blender(script, ['build', folder], folder/'build.log')
    blender(script, ['verify', folder], folder/'reopen.log', folder/'surfaces.blend')
    print((folder/'verification.json').read_text('utf-8'))


if __name__ == '__main__':
    main()
