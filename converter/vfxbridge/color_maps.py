"""Recover LECE material settings omitted or quantised by the native GLB reader."""
from __future__ import annotations

import math
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

from .common import PIPELINE, inside, run


def alpha_settings(mat, params):
    """The GLB reader reports both ForceAlpha and ForceAlphaTest as a 0.5 mask."""
    graph = mat.get('defaultgraph') or {}
    parents = {item.get('parent', '').replace(chr(92), '/').casefold() for item in mat.get('graphinstances', [])}
    prefix = 'metadata/effects/graphs/general/'
    blend = prefix+'forcealpha.fxgraph' in parents
    mask = (prefix+'forcealphatestwithshadow.fxgraph' in parents or
            graph.get('overriden_blend_mode') == 'AlphaTest')
    if blend and mask:
        raise ValueError('材质同时指定了连续透明和透明裁切')
    if blend:
        return dict(alphaMode='BLEND')
    if not mask:
        return {}
    threshold = graph.get('alpha_cutoff')
    value = params.get('AlphaCutoff', {}).get('value')
    for item in (threshold, value):
        if item is not None and (type(item) not in (float, int) or not 0 <= item <= 1):
            raise ValueError(f'无效的透明裁切阈值 {item!r}')
    if threshold is not None and value is not None and not math.isclose(threshold, value, abs_tol=1e-6):
        raise ValueError('材质中的透明裁切阈值不一致')
    if threshold is None:
        threshold = .5 if value is None else value
    return dict(alphaMode='MASK', alphaCutoff=threshold)


def _reproduces(image, dds, header, fmt, folder):
    """Prove the candidate reproduces both files including every mip level."""
    with TemporaryDirectory(prefix='swatch-', dir=folder) as tmp:
        base = Path(tmp)
        image.save(base/'test.png')
        run([PIPELINE, 'convert-dds', '--in', base/'test.png', '--out', base/'test.dds',
             '--format', fmt], base/'convert.log', timeout=30)
        return (base/'test.dds').read_bytes() == dds and (base/'test.dds.header').read_bytes() == header


def recover_bc1(root, source, png, cache, warnings):
    """Use a verified full-resolution RGBA swatch if present, never a low-resolution preview."""
    from PIL import Image

    # LECE v3 embeds an RGBA8 DDS starting at byte 28. At most 16 x 16
    # texels are stored. Larger textures must keep their real full-size pixels.
    if source.suffix.lower() != '.dds' or not 156 <= source.stat().st_size <= 332:
        return None
    companion = inside(root, source.with_suffix(source.suffix+'.header'))
    if not companion.is_file() or not 160 <= companion.stat().st_size <= 1520:
        return None
    dds = source.read_bytes()
    header = companion.read_bytes()
    if dds[:4] != b'DDS ' or dds[84:88] != b'DX10' or header[28:32] != b'DDS ':
        return None
    fmt = {71: 'bc1', 72: 'bc1-srgb'}.get(struct.unpack_from('<I', dds, 128)[0])
    version, w, h, _, _, preview_size, dds_size = struct.unpack_from('<7I', header)
    if (not fmt or version != 3 or not (1 <= w <= 16 and 1 <= h <= 16)
            or preview_size + 28 != len(header) or dds_size != len(dds) or 156 + 4*w*h > len(header)
            or struct.unpack_from('<II', dds, 12) != (h, w) or struct.unpack_from('<II', header, 40) != (h, w)
            or struct.unpack_from('<8I', header, 104) != (32, 65, 0, 32, 255, 65280, 16711680, 4278190080)):
        return None
    candidate = Image.frombytes('RGBA', (w, h), header[156:156+4*w*h])
    pair = dds, header
    if pair not in cache:
        try:
            cache[pair] = _reproduces(candidate, dds, header, fmt, png.parent)
        except (OSError, RuntimeError, subprocess.TimeoutExpired):
            cache[pair] = False
    if not cache[pair]:
        warnings.append(f'{source.name} 无法逐字节复现 BC1 与头文件，沿用压缩贴图颜色')
        return None
    candidate.save(png)
    return companion.relative_to(root).as_posix()
