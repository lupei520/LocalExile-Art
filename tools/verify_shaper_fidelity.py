"""Reproducible local Shaper fidelity audit; never writes to the art library.

Run inventory, game, render, then report with --out the same local directory.
Native game imports are component evidence, not game screenshots or visual passes.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import html
import json
import re
import shutil
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from converter.vfxbridge.common import (BLENDER, SHAPER, STATE, blender, digest, dump, load,
                                       run, workfile, works)
from converter.vfxbridge.native import current

WORKER = Path('F:/local exile/Tools/ooz/ooz_worker.mjs')


def resources(out):
    """Complete only declared visual dependencies from authorized local files."""
    entries=load(out/'inventory.json')['works']
    stage=out/'resources';stage.mkdir(exist_ok=True)
    raw=out/'archive-files';raw.mkdir(exist_ok=True)
    roots=[SHAPER/'art2',SHAPER/'sirus-import-02']
    archive=Path('F:/local exile/Client/Content.ggpk')
    extractor=Path('F:/LocalExile-RE-Database/scripts/re/ggdump/bin/Debug/net10.0/GgDump.dll')
    from converter.vfxbridge.importer import _text
    pattern=re.compile(r'"([^"\r\n]+\.(?:ao|sm|smd|ast|amd|mat|pet|trl|fmt|fxgraph|dds))"',re.I)
    pending={Path(r['ao']).relative_to(Path(r['resourceRoot'])).as_posix().lower() for r in entries.values()}
    seen={};missing=set();roundno=0
    while pending:
        needed=[]
        for ref in sorted(pending):
            if ref in seen or ref in missing:continue
            path=stage/ref
            source=next((root/ref for root in roots if (root/ref).is_file()),None)
            if not path.is_file() and source:
                path.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,path)
            if path.is_file():
                seen[ref]=dict(sha256=digest(path),source=str(source) if source else 'Content.ggpk',bytes=path.stat().st_size)
            else:needed.append(ref)
        if needed:
            roundno+=1
            for start in range(0,len(needed),48):
                group=needed[start:start+48]
                run(['dotnet',extractor,archive,raw,*group],out/'resource-logs'/f'extract-{roundno}-{start}.log',timeout=600)
                for ref in group:
                    extracted=raw/ref.replace('/','_');path=stage/ref
                    if not extracted.is_file():missing.add(ref);continue
                    path.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(extracted,path)
                    seen[ref]=dict(sha256=digest(path),source='Content.ggpk',bytes=path.stat().st_size)
        pending=set()
        for ref,meta in list(seen.items()):
            if meta.get('scanned'):continue
            meta['scanned']=True
            if Path(ref).suffix in ('.ao','.sm','.mat','.pet','.trl','.fxgraph'):
                for item in pattern.findall(_text(stage/ref)):
                    item=item.replace(chr(92),'/').lower()
                    if item.startswith(('art/','metadata/')) and '..' not in Path(item).parts and item not in seen and item not in missing:
                        pending.add(item)
        print('resources',len(seen),'remaining',len(pending),'missing',len(missing),flush=True)
    # Compare archive AO bytes against the existing descriptor snapshot.
    aos=[Path(r['ao']).relative_to(Path(r['resourceRoot'])).as_posix().lower() for r in entries.values()]
    run(['dotnet',extractor,archive,raw,*aos],out/'resource-logs/archive-ao-check.log',timeout=600)
    same={ref:(raw/ref.replace('/','_')).is_file() and digest(raw/ref.replace('/','_'))==digest(stage/ref) for ref in aos}
    dump(out/'resources.json',dict(root=str(stage),archive=str(archive),files=seen,missing=sorted(missing),archiveDescriptorsMatch=same))
    if missing or not all(same.values()):
        raise ValueError('Resource closure incomplete or archive descriptors differ; see resources.json')
    for row in entries.values():
        relative=Path(row['ao']).relative_to(Path(row['resourceRoot']))
        row['ao']=str(stage/relative);row['resourceRoot']=str(stage)
    inv=load(out/'inventory.json');inv['works']=entries;dump(out/'inventory.json',inv)
    # Keep initial missing-resource attempts as evidence, then rebuild all actions.
    if (out/'game-imports.json').is_file():
        shutil.copyfile(out/'game-imports.json',out/'game-imports-incomplete-resources.json')
        dump(out/'game-imports.json',{})


def inventory(out):
    from converter.vfxbridge.importer import inputs
    from converter.vfxbridge.effect_animation import read
    entries = {}
    refs = load(STATE/'references/index.json')
    base = SHAPER/'art2'
    for uid, work in works().items():
        if work.get('candidate', {}).get('boss') != 'Shaper':
            continue
        source, build = workfile(work), current(uid)
        ready = load(build/'ready.json')
        ao = base/'metadata/effects/spells/monsters_effects/atlasofworldsbosses/theshaper'/work['candidate']['lookup']
        row = dict(work=work, source=str(source), sourceSha256=digest(source),
                   build=str(build), nativeSha256=digest(build/'native.zip'),
                   sourceMatchesBuild=digest(source) == ready['source'], ready=ready,
                   ao=str(ao), aoSha256=digest(ao), resourceRoot=str(base))
        _, _, native = inputs(ao, base)
        data = read(native[0]['ast'], WORKER)
        row['gameClips'] = [{k: c[k] for k in ('name', 'fps', 'frames', 'playback')} for c in data['clips']]
        row['defaultGameAction'] = native[0]['runtime']['defaultAnimation']
        row['astSha256'] = digest(native[0]['ast'])
        for path, ref in refs.get('items', {}).items():
            if uid in ref.get('works', []):
                row['legacyReference'] = dict(ref, file=str(STATE/'references'/ref['image']), ao=path)
        entries[uid] = row
    dump(out/'inventory.json', dict(created=datetime.now(timezone.utc).isoformat(),
         converter={p.name: digest(p) for p in (ROOT/'converter/vfxbridge').glob('*.py')},
         worker=dict(path=str(WORKER), sha256=digest(WORKER)), works=entries))
    print('inventoried', len(entries), 'works,', sum(len(r['gameClips']) for r in entries.values()), 'game actions', flush=True)


def game(out, jobs):
    entries = load(out/'inventory.json')['works']
    index_file = out/'game-imports.json'
    results = load(index_file) if index_file.is_file() else {}
    tasks = []
    for uid, row in entries.items():
        for clip in row['gameClips']:
            key = uid+'/'+clip['name']
            if results.get(key, {}).get('ok'):
                continue
            tasks.append((key, row, clip))
    def perform(key, row, clip):
        folder = out/'game'/key
        attempt = 1
        while folder.exists():
            attempt += 1
            folder = out/'game'/(key+'-'+str(attempt))
        log = out/'game-logs'/(key.replace('/', '-')+'-'+str(attempt)+'.log')
        command = [sys.executable, '-B', '-u', '-X', 'utf8', ROOT/'bridge.py', '--debug', 'import',
                   '--input', row['ao'], '--root', row['resourceRoot'], '--out', folder,
                   '--ooz', WORKER, '--particles', '--action', clip['name']]
        result = dict(folder=str(folder), log=str(log), action=clip, started=time.time())
        try:
            run(command, log, timeout=5400)
            doc = load(folder/'report.json')
            result.update(ok=doc['ok'], assets=[dict(name=a['name'], blend=str(folder/a['blend']),
                fps=a['fps'], scene=a['scene'], warnings=a.get('warnings', [])) for a in doc['assets']])
        except Exception as exc:
            result.update(ok=False, error=str(exc))
        result['elapsedSeconds'] = round(time.time()-result['started'], 2)
        return result
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futures = {pool.submit(perform, *task): task[0] for task in tasks}
        for future in as_completed(futures):
            key = futures[future]
            results[key] = future.result()
            dump(index_file, results)
            result = results[key]
            print('game', key, 'OK' if result['ok'] else 'FAILED',
                  result['elapsedSeconds'], result.get('error', '')[-200:], flush=True)
    print('game totals', len(results), 'successful', sum(r['ok'] for r in results.values()), flush=True)


def sample_frames(work):
    start, end = work['frames']
    starts = work.get('stageStarts', [start])
    mids = [round((a+b-1)/2) for a, b in zip(starts, starts[1:]+[end+1])]
    return sorted({start, end, work['coverFrame'], *mids, *[round(start+(end-start)*t) for t in (.2,.5,.8)]})


def render_job(job):
    import bpy
    from mathutils import Matrix
    bpy.ops.wm.open_mainfile(filepath=job['blend'], load_ui=False)
    scene = bpy.context.scene
    dest = Path(job['dest'])
    dest.mkdir(parents=True, exist_ok=False)
    source_sha = digest(Path(job['blend']))
    scene.render.resolution_x, scene.render.resolution_y = 640, 360
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.threads_mode = 'FIXED'
    scene.render.threads = 8
    if scene.render.engine == 'CYCLES':
        scene.cycles.samples = 16
        scene.cycles.use_denoising = True
        scene.cycles.transparent_max_bounces = 128
    else:
        scene.eevee.taa_render_samples = 16
    excluded = []
    if job['kind'] in ('original', 'readback'):
        for obj in scene.objects:
            if any('Preview ground' in c.name for c in obj.users_collection):
                obj.hide_render = True
                excluded.append(obj.name)
        if not scene.camera:
            raise ValueError('Source/readback camera missing')
        scene.camera.matrix_world = Matrix(job['camera']['matrix'])
        scene.camera.data.ortho_scale = job['camera']['scale']
        # Both authored and readback projects originally use this studio world.
        bg = next(n for n in scene.world.node_tree.nodes if n.type == 'BACKGROUND')
        bg.inputs[0].default_value = (.006,.010,.022,1.)
    if not scene.camera:
        raise ValueError('Native component has no review camera')
    errors = []
    for image in bpy.data.images:
        if image.type not in ('RENDER_RESULT','COMPOSITING','UV_TEST') and image.source == 'FILE':
            try:
                if not image.packed_file and not Path(bpy.path.abspath(image.filepath)).is_file():
                    errors.append(image.name+': file missing')
                elif image.size[0] == 0:
                    errors.append(image.name+': empty pixels')
            except Exception as exc:
                errors.append(image.name+': '+str(exc))
    first, last = scene.frame_start, scene.frame_end
    frames = job.get('frames')
    if frames is None:
        frames = sorted({first, last, round(first+(last-first)*.25),
                         round(first+(last-first)*.5), round(first+(last-first)*.75),
                         int(scene.get('poe_preview_frame', scene.frame_current))})
    rendered = []
    for frame in frames:
        scene.frame_set(frame)
        path = dest/('frame-%04d.png' % frame)
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        rendered.append(dict(frame=frame, file=path.name, sha256=digest(path)))
    dump(dest/'render.json', dict(ok=not errors, sourceSha256=source_sha,
        blender=bpy.app.version_string, kind=job['kind'], frameRange=[first,last],
        fps=scene.render.fps/scene.render.fps_base, frames=rendered,
        imageErrors=errors, excludedGround=excluded, engine=scene.render.engine,
        camera=dict(matrix=[list(r) for r in scene.camera.matrix_world],scale=scene.camera.data.ortho_scale),
        resolution=[640,360], sourceFileUnchanged=digest(Path(job['blend'])) == source_sha))


def renders(out, kinds):
    entries = load(out/'inventory.json')['works']
    tasks = []
    for uid, row in entries.items():
        camera = load(Path(row['build'])/'bake.json')['camera']
        for kind, source in [('original',row['source']), ('readback',str(Path(row['build'])/'roundtrip.blend'))]:
            if kind not in kinds:
                continue
            frames = sample_frames(row['work'])
            if kind == 'readback':
                frames = [f-row['work']['frames'][0] for f in frames]
            tasks.append(dict(key=uid+'/'+kind,kind=kind,blend=source,frames=frames,camera=camera,
                              dest=str(out/'renders'/uid/kind)))
    if 'game' in kinds:
        for key, row in load(out/'game-imports.json').items():
            if row['ok']:
                for asset in row['assets']:
                    tasks.append(dict(key=key,kind='game',blend=asset['blend'],
                                      dest=str(out/'renders'/key/'game')))
    index_file = out/'renders.json'
    results = load(index_file) if index_file.is_file() else {}
    for job in tasks:
        dest = Path(job['dest'])
        if (dest/'render.json').is_file():
            results[job['key']] = dict(folder=str(dest),**load(dest/'render.json'))
            dump(index_file,results)
            continue
        if dest.exists():
            job['dest'] = str(dest.parent/(dest.name+'-retry-'+str(int(time.time()))))
            dest = Path(job['dest'])
        jobfile = out/'render-jobs'/(job['key'].replace('/','-')+'.json')
        dump(jobfile,job)
        log = jobfile.with_suffix('.log')
        try:
            blender(Path(__file__).resolve(),['--render-job',jobfile],log)
            results[job['key']] = dict(folder=str(dest),**load(dest/'render.json'))
        except Exception as exc:
            results[job['key']] = dict(ok=False,error=str(exc),log=str(log))
        dump(index_file,results)
        print('render',job['key'],'OK' if results[job['key']]['ok'] else 'FAILED',flush=True)


def metrics(before, after):
    import numpy as np
    from PIL import Image
    a, b = [np.asarray(Image.open(p).convert('RGB'),dtype=np.float32)/255 for p in (before,after)]
    delta = a-b
    # The top-left patch is background in these fixed author cameras.
    background_a = np.median(a[:12,:12].reshape(-1,3),axis=0)
    background_b = np.median(b[:12,:12].reshape(-1,3),axis=0)
    ma = np.max(np.abs(a-background_a),axis=2) > .06
    mb = np.max(np.abs(b-background_b),axis=2) > .06
    union = ma|mb
    def centroid(mask):
        y,x = np.nonzero(mask)
        return [float(x.mean()),float(y.mean())] if len(x) else None
    def ssim_channel(x,y):
        # Pillow does not filter float images on all supported builds; NumPy
        # integral images supply the same local 7x7 statistics deterministically.
        def box(v):
            p=np.pad(v,((3,3),(3,3)),mode='reflect')
            p=np.pad(p,((1,0),(1,0))).cumsum(0).cumsum(1)
            return (p[7:,7:]-p[:-7,7:]-p[7:,:-7]+p[:-7,:-7])/49
        ux,uy=box(x),box(y)
        vx,vy=box(x*x)-ux*ux,box(y*y)-uy*uy
        cov=box(x*y)-ux*uy
        score=((2*ux*uy+.01**2)*(2*cov+.03**2))/((ux*ux+uy*uy+.01**2)*(vx+vy+.03**2))
        return float(score.mean()),float(score[union].mean()) if union.any() else None
    score,foreground=ssim_channel(a@np.array([.2126,.7152,.0722]),b@np.array([.2126,.7152,.0722]))
    return dict(mae=float(np.abs(delta).mean()), foregroundMae=float(np.abs(delta)[union].mean()) if union.any() else None,
        rmse=float(np.sqrt((delta*delta).mean())),ssim=score,foregroundSsim=foreground,
        foregroundIoU=float((ma&mb).sum()/union.sum()) if union.any() else None,
        foregroundPixels=[int(ma.sum()),int(mb.sum())],centroids=[centroid(ma),centroid(mb)],
        meanLuminance=[float((v@np.array([.2126,.7152,.0722])).mean()) for v in (a,b)],
        meaningful=bool(ma.sum()>100 and mb.sum()>100))


def report(out):
    from PIL import Image,ImageDraw,ImageFont
    entries=load(out/'inventory.json')['works']
    imports=load(out/'game-imports.json') if (out/'game-imports.json').is_file() else {}
    rendered=load(out/'renders.json')
    reviews=load(out/'reviews.json') if (out/'reviews.json').is_file() else {}
    fontpath=Path('C:/Windows/Fonts/msyh.ttc')
    font=ImageFont.truetype(str(fontpath),18) if fontpath.is_file() else ImageFont.load_default()
    small=ImageFont.truetype(str(fontpath),14) if fontpath.is_file() else font
    results={}
    articles=[]
    overall=[]
    for uid,row in entries.items():
        work=row['work']; frames=sample_frames(work); pairs=[]
        a=rendered.get(uid+'/original',{}); b=rendered.get(uid+'/readback',{})
        sheet=Image.new('RGB',(1280,50+len(frames)*390),(13,18,29));draw=ImageDraw.Draw(sheet)
        draw.text((14,10),uid+' '+work['titleZh']+'   AI 原作（左） / 原生包回读（右）',font=font,fill='white')
        for i,frame in enumerate(frames):
            af=Path(a.get('folder',''))/('frame-%04d.png'%frame)
            bf=Path(b.get('folder',''))/('frame-%04d.png'%(frame-work['frames'][0]))
            if not af.is_file() or not bf.is_file():
                continue
            values=metrics(af,bf);pairs.append(dict(authorFrame=frame,readbackFrame=frame-work['frames'][0],**values))
            for x,path in [(0,af),(640,bf)]:
                with Image.open(path) as pic:sheet.paste(pic.convert('RGB'),(x,50+i*390))
            draw.text((12,410+i*390),f'原作帧 {frame}  / 回读帧 {frame-work["frames"][0]}   前景 IoU {values["foregroundIoU"] or 0:.3f}   前景 SSIM {values["foregroundSsim"] or 0:.3f}',font=small,fill='white')
        sheets=out/'sheets';sheets.mkdir(exist_ok=True)
        sheet.save(sheets/(uid+'-roundtrip.jpg'),quality=88)
        cover=next((p for p in pairs if p['authorFrame']==work['coverFrame']),None)
        if cover:
            i=frames.index(work['coverFrame']);overall.append(sheet.crop((0,50+i*390,1280,410+i*390)))
        components=[]
        for key,g in imports.items():
            if not key.startswith(uid+'/'):continue
            r=rendered.get(key,{})
            components.append(dict(key=key,importOk=g['ok'],renderOk=r.get('ok',False),
                folder=g['folder'],error=g.get('error'),render=r,
                errors=[e for asset in g.get('assets',[]) for e in (asset['scene'].get('particleBake') or {}).get('errors',[])],
                graphErrors=[m.get('effectGraphError') for asset in g.get('assets',[]) for m in asset['scene']['materials'] if m.get('effectGraphError')]))
        valid=[p for p in pairs if p['meaningful']]
        result=dict(title=work['titleZh'],sourceMatchesBuild=row['sourceMatchesBuild'],
                    samples=pairs,nonblankSamples=len(valid),cover=cover,
                    gameComponents=components,review=reviews.get(uid,{}),
                    conversionStatus=reviews.get(uid,{}).get('conversionStatus','未审查'),
                    gameStatus=reviews.get(uid,{}).get('gameStatus','参考不完整，不能判定'),
                    conversionVisualPassed=reviews.get(uid,{}).get('conversionVisualPassed',False),
                    gameVisualPassed=False,gameClientVerified=False)
        for field in ('foregroundIoU','foregroundSsim','foregroundMae'):
            vals=[p[field] for p in valid if p[field] is not None]
            result['mean'+field[0].upper()+field[1:]]=sum(vals)/len(vals) if vals else None
        results[uid]=result
        e=html.escape
        comps=[]
        for c in components:
            shot='';r=c['render']
            if r.get('ok'):
                shots=[]
                for f in r['frames']:
                    rel=(Path(r['folder'])/f['file']).relative_to(out).as_posix()
                    shots.append(f'<figure><img loading="lazy" src="{e(rel)}"><figcaption>原生动作帧 {f["frame"]}</figcaption></figure>')
                shot='<div class="native-strip">'+''.join(shots)+'</div>'
            msgs=c['errors']+c['graphErrors']+([c['error']] if c['error'] else [])
            comps.append(f'<details open><summary>{e(c["key"])} · 导入 {c["importOk"]} · 渲染 {c["renderOk"]}</summary>{shot}<pre>{e(json.dumps(msgs,ensure_ascii=False,indent=2))}</pre></details>')
        review=result['review']
        articles.append(f'<article id="{uid}"><h2>{uid} · {e(work["titleZh"])} / {e(work["candidate"]["skillZh"])}</h2>'
            f'<p>{e(review.get("conversion","待逐帧审查"))}</p><p>{e(review.get("game","原生组件与完整技能的对应仍待确认"))}</p>'
            f'<p>非空对照 {len(valid)} 帧；前景 IoU 均值 {result["meanForegroundIoU"] or 0:.3f}；前景 SSIM 均值 {result["meanForegroundSsim"] or 0:.3f}。此数值只量化原作与回读的差异。</p>'
            f'<details><summary>原作 / 回读全部抽帧</summary><img class="sheet" loading="lazy" src="sheets/{uid}-roundtrip.jpg"></details>'
            +''.join(comps)+'</article>')
    if overall:
        grid=Image.new('RGB',(1280,len(overall)*400),(13,18,29));d=ImageDraw.Draw(grid)
        for i,(uid,pic) in enumerate(zip(entries,overall)):
            d.text((12,i*400+5),uid+' '+entries[uid]['work']['titleZh']+'   原作 / 回读（同机位、同时间）',font=font,fill='white');grid.paste(pic,(0,i*400+35))
        grid.save(out/'roundtrip-overview.jpg',quality=90)
    native_grid=Image.new('RGB',(1280,len(entries)*420),(13,18,29));ng=ImageDraw.Draw(native_grid)
    preferred={'ART-VFX-005':'beam_loopshoot','ART-VFX-006':'loop','ART-VFX-009':'loop','ART-VFX-010':'townportal'}
    for i,(uid,row) in enumerate(entries.items()):
        ng.text((12,i*420+5),uid+' '+row['work']['titleZh']+'  原作 / 原生组件（独立机位，不是实机截图）',font=font,fill='white')
        original=Path(rendered[uid+'/original']['folder'])/('frame-%04d.png'%row['work']['coverFrame'])
        with Image.open(original) as pic:native_grid.paste(pic.convert('RGB'),(0,i*420+35))
        candidates=[(k,v) for k,v in rendered.items() if k.startswith(uid+'/') and v.get('kind')=='game' and v.get('ok')]
        if candidates:
            key,chosen=next(((k,v) for k,v in candidates if k==uid+'/'+preferred.get(uid,row['defaultGameAction'])),candidates[0])
            frame=chosen['frames'][len(chosen['frames'])//2]
            with Image.open(Path(chosen['folder'])/frame['file']) as pic:native_grid.paste(pic.convert('RGB'),(640,i*420+35))
            ng.text((650,i*420+396),key.split('/')[-1]+' frame '+str(frame['frame'])+'（材质/粒子仍有缺口）',font=small,fill='white')
        else:
            ng.text((665,i*420+180),'原生粒子导入被阻断；详见逐项错误',font=font,fill='white')
    native_grid.save(out/'game-overview.jpg',quality=90)
    summary=dict(works=len(results),gameActions=len(imports),gameImportsPassed=sum(r['ok'] for r in imports.values()),
        renderJobs=len(rendered),renderJobsPassed=sum(r.get('ok',False) for r in rendered.values()),
        matchedFrames=sum(len(r['samples']) for r in results.values()),
        renderedImages=sum(len(r.get('frames',[])) for r in rendered.values()),
        nonblankMatchedFrames=sum(r['nonblankSamples'] for r in results.values()),
        conversionVisualPassed=sum(r['conversionVisualPassed'] for r in results.values()),
        gameVisualPassed=0,gameClientVerified=0)
    dump(out/'fidelity.json',dict(summary=summary,works=results,
        method=dict(resolution=[640,360],sourceOffset='readbackFrame = authorFrame - work.frames[0]',
            foregroundThreshold=.06,foregroundBackground='median RGB of each image top-left 12x12 patch',
            metrics='Display RGB; local 7x7 luminance SSIM, foreground union MAE, threshold-mask IoU. Empty frames excluded from means.',
            caveats=['Sampled images, not all animation frames; low-sample render variance remains.',
                     'Game components use their own review camera and source action timing; no cross-camera pixel similarity is reported.',
                     'Native importer is not an independent game renderer; unsupported shaders/particles prevent game fidelity certification.',
                     'Candidate resource paths do not establish complete skill assembly or behavior.'])))
    page='<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Shaper 逐项还原度核验</title><style>body{background:#0d121d;color:#e8edf8;font:16px/1.6 system-ui;max-width:1360px;margin:36px auto;padding:0 20px}article{border-top:1px solid #485269;margin-top:45px;padding-top:12px}a{color:#8ed1ff}img.sheet{width:100%}.native-strip{display:flex;overflow:auto;gap:8px}.native-strip figure{margin:8px 0;flex:0 0 480px}.native-strip img{width:100%}pre{white-space:pre-wrap;font-size:13px}summary{cursor:pointer;padding:10px;background:#182237}h1{font-size:30px}</style>'
    page+='<h1>Shaper · 8 件 AI 原创作品还原度核验</h1><p>两条检查分别记录：AI 原作 → 转换包回读；AI 作品 → 本地原生游戏组件。导入、文件校验通过不代表视觉还原通过。原生参考均为本机转换器渲染，并非游戏实机截图。</p>'
    page+='<p>原作与回读使用相同机位、同一动作时间、相同背景，移除原作检查地面；保留各工程的材质与合成差异。原生组件按自己的动作时钟和检查机位查看，未伪造像素相似度或完整技能布局。</p>'
    page+='<p><a href="fidelity.json">逐帧指标 JSON</a> · <a href="native-package-audit.json">原生包复检</a> · <a href="inventory.json">来源与校验值</a> · <a href="roundtrip-overview.jpg">8 件原作 / 回读总览</a> · <a href="game-overview.jpg">原作 / 原生组件总览</a></p><p>'+html.escape(json.dumps(summary,ensure_ascii=False))+'</p>'
    page+='<nav>'+' · '.join(f'<a href="#{uid}">{uid[-3:]} {html.escape(row["work"]["titleZh"])}</a>' for uid,row in entries.items())+'</nav>'+''.join(articles)
    table='<table><thead><tr><th>作品</th><th>转换视觉结论</th><th>原生游戏核验</th><th>前景 SSIM</th></tr></thead><tbody>'
    for uid,row in results.items():
        table+=f'<tr><td><a href="#{uid}">{uid} {html.escape(row["title"])}</a></td><td>{html.escape(row["conversionStatus"])}</td><td>{html.escape(row["gameStatus"])}</td><td>{row["meanForegroundSsim"]:.3f}</td></tr>'
    table+='</tbody></table><p>SSIM 只表示本轮抽帧的图像结构相似性，不等于游戏还原率；未设自动视觉通过线。</p>'
    page=page.replace('<nav>',table+'<nav>',1)
    page=page.replace('h1{font-size:30px}','h1{font-size:30px}table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:9px;border-bottom:1px solid #485269}')
    (out/'index.html').write_text(page,encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False),flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('phase',choices=['inventory','resources','game','render','report'])
    p.add_argument('--out',required=True,type=Path)
    p.add_argument('--jobs',type=int,choices=[1,2],default=2)
    p.add_argument('--kinds',nargs='+',choices=['original','readback','game'],default=['original','readback','game'])
    args=p.parse_args();out=args.out.resolve();out.mkdir(parents=True,exist_ok=True)
    if args.phase=='inventory':inventory(out)
    elif args.phase=='resources':resources(out)
    elif args.phase=='game':game(out,args.jobs)
    elif args.phase=='render':renders(out,args.kinds)
    else:report(out)


if __name__=='__main__':
    if '--render-job' in sys.argv:
        render_job(load(sys.argv[sys.argv.index('--render-job')+1]))
    else:
        main()
