"""Compare indexed triangle corners of two GLBs produced by the native reader."""
import json
import struct

import numpy as np


# Errors are distances per normal and componentwise maxima for other attributes.
LIMITS = dict(position=1e-4, normal=0.01, uv=1e-6, weight=1e-6)
DTYPES = {5121: 'u1', 5123: '<u2', 5125: '<u4', 5126: '<f4'}
WIDTH = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}


class Mesh:
    def __init__(self, path):
        raw = path.read_bytes()
        magic, version, length, n, tag = struct.unpack_from('<4sIII4s', raw)
        if (magic, version, length, tag) != (b'glTF', 2, len(raw), b'JSON'):
            raise ValueError('需要 AssetPipeline 导出的 GLB 2.0')
        self.doc = json.loads(raw[20:20+n])
        size, tag = struct.unpack_from('<I4s', raw, 20+n)
        self.buffer = memoryview(raw)[28+n:]
        if tag != b'BIN\x00' or len(self.buffer) != size:
            raise ValueError('GLB 缺少完整的二进制数据')
        self.primitives = [p for mesh in self.doc['meshes'] for p in mesh['primitives']]
        if not self.primitives or len(self.doc.get('skins', [])) > 1:
            raise ValueError('每层需要至少一个图元，最多一套骨架')
        self.bones = [self.doc['nodes'][i]['name'] for s in self.doc.get('skins', []) for i in s['joints']]
        if len(set(self.bones)) != len(self.bones):
            raise ValueError('骨骼名重复')

    def array(self, index, shape):
        a = self.doc['accessors'][index]
        view = self.doc['bufferViews'][a['bufferView']]
        dtype = np.dtype(DTYPES[a['componentType']])
        width = WIDTH[shape]
        row = dtype.itemsize * width
        stride = view.get('byteStride', row)
        offset = view.get('byteOffset', 0)
        local = a.get('byteOffset', 0)
        count = a['count']
        if (a['type'] != shape or 'sparse' in a or view.get('buffer', 0) != 0 or min(local, offset) < 0
                or count < 1 or stride < row or local + (count-1)*stride + row > view['byteLength']
                or offset + view['byteLength'] > len(self.buffer)):
            raise ValueError(f'原生 GLB 数据范围或格式不符 {index}')
        values = np.ndarray((count, width), dtype, buffer=self.buffer,
                            offset=offset + local, strides=(stride, dtype.itemsize))
        if a.get('normalized'):
            values = values.astype(np.float64) / np.iinfo(dtype).max
        if not np.isfinite(values).all():
            raise ValueError(f'原生 GLB 含非有限值 {index}')
        return values

    def corners(self, p, bone_order):
        if p.get('mode', 4) != 4:
            raise ValueError('仅接受三角形图元')
        mat = self.doc['materials'][p['material']]
        ref = mat.get('extras', {}).get('poe_material') or mat['name']
        idx = self.array(p['indices'], 'SCALAR').ravel()
        if idx.size % 3 or idx.dtype.kind != 'u':
            raise ValueError('三角形角点索引异常')
        attrs = p['attributes']
        allowed = {'POSITION', 'NORMAL', 'TEXCOORD_0'} | ({'JOINTS_0', 'WEIGHTS_0'} if self.bones else set())
        if set(attrs) != allowed:
            raise ValueError(f'无法逐项比较角点属性 {list(attrs)}')
        pos = self.array(attrs['POSITION'], 'VEC3')
        normal = self.array(attrs['NORMAL'], 'VEC3')[idx]
        uv = self.array(attrs['TEXCOORD_0'], 'VEC2')[idx]
        if self.bones:
            joints = self.array(attrs['JOINTS_0'], 'VEC4')[idx]
            weights = self.array(attrs['WEIGHTS_0'], 'VEC4')[idx]
            # Compare influences by bone name, ignoring unused joint slots.
            lookup = np.array([bone_order[n] for n in self.bones])
            joints = np.where(weights > 0, lookup[np.where(weights > 0, joints, 0)], -1)
            order = np.argsort(joints, axis=1)
            joints, weights = [np.take_along_axis(a, order, axis=1) for a in (joints, weights)]
        else:
            joints = weights = np.empty((len(idx), 0))
        return ref, len(pos), idx, pos[idx], normal, uv, joints, weights


def geometry(first, second):
    lhs, rhs = Mesh(first), Mesh(second)
    order = {bone: i for i, bone in enumerate(lhs.bones)}
    if set(order) != set(rhs.bones) or len(lhs.primitives) != len(rhs.primitives):
        raise ValueError('骨骼或图元集合不同')
    errors = dict.fromkeys(LIMITS, 0.)
    vertices = [0, 0]
    corners = splits = joins = 0
    for number, (a, b) in enumerate(zip(lhs.primitives, rhs.primitives, strict=True)):
        m, n, i, p, normal, uv, j, w = lhs.corners(a, order)
        m2, n2, k, p2, normal2, uv2, j2, w2 = rhs.corners(b, order)
        if m != m2 or len(i) != len(k):
            raise ValueError(f'图元 {number} 材质或面数不同，无法按角点顺序比较 {m} / {m2}')
        if not np.array_equal(j, j2):
            raise ValueError(f'图元 {number} 角点的骨骼绑定变化')
        vertices[0] += n
        vertices[1] += n2
        corners += len(i)
        pairs = len(np.unique((i.astype(np.uint64) << 32) | k))
        splits += pairs - len(np.unique(i))
        joins += pairs - len(np.unique(k))
        for key, source, other in (('position', p, p2), ('normal', normal, normal2), ('uv', uv, uv2),
                                   ('weight', w, w2)):
            diff = source.astype(np.float64) - other
            amount = np.linalg.norm(diff, axis=1) if key == 'normal' else np.abs(diff)
            errors[key] = max(errors[key], float(amount.max(initial=0)))
    exceeded = [key for key in errors if errors[key] > LIMITS[key]]
    return dict(ok=not exceeded, vertices=vertices, splits=splits, joins=joins, corners=corners,
                errors=errors, exceeded=exceeded)
