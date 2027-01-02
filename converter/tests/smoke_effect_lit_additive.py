"""Reopen production lit additive materials and check bounded RGB preview behavior.

This compares the additive preview against an independently rendered opaque
Principled reference. Transparent-film alpha is measured, not certified exact.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import statistics
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.smoke_effect_blend import enum_value


# name, native alias, source alpha, source RGB, emission, destination RGBA, shadow
CASES = (
    ('zero', 'Additive', 0., (.23,.5,.7), (0.,0.,0.), (.4,.6,.8,1.), False),
    ('quarter', 'Additive', .25, (.23,.5,.7), (0.,0.,0.), (.4,.6,.8,1.), False),
    ('full', 'Additive', 1., (.23,.5,.7), (0.,0.,0.), (.4,.6,.8,1.), False),
    ('alias', 'AdditiveBlend', .25, (.23,.5,.7), (0.,0.,0.), (.4,.6,.8,1.), False),
    ('hdr', 'AdditiveBlend', .25, (2.,.8,.1), (.15,.03,.24), (2.,3.,4.,1.), False),
    ('emission_direct', 'Additive', .25, (.23,.5,.7), (.15,.03,.24), (.4,.6,.8,1.), False),
    ('shadowed', 'Additive', .25, (.23,.5,.7), (.15,.03,.24), (.4,.6,.8,1.), True),
    ('time', 'AdditiveBlend', None, (.23,.5,.7), (.15,.03,.24), (.4,.6,.8,1.), False),
    ('transparent_zero', 'Additive', .25, (.23,.5,.7), (.15,.03,.24), (.4,.6,.8,0.), False),
    ('transparent_quarter', 'AdditiveBlend', .25, (.23,.5,.7), (.15,.03,.24), (.4,.6,.8,.25), False),
)
SEEDS = (3, 19)
SAMPLES = 64
RADIUS = 8


def graph(rgb, alpha, emission=(0.,0.,0.), *, unlit=False, dynamic=False):
    result = dict(lighting_disabled=unlit, nodes=[
        dict(type='ConstantPixel4', index=0, parameters=[dict(value=(*rgb,alpha))]),
        dict(type='ConstantPixel3', index=0, parameters=[dict(value=emission)])], links=[
        dict(src=dict(type='ConstantPixel4', index=0, variable='output'),
             dst=dict(type='AlbedoColor', stage='PreLighting', variable='input')),
        dict(src=dict(type='ConstantPixel3', index=0, variable='output'),
             dst=dict(type='EmissiveColor', stage='PreLighting', variable='input'))])
    if dynamic:
        result['links'].append(dict(src=dict(type='Time', variable='output'),
            dst=dict(type='AlbedoColor', stage='PreLighting', variable='input', swizzle='w')))
    return result


def build(folder):
    import bpy
    from vfxbridge.effect_shader import compile_material
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    try: scene.render.engine = 'CYCLES'
    except TypeError as exc: raise RuntimeError(str(exc)) from exc
    scene.render.fps = 60
    scene.render.film_transparent = True
    scene.render.resolution_x = 640
    scene.render.resolution_y = 520
    scene.render.resolution_percentage = 100
    scene.cycles.samples = SAMPLES
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 1
    scene.cycles.diffuse_bounces = 0
    scene.cycles.glossy_bounces = 0
    scene.cycles.transmission_bounces = 0
    scene.cycles.transparent_max_bounces = 64
    scene.world = bpy.data.worlds.new('Black world')
    scene.world.use_nodes = True
    next(n for n in scene.world.node_tree.nodes if n.type == 'BACKGROUND').inputs['Color'].default_value = (0.,0.,0.,1.)
    camera = bpy.data.objects.new('Camera', bpy.data.cameras.new('Camera'))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.location = (0.,0.,20.)
    enum_value(camera.data, 'type', 'ORTHO')
    camera.data.ortho_scale = 14.
    sun = bpy.data.objects.new('Sun', bpy.data.lights.new('Sun', 'SUN'))
    scene.collection.objects.link(sun)
    sun.data.energy = 2.
    sun.data.angle = 0.
    sun.rotation_euler.x = math.pi / 6
    reports = {}

    def material(name, rgb, alpha, emission=(0.,0.,0.), mode='Opaque', unlit=False, dynamic=False):
        mat = bpy.data.materials.new(name)
        mat.use_fake_user = True
        reports[name] = compile_material(mat, dict(graphinstances=[dict(parent='g')]),
            {'g': graph(rgb,alpha,emission,unlit=unlit,dynamic=dynamic)}, {}, mode=mode, fps=60)
        if mode in ('Additive','AdditiveBlend') and not unlit:
            preview = reports[name]['blendPreview']
            assert preview['strictFramebufferAlpha'] is False and preview['clientBrdfMatched'] is False, preview
            assert any('Lit additive' in warning for warning in reports[name]['warnings']), reports[name]
        return mat

    def plane(name, position, size, mat):
        bpy.ops.mesh.primitive_plane_add(size=size, location=position)
        obj = bpy.context.object
        obj.name = name
        obj.data.materials.append(mat)
        return obj

    cases = []
    for index, (name,mode,alpha,rgb,emission,dest,shadow) in enumerate(CASES):
        x, y = (index % 4 - 1.5) * 3., (1 - index // 4) * 2.4 + .9
        plane(name+' destination', (x,y,0.), 1.8, material(name+' destination',dest[:3],dest[3],mode='AlphaBlend',unlit=True))
        materials = {role: material(name+' '+role,rgb,1. if role=='opaque' else (alpha or 0.),emission,
            mode='Opaque' if role=='opaque' else mode,dynamic=alpha is None and role=='additive').name
            for role in ('opaque','additive')}
        plane(name, (x,y,.1), 1.2, bpy.data.materials[materials['additive']])
        if shadow:
            plane(name+' occluder', (x,y-math.tan(math.pi/6),1.1), .7,
                  material(name+' black blocker',(0.,0.,0.),1.,unlit=True))
        cases.append(dict(name=name,mode=mode,alpha=alpha,emission=emission,backgroundAlpha=dest[3],
                          externallyShadowed=shadow,position=(x,y,.1),materials=materials))
    receivers = []
    for index, alpha in enumerate((.25,1.)):
        name = 'receiver-'+str(index)
        x, y = (index-.5)*5., -4.1
        plane(name, (x,y,0.), 2.2, material(name+' diffuse',(.6,.4,.2),1.))
        materials = {role: material(name+' '+role,(.23,.5,.7),1. if role=='opaque' else alpha,
            mode='Opaque' if role=='opaque' else ('Additive' if index==0 else 'AdditiveBlend')).name
            for role in ('opaque','additive')}
        plane(name+' overlay',(x,y-.6,1.),.65,bpy.data.materials[materials['additive']])
        receivers.append(dict(name=name,overlay=name+' overlay',alpha=alpha,
            position=(x,y-.6+math.tan(math.pi/6),0.),materials=materials))
    report = dict(cases=cases,shadowReceivers=receivers,materials=reports,directOnly=True,
                  strictFramebufferAlpha=False,clientBrdfMatched=False,visualAccepted=False)
    scene['lit_additive_smoke'] = json.dumps(report)
    scene.frame_set(15)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'lit-additive.blend'),compress=True)
    (folder/'cases.json').write_text(json.dumps(report,indent=2),'utf-8')


def verify(folder):
    import bpy
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector
    scene = bpy.context.scene
    report = json.loads(scene['lit_additive_smoke'])
    for case in report['cases'] + report['shadowReceivers']:
        stored = json.loads(bpy.data.materials[case['materials']['additive']]['poe_effect_graph'])
        assert stored['blendPreview']['strictFramebufferAlpha'] is False, stored
    enum_value(scene.render.image_settings,'file_format','OPEN_EXR')
    enum_value(scene.render.image_settings,'color_depth','32')

    def render(lighting, role, seed, frame=15):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        scene.cycles.seed = seed
        bpy.data.lights['Sun'].energy = 2. if lighting=='direct' else 0.
        for case in report['cases'] + report['shadowReceivers']:
            obj = bpy.data.objects[case.get('overlay',case['name'])]
            obj.hide_render = role=='baseline'
            if role!='baseline': obj.data.materials[0] = bpy.data.materials[case['materials'][role]]
        path = folder/f'{lighting}-{role}-{frame}-{seed}.exr'
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        image = bpy.data.images.load(str(path),check_existing=False)
        image.alpha_mode = 'CHANNEL_PACKED'
        width,height = image.size
        pixels = list(image.pixels)
        result = {}
        for case in report['cases'] + report['shadowReceivers']:
            point = world_to_camera_view(scene,scene.camera,Vector(case['position']))
            x,y = int(point.x*width),int(point.y*height)
            assert RADIUS <= x < width-RADIUS and RADIUS <= y < height-RADIUS, (case,point)
            result[case['name']] = [statistics.mean(pixels[(py*width+px)*4+c]
                for py in range(y-RADIUS,y+RADIUS) for px in range(x-RADIUS,x+RADIUS)) for c in range(4)]
        bpy.data.images.remove(image)
        return result

    measurements = {}
    for lighting in ('direct','emission'):
        measurements[lighting] = {role: [render(lighting,role,seed) for seed in (SEEDS if role=='additive' else SEEDS[:1])]
                                  for role in ('baseline','opaque','additive')}
    rows = []
    for lighting,data in measurements.items():
        for case in report['cases']:
            name = case['name']
            alpha = .25 if case['alpha'] is None else case['alpha']
            background,surface = data['baseline'][0][name],data['opaque'][0][name]
            actual = [statistics.mean(seed[name][c] for seed in data['additive']) for c in range(4)]
            expected = [background[c]+alpha*surface[c] for c in range(3)]
            errors = [abs(actual[c]-expected[c]) for c in range(3)]
            tolerance = .002 + .015*max(abs(v) for v in expected)
            alpha_error = abs(actual[3]-background[3])
            rows.append(dict(case=name,lighting=lighting,alpha=alpha,backgroundAlpha=case['backgroundAlpha'],
                baseline=background,opaque=surface,expectedRgb=expected,actual=actual,maximumRgbError=max(errors),
                rgbTolerance=tolerance,rgbPassed=max(errors)<=tolerance,filmAlphaError=alpha_error,
                finiteFilmAlpha=math.isfinite(actual[3]),
                opaqueBackgroundAlphaPassed=alpha_error<1e-6 if case['backgroundAlpha']==1. else None))
    shadows = []
    for receiver in report['shadowReceivers']:
        name = receiver['name']
        data = measurements['direct']
        base = data['baseline'][0][name]
        actual = [statistics.mean(seed[name][c] for seed in data['additive']) for c in range(4)]
        opaque = data['opaque'][0][name]
        error = max(abs(actual[c]-base[c]) for c in range(4))
        shadows.append(dict(case=name,alpha=receiver['alpha'],baseline=base,additive=actual,opaque=opaque,
            maximumTransmissionError=error,opaqueShadowContrast=max(abs(opaque[c]-base[c]) for c in range(3)),
            passed=error<.002 and max(abs(opaque[c]-base[c]) for c in range(3))>.02))
    dynamic = []
    for seed in SEEDS:
        actual = render('direct','additive',seed,60)['time']
        data = measurements['direct']
        expected = [data['baseline'][0]['time'][c]+data['opaque'][0]['time'][c] for c in range(3)]
        tolerance = .002 + .015*max(abs(v) for v in expected)
        error = max(abs(actual[c]-expected[c]) for c in range(3))
        dynamic.append(dict(frame=60,timeSeconds=1.,seed=seed,actual=actual,expectedRgb=expected,
                            maximumRgbError=error,rgbTolerance=tolerance,passed=error<=tolerance))
    enum_value(scene.render.image_settings,'file_format','PNG')
    bpy.data.images['Render Result'].save_render(str(folder/'lit-additive.png'),scene=scene)
    result = dict(passed=all(row['rgbPassed'] and row['finiteFilmAlpha'] and row['opaqueBackgroundAlphaPassed'] is not False for row in rows)
        and all(row['passed'] for row in shadows+dynamic),reopened=True,blender=bpy.app.version_string,
        sourceMaterialCases=len(report['cases']),shadowReceiverCases=len(shadows),lightingConditions=2,
        seeds=list(SEEDS),samplesPerPixel=SAMPLES,regionPixels=(2*RADIUS)**2,cases=rows,shadowReceivers=shadows,
        dynamicAlpha=dynamic,maximumRgbError=max(row['maximumRgbError'] for row in rows+dynamic),
        maximumTransparentFilmAlphaError=max(row['filmAlphaError'] for row in rows if row['backgroundAlpha']<1.),
        strictFramebufferAlpha=False,clientBrdfMatched=False,visualAccepted=False)
    (folder/'verification.json').write_text(json.dumps(result,indent=2),'utf-8')
    print(json.dumps({key:value for key,value in result.items() if key not in ('cases','shadowReceivers','dynamicAlpha')}))
    if not result['passed']: raise AssertionError('Lit additive smoke failed; see verification.json')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--blender',default='F:/Blender/blender.exe')
    parser.add_argument('--stage',choices=('build','verify'))
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else None)
    folder = args.out.resolve()
    if args.stage: return globals()[args.stage](folder)
    folder.mkdir(parents=True,exist_ok=False)
    for stage in ('build','verify'):
        command = [args.blender,'--background','--factory-startup','--disable-autoexec','--python-exit-code','1']
        if stage=='verify': command.append(str(folder/'lit-additive.blend'))
        command.extend(['--python',str(Path(__file__).resolve()),'--','--out',str(folder),'--stage',stage])
        process = subprocess.run(command,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
        (folder/(stage+'.log')).write_text(process.stdout,'utf-8')
        if process.returncode: raise RuntimeError(process.stdout[-2000:])
    result = json.loads((folder/'verification.json').read_text('utf-8'))
    print(json.dumps({key:value for key,value in result.items() if key not in ('cases','shadowReceivers','dynamicAlpha')}))


if __name__=='__main__': main()
