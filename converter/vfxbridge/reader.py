"""Metadata for the self-contained, triangle-only GLBs produced by AssetPipeline.

The importer needs mesh counts, joint counts and clip timing before Blender opens
the file. The binary payload stays on disk. This is not a general glTF validator.
"""
from __future__ import annotations

from collections import Counter
import json
import os
from pathlib import Path
import struct

FLOAT32_MAX = 3.4028234663852886e38
SURFACE_PARAMETERS = frozenset(('AlbedoTransparency_TEX', 'Emissive_TEX', 'NormalGlossAO_TEX',
                                'MetallicFactor', 'RoughnessFactor', 'AlphaCutoff',
                                'EmissiveFactor', 'EmissiveColor'))


def _object(value, field):
    if not isinstance(value, dict):
        raise ValueError(f'{field} 应为 JSON 对象')
    return value


def _rows(parent, field, *, required=False):
    rows = parent.get(field, [])
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError(f'{field} 应为 JSON 对象数组')
    if required and not rows:
        raise ValueError(f'缺少 {field} 或数组为空')
    return rows


def _name(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{field} 应为非空文本')
    return value


def _number(value, field):
    # Blender stores these quantities as finite, nonnegative floats.
    if type(value) not in (float, int) or not 0 <= value <= FLOAT32_MAX:
        raise ValueError(f'{field} 应为有效的非负数值')
    return value


def _vector(value, lengths, field):
    if not isinstance(value, list) or len(value) not in lengths:
        raise ValueError(f'{field} 分量数量不符')
    for component in value:
        _number(component, field)
    return value


def _param_map(material, *, names=None):
    """Map each graph parameter to its value or texture, ignoring sampler settings."""
    _object(material, '材质')
    _object(material.get('defaultgraph', {}), 'defaultgraph')
    for tex in _rows(material, 'textures'):
        if 'filename' in tex:
            _name(tex['filename'], 'textures.filename')
    result = {}
    for graph in _rows(material, 'graphinstances'):
        if 'parent' in graph:
            _name(graph['parent'], 'graphinstances.parent')
        for item in _rows(graph, 'custom_parameters'):
            name = _name(item.get('name'), '材质参数名')
            param = _rows(item, 'parameters', required=True)[0]
            if 'path' in param or name in ('AlbedoTransparency_TEX', 'Emissive_TEX', 'NormalGlossAO_TEX'):
                _name(param.get('path'), f'{name}.path')
            value = param.get('value')
            if name in ('MetallicFactor', 'RoughnessFactor', 'AlphaCutoff'):
                _number(value, name)
            elif name == 'EmissiveFactor' and not isinstance(value, list):
                _number(value, name)
            elif name in ('EmissiveFactor', 'EmissiveColor'):
                _vector(value, (3, 4), name)
            # Arbitrary effect parameters belong to their graph instance. Only
            # explicitly requested surface parameters may be flattened by import.
            if names is not None and name not in names:
                continue
            if name in result and result[name] != param:
                raise ValueError(f'多个材质图的参数值冲突 {name}')
            result[name] = param
    return result


def _uint(value, field, *, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f'GLB {field} 不是有效整数 {value!r}')
    return value


def _at(items, index, field):
    if not isinstance(items, list) or _uint(index, field) >= len(items):
        raise ValueError(f'GLB {field} 索引超出范围 {index}')
    return _object(items[index], f'GLB {field}[{index}]')


def _read(stream, size, label):
    block = stream.read(size)
    if len(block) != size:
        raise ValueError(f'GLB {label} 不完整')
    return block


def read_glb_json(path):
    """Require a JSON chunk and a single embedded BIN chunk with valid lengths."""
    with Path(path).open('rb') as stream:
        size = os.fstat(stream.fileno()).st_size
        magic, version, length, n, kind = struct.unpack('<4sIII4s', _read(stream, 20, '文件头'))
        if ((magic, version, length, kind) != (b'glTF', 2, size, b'JSON')
                or n % 4 or n > size - 28):
            raise ValueError('需要 AssetPipeline 导出的 GLB 2.0')
        try:
            doc = json.loads(_read(stream, n, 'JSON').decode('utf-8'))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            position = exc.start if isinstance(exc, UnicodeDecodeError) else exc.pos
            raise ValueError(f'GLB JSON 数据无效，位置 {position}') from exc
        binary, tag = struct.unpack('<I4s', _read(stream, 8, '二进制块头'))
        if tag != b'BIN\0' or binary % 4 or stream.tell() + binary != size:
            raise ValueError('GLB 二进制块长度或类型无效')
    _object(doc, 'GLB')
    if _object(doc.get('asset'), 'GLB asset').get('version') != '2.0':
        raise ValueError('需要 glTF 2.0 数据')
    buffers = _rows(doc, 'buffers', required=True)
    if len(buffers) != 1 or 'uri' in buffers[0] or any('uri' in i for i in _rows(doc, 'images')):
        raise ValueError('原生 GLB 必须内嵌全部数据')
    length = _uint(buffers[0].get('byteLength'), 'buffer.byteLength', minimum=1)
    if not 0 <= binary - length <= 3:
        raise ValueError('GLB 缓冲区长度与二进制块不符')
    for view in _rows(doc, 'bufferViews', required=True):
        start = _uint(view.get('byteOffset', 0), 'bufferView.byteOffset')
        n = _uint(view.get('byteLength'), 'bufferView.byteLength', minimum=1)
        if _uint(view.get('buffer', 0), 'bufferView.buffer') != 0 or start + n > length:
            raise ValueError('GLB 缓冲视图超出范围')
    return doc


def _accessor(doc, index, shape, types=(5126,)):
    acc = _at(doc.get('accessors'), index, 'accessor')
    if acc.get('type') != shape or acc.get('componentType') not in types or 'sparse' in acc:
        raise ValueError(f'GLB 数据格式不符 {index}，需要 {shape}')
    view = _at(doc.get('bufferViews'), acc.get('bufferView'), 'bufferView')
    width = {'SCALAR': 1, 'VEC3': 3, 'VEC4': 4}[shape]
    row = width * {5121: 1, 5123: 2, 5125: 4, 5126: 4}[acc['componentType']]
    count = _uint(acc.get('count'), 'count', minimum=1)
    stride = _uint(view.get('byteStride', row), 'byteStride', minimum=row)
    offset = _uint(acc.get('byteOffset', 0), 'accessor.byteOffset')
    if offset + (count - 1) * stride + row > _uint(view.get('byteLength'), 'bufferView.byteLength'):
        raise ValueError(f'GLB 数据超出缓冲视图 {index}')
    return acc


def _clip(doc, animation):
    # The native exporter writes the final key in seconds to each time accessor.
    # Blender verifies it against the actual keyframes after saving the project.
    name = _name(animation.get('name'), 'GLB 动作名')
    channels = _rows(animation, 'channels', required=True)
    samplers = _rows(animation, 'samplers', required=True)
    paths = Counter()
    targets = set()
    seconds = 0.0
    samples = 0
    for channel in channels:
        target = _object(channel.get('target'), 'GLB 动画 target')
        _at(doc.get('nodes'), target.get('node'), 'target.node')
        path = target.get('path')
        if path not in ('translation', 'rotation', 'scale'):
            raise ValueError(f'GLB 动作 {name} 的通道路径不受支持 {path}')
        key = (target['node'], path)
        if key in targets:
            raise ValueError(f'GLB 动作 {name} 的通道重复 {key}')
        targets.add(key)
        paths[path] += 1
        sampler = _at(samplers, channel.get('sampler'), 'sampler')
        times = _accessor(doc, sampler.get('input'), 'SCALAR')
        values = _accessor(doc, sampler.get('output'), 'VEC4' if path == 'rotation' else 'VEC3')
        interpolation = sampler.get('interpolation', 'LINEAR')
        if interpolation not in ('LINEAR', 'STEP', 'CUBICSPLINE'):
            raise ValueError(f'GLB 动作 {name} 的插值方式不受支持 {interpolation}')
        factor = 3 if interpolation == 'CUBICSPLINE' else 1
        if times['count'] * factor != values['count']:
            raise ValueError(f'GLB 动作 {name} 的采样数量不符')
        start = _vector(times.get('min', [0]), (1,), f'GLB 动作 {name} 的开始时间')[0]
        end = _vector(times.get('max'), (1,), f'GLB 动作 {name} 的结束时间')[0]
        if start > end:
            raise ValueError(f'GLB 动作 {name} 的结束时间早于开始时间')
        seconds = max(seconds, float(end))
        samples = max(samples, times['count'])
    return dict(name=name, seconds=seconds, duration_ms=round(seconds * 1000, 3),
                channels=len(channels), samplers=len(samplers), samples_max=samples, paths=dict(paths))


def _material_info(mat):
    name = _name(mat.get('name'), 'GLB 材质名')
    pbr = _object(mat.get('pbrMetallicRoughness', {}), 'pbrMetallicRoughness')
    extras = _object(mat.get('extras', {}), 'GLB 材质 extras')
    if 'poe_material' in extras:
        _name(extras['poe_material'], 'poe_material')
    if 'baseColorFactor' in pbr:
        _vector(pbr['baseColorFactor'], (4,), 'baseColorFactor')
    extensions = _object(mat.get('extensions', {}), 'GLB 材质 extensions')
    ext = _object(extensions.get('KHR_materials_emissive_strength', {}), 'KHR_materials_emissive_strength')
    factor = _vector(mat['emissiveFactor'], (3,), 'emissiveFactor') if 'emissiveFactor' in mat else []
    strength = _number(ext.get('emissiveStrength', 1.0), 'emissiveStrength')
    return dict(name=name, emissive_factor=factor, emissive_strength_ext=strength,
                emissive_desired=[v * strength for v in factor] if factor else None,
                has_emissive_texture='emissiveTexture' in mat, has_base_texture='baseColorTexture' in pbr,
                base_color_factor=pbr.get('baseColorFactor'))


def glb_inventory(source):
    """Accept a GLB path or reuse a document returned by read_glb_json."""
    doc = source if isinstance(source, dict) else read_glb_json(source)
    nodes = _rows(doc, 'nodes')
    materials = _rows(doc, 'materials')
    skins = []
    for skin in _rows(doc, 'skins'):
        joints = skin.get('joints')
        if not isinstance(joints, list) or not joints:
            raise ValueError('GLB 骨架缺少 joints 数组或关节为空')
        for node in joints:
            _at(nodes, node, 'joint')
        if len(set(joints)) != len(joints):
            raise ValueError('GLB 骨架关节重复')
        skins.append(len(joints))
    vertices = triangles = primitives = 0
    meshes = _rows(doc, 'meshes', required=True)
    for mesh in meshes:
        for prim in _rows(mesh, 'primitives', required=True):
            attributes = _object(prim.get('attributes'), 'GLB attributes')
            if 'POSITION' not in attributes:
                raise ValueError('GLB 图元缺少 POSITION')
            if 'material' in prim:
                _at(materials, prim['material'], 'material')
            count = _accessor(doc, attributes['POSITION'], 'VEC3')['count']
            corners = count
            if 'indices' in prim:
                corners = _accessor(doc, prim['indices'], 'SCALAR', (5121, 5123, 5125))['count']
            if prim.get('mode', 4) != 4 or corners % 3:
                raise ValueError('原生 GLB 需要完整的三角形图元')
            triangles += corners // 3
            primitives += 1
            vertices += count
    return dict(meshes=len(meshes), nodes=len(nodes), primitives=primitives,
                triangles=triangles, unique_primitive_vertices=vertices, skins=skins,
                animations=[_clip(doc, a) for a in _rows(doc, 'animations')],
                materials=[_material_info(m) for m in materials],
                images=[dict(mime=i.get('mimeType'), name=i.get('name')) for i in _rows(doc, 'images')])
