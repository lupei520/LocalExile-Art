"""Carry static painted surfaces through object/morph baking and face splits.

Blender only. Save materials once because each rig is built in an empty scene.
"""
from typing import NamedTuple

import bpy
import numpy as np


class PaintError(ValueError):
    """The source cannot be represented by a static, single-UV surface."""


class Face(NamedTuple):
    material: str
    uv: tuple
    normals: tuple


def has_textures(objects):
    return any(node.type == 'TEX_IMAGE' and any(o.is_linked for o in node.outputs)
               for obj in objects for slot in obj.material_slots
               if slot.material and slot.material.node_tree for node in slot.material.node_tree.nodes)


def _input(socket):
    return socket.links[0].from_node if socket.is_linked else None


def _check_material(mat):
    tree = mat.node_tree
    if mat.library or not tree or tree.animation_data or mat.animation_data:
        raise PaintError(f'{mat.name} 需要本地、无关键帧的 Principled 材质')
    output = next((n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output), None)
    shader = _input(output.inputs['Surface']) if output else None
    if not shader or shader.type != 'BSDF_PRINCIPLED':
        raise PaintError(f'{mat.name} 需将 Principled BSDF 直接接到材质输出')
    images = set()
    for socket in shader.inputs:
        if not socket.is_linked:
            continue
        node = _input(socket)
        if socket.name == 'Alpha':
            if node.type == 'MATH' and node.operation in ('GREATER_THAN', 'LESS_THAN'):
                linked = [s for s in node.inputs if s.is_linked]
                if len(linked) != 1:
                    raise PaintError(f'{mat.name} 需要固定的 Alpha 裁切阈值')
                socket = linked[0]
                node = _input(socket)
            if node != _input(shader.inputs['Base Color']) or socket.links[0].from_socket.name != 'Alpha':
                raise PaintError(f'{mat.name} 需要使用底色贴图的 Alpha 通道')
        elif socket.name not in ('Base Color', 'Emission Color') or socket.links[0].from_socket.name != 'Color':
            raise PaintError(f'{mat.name} 的 {socket.name} 接线无法保留，请使用直连底色或发光贴图')
        if (node.type != 'TEX_IMAGE' or node.projection != 'FLAT' or node.inputs['Vector'].is_linked
                or not node.image or node.image.source != 'FILE' or node.image.file_format != 'PNG'):
            raise PaintError(f'{mat.name} 需要直接使用默认 UV 的静态 PNG 贴图')
        image = node.image
        if not image.packed_file:
            try:
                image.pack()
            except (OSError, RuntimeError) as exc:
                raise PaintError(f'{mat.name} 无法嵌入贴图 {image.name}') from exc
        if not image.packed_file or not all(image.size):
            raise PaintError(f'{mat.name} 贴图缺失或无法读取 {image.name}')
        images.add(image.name)
    return sorted(images)


def _layout(obj, mesh):
    slots = [s.material.original.name if s.material else '' for s in obj.material_slots]
    ids = np.empty(len(mesh.polygons), dtype=np.int32)
    mesh.polygons.foreach_get('material_index', ids)
    used = set(ids.tolist())
    if any(i >= len(slots) or not slots[i] for i in used):
        raise PaintError(f'{obj.name} 有面没有指定材质')
    names = {i: slots[i] for i in used}
    layer = next((uv for uv in mesh.uv_layers if uv.active_render), mesh.uv_layers.active)
    uv = np.full((len(mesh.loops), 2), .5, dtype=np.float32)
    if layer:
        layer.uv.foreach_get('vector', uv.ravel())
        if not np.isfinite(uv).all():
            raise PaintError(f'{obj.name} 有无效 UV 坐标')
    return names, ids, uv, bool(layer)


def capture(obj, mesh, paints):
    layout = _layout(obj, mesh)
    names, ids, uv, has_uv = layout
    for index, name in names.items():
        mat = obj.material_slots[index].material.original
        if name not in paints:
            paints[name] = _check_material(mat)
        if paints[name] and not has_uv:
            raise PaintError(f'{obj.name} 使用贴图但没有 UV 展开')
    normals = np.empty((len(mesh.loops), 3), dtype=np.float32)
    mesh.corner_normals.foreach_get('vector', normals.ravel())
    faces = []
    for poly, index in zip(mesh.polygons, ids, strict=True):
        span = slice(poly.loop_start, poly.loop_start + poly.loop_total)
        faces.append(Face(names[index], tuple(uv[span].ravel()), tuple(map(tuple, normals[span]))))
    return faces, layout


def check_layout(obj, mesh, previous):
    names, ids, uv, has_uv = _layout(obj, mesh)
    if names != previous[0] or not np.array_equal(ids, previous[1]):
        raise PaintError(f'{obj.name} 的面材质分配随时间变化')
    if has_uv != previous[3] or not np.allclose(uv, previous[2], rtol=0, atol=1e-6):
        raise PaintError(f'{obj.name} 的 UV 随时间变化，无法烘焙为固定贴图')


def save_library(path, names):
    bpy.data.libraries.write(str(path), {bpy.data.materials[n] for n in names},
                             path_remap='ABSOLUTE', fake_user=True, compress=True)


def apply(mesh, library, names, corners):
    with bpy.data.libraries.load(str(library), link=False) as (_, data):
        data.materials = list(names)
    for name, mat in zip(names, data.materials, strict=True):
        if not mat or mat.name != name:
            raise PaintError(f'分层时无法恢复材质 {name}')
        mesh.materials.append(mat)
    mesh.uv_layers.new().uv.foreach_set('vector', [v for face in corners for v in face.uv])
    mesh.normals_split_custom_set([n for face in corners for n in face.normals])
