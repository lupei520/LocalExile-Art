"""Read the actual B2P payload back through both toolchains."""
from pathlib import Path
import sys
import json
import uuid
import tempfile

from .bundles import validate_files, write_package
from .common import (BLENDER, B2P, B2P_ROOT, GALLERY, GALLERY_LOCAL, PIPELINE, SCRIPTS, SHAPER,
                     STATE, blender, digest, dump, encode, inside, load, run, workfile)


def texture(mat, root, folder=None):
    from PIL import Image
    import b2p_verify
    from .color_maps import alpha_settings
    from .flow import settings as uv_settings
    document = json.loads(b2p_verify._decode_text(mat))
    params = b2p_verify._param_map(document)
    alpha = alpha_settings(document, params)
    tex = params.get('Emissive_TEX') or params['AlbedoTransparency_TEX']
    strength = params.get('EmissiveFactor', {}).get('value', [1, 1, 1])
    with Image.open(inside(root, tex['path'])) as img:
        rgb = img.convert('RGB')
        if alpha or any(a != b for a, b in rgb.getextrema()):
            if folder is None:
                raise ValueError(f'回读纹理需要输出目录 {mat.name}')
            filename = 'readback/textures/'+digest(inside(root, tex['path']))+'.png'
            output = inside(folder, filename)
            output.parent.mkdir(parents=True, exist_ok=True)
            rgb.save(output)
            result = dict(image=filename, factor=strength, size=list(rgb.size),
                          ddsSha256=digest(inside(root, tex['path'])))
            uv=uv_settings(document)
            if uv:
                result['uvMotion']=uv
            if alpha:
                base = inside(root, params['AlbedoTransparency_TEX']['path'])
                alpha_file = 'readback/textures/'+digest(base)+'-alpha.png'
                with Image.open(base) as source:
                    source.convert('RGBA').getchannel('A').save(inside(folder, alpha_file))
                result.update(alpha, alphaImage=alpha_file, alphaDdsSha256=digest(base))
            return result
        values = [v/255 for v in rgb.getpixel((0, 0))]
        return [s * (v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4) for s, v in zip(strength, values)]


def audit(folder, reexport=None):
    sys.path[:0] = [str(B2P), str(SHAPER)]
    import b2p_verify as verify
    import fx_effect_spec
    import fx2gltf
    import numpy as np
    import rig_anim
    job = load(folder/'job.json')
    bundle = folder/'bundle'
    payload = bundle/'payload'
    doc = validate_files(bundle)
    layers = []
    duration = (job['frames'][1]-job['frames'][0]+1) / job['fps']
    if [a['name'] for a in doc['assets']] != [a['name'] for a in load(folder/'recipe.json')['assets']]:
        raise ValueError('同步图层清单不一致')
    for asset in doc['assets']:
        name = asset['name']
        if not name.isidentifier() or not name.isascii() or asset['kind'] != 'effect':
            raise ValueError('非特效层')
        work = inside(bundle/'work', name)
        ao = inside(payload, asset['metaBase']+'/'+name+'.ao')
        base = inside(payload, asset['artBase']+'/'+name)
        refs = {inside(payload, r) for r in fx_effect_spec.B.parse_ao(str(ao))['assets']}
        if refs != {base.with_suffix(s) for s in ('.sm', '.amd', '.ast')}:
            raise ValueError(f'{name} 的动画对象引用不完整')
        sm = fx2gltf.read_sm(base.with_suffix('.sm'))
        smd = inside(payload, sm['smd'])
        if smd != base.with_suffix('.smd'):
            raise ValueError('网格引用错误')
        if reexport:
            result = verify.verify_asset(payload, name=name, kind='effect', art_base=asset['artBase'],
                        meta_base=asset['metaBase'], native_exe=str(PIPELINE), work_dir=Path(reexport),
                        source_glb=work/(name+'.glb'), fps=job['fps'])
            if not result['ok']:
                raise ValueError(result['errors'])
        glb = (Path(reexport) if reexport else work)/(name+'.roundtrip.glb')
        inv = verify.glb_inventory(glb)
        anim, = inv['animations']
        bones, = inv['skins']
        if (anim['name'] != 'play' or abs(duration-anim['seconds']) > .0011 or
                not anim['channels'] or not inv['triangles']):
            raise ValueError(f'原生回读动作或时长不符 {name}: {anim}')
        pos, _ = rig_anim.read_mesh(smd)
        joints, weights = rig_anim.read_skin(smd)
        weights = np.asarray(weights).reshape(-1, 4)
        joints = np.asarray(joints).reshape(-1, 4)
        if (not len(pos) or not np.isfinite(pos).all() or len(pos) != len(weights) or
                (joints[weights > 0] >= bones).any() or not np.allclose(weights.sum(axis=1), 1., atol=.005)):
            raise ValueError(f'网格或骨骼权重异常 {name}')
        mats = {ref: texture(inside(payload, ref), payload, folder) for ref, _ in sm['materials']}
        labels = {m['name']:m['extras']['poe_material'] for m in verify.read_glb_json(glb)['materials']}
        if not mats or set(labels.values()) != mats.keys():
            raise ValueError(f'材质路径不一致 {name}')
        layers.append(dict(name=name, glb=(work/glb.name).relative_to(folder).as_posix(), bones=bones,
                           vertices=len(pos), triangles=inv['triangles'], materials=mats, names=labels))
    return layers


