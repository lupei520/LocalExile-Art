"""Retain Blender-space normals before glTF packs them as local corner angles."""
import inspect
import sys

import bpy
import numpy as np

from .common import B2P


def _helpers():
    if not bpy.app.background or bpy.app.version < (5, 2, 0):
        return None
    sys.path.insert(0, str(B2P/'blender'))
    try:
        from b2p_common import cache_bind_normals, cached_bind_normals
        from io_scene_gltf2.blender.imp import mesh as importer
    except ImportError:
        return None
    finally:
        sys.path.pop(0)
    fn = getattr(importer, 'set_poly_smoothing', None)
    if not inspect.isfunction(fn) or tuple(inspect.signature(fn).parameters) != (
            'gltf', 'pymesh', 'mesh', 'vert_normals', 'loop_vidxs'):
        return None
    return importer, cache_bind_normals, cached_bind_normals


def import_glb(glb):
    def run():
        return bpy.ops.import_scene.gltf(filepath=str(glb), import_pack_images=True, disable_bone_shape=True,
                                         merge_vertices=False, import_merge_material_slots=False)

    helpers = _helpers()
    if not helpers:
        status = run()
        return status, dict(cached=[], skipped=list(bpy.data.meshes.keys()), available=False, isolatedFaces=0)
    importer, cache, _ = helpers
    original = importer.set_poly_smoothing
    pending = {}
    report = dict(cached=[], skipped=[], available=True, isolatedFaces=0)

    # This background worker imports one local GLB at a time. Blender's public
    # mesh hooks run before or after the whole conversion. Only this step sees
    # the normals after axis, joint and bind-pose transforms, before encoding.
    def capture(gltf, pymesh, mesh, vert_normals, loop_vidxs):
        pending[mesh] = (vert_normals.copy(), loop_vidxs.copy())
        result = original(gltf, pymesh, mesh, vert_normals, loop_vidxs)
        # A collapsed triangle gives the local corner-normal frame no reliable
        # direction. Keep its indices but exclude it from adjacent smooth fans
        # before Blender encodes the editable normals on the surviving faces.
        if len(vert_normals) and len(mesh.polygons):
            areas = np.empty(len(mesh.polygons), dtype='f')
            mesh.polygons.foreach_get('area', areas)
            collapsed = np.flatnonzero(areas == 0)
            for index in collapsed:
                mesh.polygons[index].use_smooth = False
            report['isolatedFaces'] += len(collapsed)
        return result

    importer.set_poly_smoothing = capture
    try:
        status = run()
    finally:
        importer.set_poly_smoothing = original
    if 'FINISHED' in status:
        for mesh in bpy.data.meshes:
            captured = mesh in pending and cache(mesh, *pending[mesh])
            report['cached' if captured else 'skipped'].append(mesh.name)
    return status, report


def verify_cache(report):
    if report['cached']:
        helpers = _helpers()
        if not helpers:
            raise ValueError('保存后无法读取顶点法线备份')
        _, _, read = helpers
        for name in report['cached']:
            if read(bpy.data.meshes[name]) is None:
                raise ValueError(f'保存后顶点法线备份变化 {name}')
