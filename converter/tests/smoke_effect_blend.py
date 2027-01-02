"""Reopen and render source multiplicative and premultiplied blend equations.

Run from the repository root with --out pointing to a new directory.
The scene uses authored planes and colors, without game assets.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

BACKGROUND = (.4, .6, .8)
# name, mode, RGBA, emission, expected RGB, optional second layer, dynamic alpha
CASES = (
    ('multiply_zero', 'Multiplicitive', (.2,.4,.8,0.), (0.,0.,0.), (.4,.6,.8), None, False),
    ('multiply_quarter', 'MultiplicitiveBlend', (.2,.4,.8,.25), (0.,0.,0.), (.32,.51,.76), None, False),
    ('multiply_full', 'Multiplicative', (.2,.4,.8,1.), (0.,0.,0.), (.08,.24,.64), None, False),
    ('multiply_black', 'Multiplicitive', (0.,0.,0.,.25), (0.,0.,0.), (.3,.45,.6), None, False),
    ('multiply_emission', 'Multiplicitive', (.1,.2,.3,.6), (.05,.1,.2), (.196,.348,.56), None, False),
    ('multiply_hdr', 'Multiplicitive', (2.,.4,1.4,.5), (0.,0.,0.), (.6,.42,.96), None, False),
    ('multiply_stack', 'Multiplicitive', (.1,.3,.7,.25), (0.,0.,0.), (.2945,.396,.444), (.9,.6,.2,.5), False),
    ('multiply_time', 'Multiplicitive', (.2,.4,.8,1.), (0.,0.,0.), (.24,.42,.72), None, True),
    ('addablend_quarter', 'Addablend', (.1,.2,.3,.25), (0.,0.,0.), (.4,.65,.9), None, False),
    ('addablend_zero', 'Addablend', (.1,.2,.3,0.), (0.,0.,0.), (.5,.8,1.1), None, False),
    ('premultiplied_full', 'PremultipliedAlphaBlend', (.1,.2,.3,1.), (0.,0.,0.), (.1,.2,.3), None, False),
    ('alpha_unchanged', 'AlphaBlend', (.1,.2,.3,.25), (0.,0.,0.), (.325,.5,.675), None, False),
)


def enum_value(owner, name, desired):
    values={v.identifier for v in owner.bl_rna.properties[name].enum_items}
    if desired not in values:raise ValueError((name,desired,values))
    setattr(owner,name,desired)


def document(emission=(0.,0.,0.), dynamic=False, unlit=True):
    graph=dict(lighting_disabled=unlit,
        nodes=[dict(type='ConstantPixel3',index=0,parameters=[dict(value=emission)])],
        links=[dict(src=dict(type='InputVertexColor',stage='VertexInit',variable='output'),
                    dst=dict(type='AlbedoColor',stage='Texturing',variable='input')),
               dict(src=dict(type='ConstantPixel3',index=0,variable='output'),
                    dst=dict(type='EmissiveColor',stage='PreLighting',variable='input'))])
    if dynamic:
        graph['links'].append(dict(src=dict(type='Time',variable='output'),
                                   dst=dict(type='AlbedoColor',stage='Texturing',variable='input',swizzle='w')))
    return graph


def build(folder):
    import bpy
    from vfxbridge.effect_graph import UnsupportedGraph
    from vfxbridge.effect_shader import compile_material
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    try:scene.render.engine='CYCLES'
    except TypeError as exc:raise RuntimeError(str(exc)) from exc
    scene.render.fps=60
    scene.cycles.samples=4
    scene.cycles.use_denoising=False
    scene.cycles.transparent_max_bounces=16
    scene.render.resolution_x=800;scene.render.resolution_y=600
    scene.render.resolution_percentage=100
    camera=bpy.data.objects.new('Camera',bpy.data.cameras.new('Camera'))
    scene.collection.objects.link(camera);scene.camera=camera
    camera.location=(0.,0.,10.)
    enum_value(camera.data,'type','ORTHO');camera.data.ortho_scale=9.
    reports={}

    def plane(name, center, rgba, mode, emission=(0.,0.,0.), dynamic=False, size=1.6):
        bpy.ops.mesh.primitive_plane_add(size=size,location=center)
        obj=bpy.context.object;obj.name=name;obj.color=rgba
        material=bpy.data.materials.new(name)
        reports[name]=compile_material(material,dict(graphinstances=[dict(parent='g')]),
            {'g':document(emission,dynamic)},{},particle=True,mode=mode,fps=60)
        obj.data.materials.append(material)
        return material

    for i,(name,mode,rgba,emission,want,second,dynamic) in enumerate(CASES):
        x,y=(i%4-1.5)*2.,(1-i//4)*2.
        plane(name+' background',(x,y,0.),(*BACKGROUND,1.),'Opaque',size=1.8)
        material=plane(name,(x,y,.1),rgba,mode,emission,dynamic)
        if second:plane(name+' layer2',(x,y,.2),second,mode)
    previous=tuple(material.node_tree.nodes);groups=len(bpy.data.node_groups)
    for mode in ('Multiplicitive','Addablend','Subtractive'):
        try:
            compile_material(material,dict(graphinstances=[dict(parent='g')]),
                             {'g':document(unlit=False)},{},mode=mode)
        except UnsupportedGraph:pass
        else:raise AssertionError('Unimplemented lit/blend path compiled: '+mode)
        assert tuple(material.node_tree.nodes)==previous and len(bpy.data.node_groups)==groups
    scene.frame_set(30)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'blend-cases.blend'),compress=True)
    (folder/'cases.json').write_text(json.dumps(dict(materials=reports,unimplementedRejectedAtomically=True),indent=2),'utf-8')


def verify(folder):
    import bpy
    from bpy_extras.object_utils import world_to_camera_view
    scene=bpy.context.scene;scene.frame_set(30);bpy.context.view_layer.update()
    enum_value(scene.render.image_settings,'file_format','OPEN_EXR')
    enum_value(scene.render.image_settings,'color_depth','32')
    scene.render.filepath=str(folder/'blend-cases.exr')
    bpy.ops.render.render(write_still=True)
    image=bpy.data.images.load(scene.render.filepath,check_existing=False)
    width,height=image.size;pixels=list(image.pixels)
    rows=[]
    for name,mode,rgba,emission,want,second,dynamic in CASES:
        p=world_to_camera_view(scene,scene.camera,bpy.data.objects[name].location)
        x,y=round(p.x*width),round(p.y*height)
        actual=pixels[(y*width+x)*4:(y*width+x)*4+3]
        error=max(abs(a-b) for a,b in zip(actual,want))
        rows.append(dict(case=name,mode=mode,expected=want,actual=actual,maxError=error,ok=error<2e-4))
    enum_value(scene.render.image_settings,'file_format','PNG')
    enum_value(scene.render.image_settings,'color_depth','8')
    bpy.data.images['Render Result'].save_render(str(folder/'blend-cases.png'),scene=scene)
    result=dict(ok=all(r['ok'] for r in rows),reopened=True,blender=bpy.app.version_string,
                frame=30,cases=rows)
    (folder/'verification.json').write_text(json.dumps(result,indent=2),'utf-8')
    if not result['ok']:raise AssertionError(result)


def main():
    if '--' in sys.argv:
        operation,path=sys.argv[sys.argv.index('--')+1:]
        (build if operation=='--build' else verify)(Path(path))
        return
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args();folder=args.out.resolve();folder.mkdir(parents=True,exist_ok=False)
    from vfxbridge.common import blender
    script=Path(__file__).resolve()
    blender(script,['--build',folder],folder/'build.log')
    blender(script,['--verify',folder],folder/'reopen-render.log',folder/'blend-cases.blend')
    result=json.loads((folder/'verification.json').read_text('utf-8'))
    print(json.dumps(dict(ok=result['ok'],cases=len(result['cases']),maxError=max(r['maxError'] for r in result['cases']))))


if __name__=='__main__':main()