def package(folder, doc):
    write_package(folder/'bundle', folder/'native.zip', doc)


def build_root(uid):
    """Look up successful builds without redirecting new writes to the gallery."""
    target = inside(STATE / 'builds', uid)
    if GALLERY and not (target / 'current.json').exists():
        original = inside(GALLERY_LOCAL / 'bridge/builds', uid)
        if (original / 'current.json').is_file():
            return original
    return target


def current(uid):
    root = build_root(uid)
    return inside(root, load(inside(root, 'current.json'))['build'])


def check_motion(folder, count, cover):
    from PIL import Image, ImageChops, ImageStat
    last, changes = None, 0
    for i in range(count):
        with Image.open(folder/'frames'/('rt-%04d.png' % i)) as frame:
            if frame.size != (640, 360):
                raise ValueError('回读分辨率异常')
            thumb = frame.convert('RGB').resize((160, 90))
        if i == cover and max(ImageStat.Stat(thumb).stddev) < 1:
            raise ValueError('回读峰值帧为空')
        if last and ImageChops.difference(last, thumb).getbbox():
            changes += 1
        last = thumb
    if changes < max(2, count // 5):
        raise ValueError('回读动画变化过少')


def verify_work(work):
    folder = current(work['id'])
    info = load(folder/'ready.json')
    if info['id'] != work['id'] or digest(workfile(work)) != info['source']:
        raise ValueError('原作已更新，请重新构建')
    for name, sha in info['files'].items():
        if digest(inside(folder, name)) != sha:
            raise ValueError(f'产物已变化 {name}')
    with tempfile.TemporaryDirectory() as tmp:
        if audit(folder, tmp) != load(folder/'layers.json'):
            raise ValueError('重新回读的网格、动画或贴图与上次构建不一致')
    print(work['id'], '原生包复检通过', flush=True)


def build(work):
    uid = work['id']
    source = workfile(work)
    sha = digest(source)
    target = inside(STATE / 'builds', uid)
    folder = target/uuid.uuid4().hex[:12]
    folder.mkdir(parents=True)
    print(uid, folder, flush=True)
    job = dict(id=uid, coverFrame=work['coverFrame'], frames=work['frames'], fps=24, mod='localart')
    if work.get('nativeSurfaceBake'):
        job['surfaceBake'] = True
    dump(folder/'job.json', job)
    blender(SCRIPTS/'bake.py', [folder], folder/'bake.log', source)
    run([sys.executable, '-B', '-X', 'utf8', B2P/'b2p.py', 'build', '--file', folder/'recipe.json',
         '--out', folder/'bundle', '--blender', BLENDER, '--pipeline', PIPELINE, '--fail-fast'],
        folder/'b2p.log', cwd=B2P_ROOT, timeout=5400)
    if job.get('surfaceBake'):
        from .surface_native import preserve
        preserve(folder)
    layers = audit(folder)
    dump(folder/'layers.json', layers)
    print(uid, len(layers), '层校验通过，回读渲染中', flush=True)
    blender(SCRIPTS/'replay.py', [folder], folder/'replay.log')
    start, end = job['frames']
    count = end-start+1
    check_motion(folder, count, job['coverFrame']-start)
    encode(folder/'frames/rt-%04d.png', 0, count, job['fps'], folder/'native.webm', folder/'encode.log')
    doc = validate_files(folder/'bundle')
    package(folder, doc)
    if digest(source) != sha:
        raise ValueError('构建期间源文件已更新')
    files = {n:digest(folder/n) for n in ['native.webm','roundtrip.blend','native.zip','layers.json',
                                        'job.json','recipe.json','bundle/b2p-manifest.json']}
    files.update({p.relative_to(folder).as_posix(): digest(p) for p in (folder/'readback').rglob('*.png')})
    info = dict(id=uid, build=folder.name, source=sha, files=files, frames=count, fps=job['fps'],
                layers=len(layers), bones=sum(r['bones'] for r in layers), triangles=sum(r['triangles'] for r in layers),
                fileCount=doc['fileCount'], procedural=len(load(folder/'bake.json')['proceduralMaterials']))
    dump(folder/'ready.json', info)
    dump(target/'current.json', {'build':folder.name})
    print(uid, '完成', info['fileCount'], '个原生文件', flush=True)
