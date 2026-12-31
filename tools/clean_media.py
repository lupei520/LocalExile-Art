"""Prepare portable Blender 5.2 / EEVEE exports. Never modify the originals."""
import re
from struct import unpack_from, pack
from zlib import crc32


def clean_cover(data):
    # Keep image data and color information; discard text stamps and EXIF.
    if not data.startswith(bytes.fromhex('89504e470d0a1a0a')):
        raise ValueError('Expected PNG')
    out = bytearray(data[:8])
    pos = 8
    while pos < len(data):
        length, kind = unpack_from('>I4s', data, pos)
        end = pos + length + 12
        if end > len(data) or crc32(data[pos+4:end-4]) != unpack_from('>I', data, end-4)[0]:
            raise ValueError('Damaged PNG chunk')
        if kind in (b'IHDR', b'PLTE', b'IDAT', b'IEND', b'tRNS', b'cHRM', b'gAMA', b'iCCP', b'sRGB', b'pHYs'):
            out.extend(data[pos:end])
        pos = end
        if kind == b'IEND':
            return bytes(out)
    raise ValueError('Missing PNG end')


def clean_scene(data):
    """Clear saved Documents path in our generated scenes without changing block offsets.

    Keep all frame boundaries and rebuild the seekable Zstd index. Fail closed on
    unknown Blender layouts or other absolute paths instead of guessing.
    """
    import zstandard as zstd
    count, flags, magic = unpack_from('<IBI', data, len(data)-9)
    index = len(data) - 17 - count * 8
    if magic != 0x8F92EAB1 or flags or index <= 0 or data[index:index+4] != bytes.fromhex('5e2a4d18'):
        raise ValueError('Expected Blender seekable Zstandard export')
    sizes = []
    output = bytearray()
    pos = 0
    for i in range(count):
        size, raw_size = unpack_from('<II', data, index + 8 + 8*i)
        frame = data[pos:pos+size]
        pos += size
        raw = zstd.ZstdDecompressor().decompress(frame, max_output_size=raw_size)
        if len(raw) != raw_size or (not i and not raw.startswith(b'BLENDER17-01v0502')):
            raise ValueError('Unexpected file layout')
        normalized = raw.replace(bytes([92]), b'/')
        for match in re.finditer(b'(?i)[a-z]:/Users/[^/' + bytes(1) + b']+/Documents' + bytes(1), normalized):
            start, end = match.span()
            raw = raw[:start] + b'//' + bytes(end-start-2) + raw[end:]
            frame = zstd.ZstdCompressor(level=3).compress(raw)
        if re.search(b'(?i)[a-z]:/[a-z_0-9 .-]{3,}/', raw.replace(bytes([92]), b'/')):
            raise ValueError('Unexpected absolute path in scene')
        sizes.append(pack('<II', len(frame), raw_size))
        output.extend(frame)
    if pos != index:
        raise ValueError('Inconsistent frame lengths')
    return bytes(output) + data[index:index+8] + b''.join(sizes) + data[-9:]
