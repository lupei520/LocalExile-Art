"""Keep baked dark gradients out of lossy block compression in fresh builds."""
import json
import sys

from .bundles import validate_files
from .common import B2P, PIPELINE, digest, dump, inside, load, run


def preserve(folder):
    """Re-encode only declared surface maps, then repeat native verification."""
    from PIL import Image
    sys.path.insert(0, str(B2P))
    import b2p_verify as verify

    bundle = folder/'bundle'
    payload = bundle/'payload'
    document = validate_files(bundle)
    baked = load(folder/'bake.json')
    captures = baked.get('surfaceBakes', []) + baked.get('flowPaints', [])
    wanted = {row['material'].casefold(): row for row in captures}
    if not wanted:
        return
    if (folder/'ready.json').exists():
        raise ValueError('Surface precision must be applied before a build is published')
    failed = dict(document, ok=False, surfaceError='Surface precision verification incomplete')
    dump(bundle/'b2p-manifest.json', failed)
    touched, restored = set(), []
    for asset in document['assets']:
        work = bundle/'work'/asset['name']
        doc = verify.read_glb_json(work/(asset['name']+'.glb'))
        for source in doc.get('materials', []):
            key = source['name'].casefold()
            if key not in wanted:
                continue
            # The authored GLB has no native path. The native readback provides
            # that binding, joined using the unchanged material name.
            native = verify.read_glb_json(work/(asset['name']+'.roundtrip.glb'))
            matches = [m for m in native['materials'] if m['name'].casefold() == key]
            if len(matches) != 1:
                raise ValueError(f'Cannot match baked material {asset["name"]}/{key}')
            ref = matches[0]['extras']['poe_material']
            path = inside(payload, ref)
            material = json.loads(verify._decode_text(path))
            original = inside(folder, wanted[key]['file'])
            if wanted[key].get('uvVelocity'):
                from .flow import apply
                apply(material,wanted[key]['uvVelocity'])
            for channel in wanted[key].get('channels', ['Emissive_TEX']):
                params = [p['parameters'][0] for group in material['graphinstances']
                          for p in group.get('custom_parameters', []) if p['name'] == channel]
                if len(params) != 1 or params[0].get('srgb') is not True:
                    raise ValueError(f'Expected one sRGB map {ref}/{channel}')
                texture = params[0]['path']
                target = inside(payload, texture)
                run([PIPELINE, 'convert-dds', '--in', original, '--out', target, '--format', 'rgba8'],
                    work/(key+'-'+channel+'-precision.log'))
                with Image.open(original) as authored, Image.open(target) as decoded:
                    if authored.convert('RGBA').tobytes() != decoded.convert('RGBA').tobytes():
                        raise ValueError(f'RGBA8 surface pixels changed {texture}')
                params[0]['format'] = 'Uncompressed'
                entries = [entry for entry in material['textures'] if entry['filename'] == texture]
                if len(entries) != 1:
                    raise ValueError(f'Texture binding is not unique {ref}/{channel}')
                entries[0]['format'] = 'Uncompressed'
                restored.append(dict(asset=asset['name'], material=ref, channel=channel, texture=texture,
                                     sourceSha256=digest(original), ddsSha256=digest(target),
                                     headerSha256=digest(target.with_suffix('.dds.header'))))
            path.write_bytes(json.dumps(material, separators=(',', ':')).encode('utf-16-le'))
            touched.add(key)
    if touched != wanted.keys():
        raise ValueError(f'Surface maps absent from native payload: {wanted.keys()-touched}')
    for asset in document['assets']:
        name = asset['name']
        work = bundle/'work'/name
        result = verify.verify_asset(payload, name=name, kind='effect', art_base=asset['artBase'],
                    meta_base=asset['metaBase'], native_exe=str(PIPELINE), work_dir=work,
                    source_glb=work/(name+'.glb'), fps=asset['fps'])
        if not result['ok']:
            raise ValueError(f'Surface native verification failed {name}: {result["errors"]}')
        asset['verification'] = result
    files = [dict(path=p.relative_to(payload).as_posix(), bytes=p.stat().st_size, sha256=digest(p))
             for p in sorted(payload.rglob('*')) if p.is_file()]
    document.update(files=files, fileCount=len(files), totalBytes=sum(p['bytes'] for p in files),
                    surfacePrecision=restored)
    dump(bundle/'b2p-manifest.json', document)
    validate_files(bundle)
    print('Baked surface precision verified', len(restored), 'RGBA8 maps', flush=True)
