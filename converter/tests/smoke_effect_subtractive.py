"""Reopen and render native unlit dst.rgb-src.rgb*src.a, retaining dst.a."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tests.smoke_effect_blend import document, enum_value

# Source RGBA, source emission, destination RGBA, optional second subtractor.
CASES = (
    ('zero',(.2,.4,.8,0.),(0.,0.,0.),(.4,.6,.8,1.),None),
    ('quarter',(.2,.4,.8,.25),(0.,0.,0.),(.4,.6,.8,1.),None),
    ('full',(.2,.4,.8,1.),(0.,0.,0.),(.4,.6,.8,1.),None),
    ('negative',(.8,1.2,2.,1.),(0.,0.,0.),(.4,.6,.8,1.),None),
    ('emission',(.1,.2,.3,.6),(.05,.1,.2),(.4,.6,.8,1.),None),
    ('hdr',(.4,2.,3.,.5),(0.,0.,0.),(4.,3.,2.,1.),None),
    ('stack',(.1,.3,.7,.25),(0.,0.,0.),(.4,.6,.8,1.),(.9,.6,.2,.5)),
    ('alpha_zero',(.1,.2,.4,1.),(0.,0.,0.),(.4,.6,.8,0.),None),
    ('alpha_quarter',(.1,.2,.4,1.),(0.,0.,0.),(.4,.6,.8,.25),None),
    ('alpha_half',(.1,.2,.4,1.),(0.,0.,0.),(.4,.6,.8,.5),None),
    ('negative_source',(-.2,.3,-.4,.5),(0.,0.,0.),(.4,.6,.8,1.),None),
    ('time',(.2,.4,.8,1.),(0.,0.,0.),(.4,.6,.8,.5),None),
)

def build(folder):
    import bpy
    from vfxbridge.effect_graph import UnsupportedGraph
    from vfxbridge.effect_shader import compile_material
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    try:scene.render.engine='CYCLES'
    except TypeError as exc:raise RuntimeError(str(exc)) from exc
    scene.render.fps=60;scene.render.film_transparent=True
    scene.cycles.samples=4;scene.cycles.use_denoising=False
    scene.cycles.transparent_max_bounces=16
    scene.render.resolution_x=800;scene.render.resolution_y=600;scene.render.resolution_percentage=100
    camera=bpy.data.objects.new('Camera',bpy.data.cameras.new('Camera'));scene.collection.objects.link(camera)
    camera.location=(0.,0.,10.);camera.data.type='ORTHO';camera.data.ortho_scale=9.;scene.camera=camera
    reports={};expected={}
    def plane(name,center,rgba,mode,emission=(0.,0.,0.),dynamic=False,size=1.6):
        bpy.ops.mesh.primitive_plane_add(size=size,location=center)
        obj=bpy.context.object;obj.name=name;obj.color=rgba
        material=bpy.data.materials.new(name)
        graph=document(emission,dynamic)
        if any(value<0 for value in rgba):
            # Object.display_color clamps negative values before the shader.
            # Supply the signed graph color directly to test signed radiance.
            graph['nodes'].append(dict(type='ConstantPixel4',index=0,parameters=[dict(value=rgba)]))
            graph['links'][0]['src']=dict(type='ConstantPixel4',index=0,variable='output')
        reports[name]=compile_material(material,dict(graphinstances=[dict(parent='g')]),
            {'g':graph},{},particle=True,mode=mode,fps=60)
        obj.data.materials.append(material)
        return material
    for i,(name,rgba,emission,dest,second) in enumerate(CASES):
        x,y=(i%4-1.5)*2.,(1-i//4)*2.
        plane(name+' destination',(x,y,0.),dest,'AlphaBlend',size=1.8)
        material=plane(name,(x,y,.1),rgba,'Subtractive',emission,name=='time')
        alpha=.5 if name=='time' else rgba[3]
        rgb=[dest[c]*dest[3]-(rgba[c]+emission[c])*alpha for c in range(3)]
        if second:
            plane(name+' layer2',(x,y,.2),second,'Subtractive')
            rgb=[rgb[c]-second[c]*second[3] for c in range(3)]
        expected[name]=[*rgb,dest[3]]
    previous=tuple(material.node_tree.nodes);groups=len(bpy.data.node_groups)
    try:
        compile_material(material,dict(graphinstances=[dict(parent='g')]),
            {'g':document(unlit=False)},{},mode='Subtractive')
    except UnsupportedGraph as exc:
        assert 'Lit subtractive' in str(exc)
    else:raise AssertionError('Lit subtraction silently approximated')
    assert tuple(material.node_tree.nodes)==previous and len(bpy.data.node_groups)==groups
    scene.frame_set(30)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'subtractive.blend'),compress=True)
    (folder/'cases.json').write_text(json.dumps(dict(expected=expected,materials=reports,litRejectedAtomically=True),indent=2),'utf-8')

def verify(folder):
    import bpy
    from bpy_extras.object_utils import world_to_camera_view
    scene=bpy.context.scene;scene.frame_set(30);bpy.context.view_layer.update()
    enum_value(scene.render.image_settings,'file_format','OPEN_EXR')
    enum_value(scene.render.image_settings,'color_depth','32')
    scene.render.filepath=str(folder/'subtractive.exr');bpy.ops.render.render(write_still=True)
    image=bpy.data.images.load(scene.render.filepath,check_existing=False)
    width,height=image.size;pixels=list(image.pixels);rows=[]
    for name,want in json.loads((folder/'cases.json').read_text('utf-8'))['expected'].items():
        p=world_to_camera_view(scene,scene.camera,bpy.data.objects[name].location)
        x,y=round(p.x*width),round(p.y*height);actual=pixels[(y*width+x)*4:(y*width+x)*4+4]
        error=max(abs(a-b) for a,b in zip(actual,want))
        rows.append(dict(case=name,expected=want,actual=actual,maxError=error,ok=error<2e-4))
    enum_value(scene.render.image_settings,'file_format','PNG');enum_value(scene.render.image_settings,'color_depth','8')
    bpy.data.images['Render Result'].save_render(str(folder/'subtractive.png'),scene=scene)
    result=dict(ok=all(row['ok'] for row in rows),reopened=True,blender=bpy.app.version_string,cases=rows)
    (folder/'verification.json').write_text(json.dumps(result,indent=2),'utf-8')
    if not result['ok']:raise AssertionError(result)

def main():
    if '--' in sys.argv:
        operation,path=sys.argv[sys.argv.index('--')+1:]
        (build if operation=='--build' else verify)(Path(path));return
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out',type=Path,required=True)
    folder=parser.parse_args().out.resolve();folder.mkdir(parents=True,exist_ok=False)
    from vfxbridge.common import blender
    script=Path(__file__).resolve()
    blender(script,['--build',folder],folder/'build.log')
    blender(script,['--verify',folder],folder/'reopen-render.log',folder/'subtractive.blend')
    print((folder/'verification.json').read_text('utf-8'))

if __name__=='__main__':main()
