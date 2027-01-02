"""Render Ambient graph side effects in linear RGB, then independently reopen.

Run: python -B -X utf8 converter/tests/smoke_effect_ambient.py --out .local/bridge-lab/sirus-30-ambient
The optional --source-job exercises current source dirt_dust with already converted textures.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

def ref(kind,index=0,**extra):return dict(type=kind,index=index,variable='output',**extra)
def link(source,target,variable='input',**extra):
    return dict(src=source,dst=dict(target,variable=variable,**extra))
def enum(owner,name,want):
    allowed=[item.identifier for item in owner.bl_rna.properties[name].enum_items]
    if want not in allowed:raise ValueError((name,want,allowed))
    setattr(owner,name,want)
def write(path,data):path.write_text(json.dumps(data,indent=2),encoding='utf-8')

def base_graph(color,unlit):
    return dict(lighting_disabled=unlit,nodes=[dict(type='ConstantPixel4',index=0,
        parameters=[dict(value=color)])],links=[link(ref('ConstantPixel4'),
        ref('AlbedoColor',stage='Texturing'),swizzle='xyzw')])
def ambient_graph(amount):
    return dict(nodes=[dict(type='AddAmbientLighting',index=0,custom_parameter='ambient',
        parameters=[dict(value=amount)])],links=[
        link(ref('InputAlbedoColor',stage='Lighting_Calc'),ref('AddAmbientLighting'),'in_albedo'),
        link(ref('AddAmbientLighting') | dict(variable='out_albedo'),ref('AlbedoColor',stage='Lighting_Calc'))])

def build(folder):
    import bpy
    from vfxbridge.effect_shader import compile_material
    from vfxbridge.effect_graph import UnsupportedGraph
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    try:scene.render.engine='CYCLES'
    except TypeError as exc:raise RuntimeError(str(exc)) from exc
    scene.cycles.samples=128;scene.cycles.use_denoising=False
    scene.cycles.max_bounces=0;scene.cycles.transparent_max_bounces=8
    scene.render.resolution_x=800;scene.render.resolution_y=600;scene.render.resolution_percentage=100
    world=bpy.data.worlds.new('Zero world');world.use_nodes=True
    background=next(node for node in world.node_tree.nodes if node.type=='BACKGROUND')
    background.inputs['Color'].default_value=(0.,0.,0.,1.);background.inputs['Strength'].default_value=0.
    scene.world=world
    camera=bpy.data.objects.new('Camera',bpy.data.cameras.new('Camera'));scene.collection.objects.link(camera)
    camera.location=(0.,0.,10.);enum(camera.data,'type','ORTHO');camera.data.ortho_scale=8.6;scene.camera=camera
    cases=[
        ('native_dot1','Opaque',False,1.,(.1,.1,.1,0.),'single',(.02,.04,.06)),
        ('lit_alpha','AlphaBlend',False,.5,(.1,.2,.3,0.),'single',(.01,.04,.09)),
        ('lit_additive','Additive',False,.5,(.1,.2,.3,0.),'single',(.01,.04,.09)),
        ('unlit_fullbright','Opaque',True,1.,(3.,3.,3.,0.),'single',(.2,.4,.6)),
        ('fanout','Opaque',False,1.,(.1,.2,.3,0.),'fanout',(.22,.48,.78)),
        ('instances','Opaque',False,1.,(.1,.1,.1,0.),'instances',(.07,.24,.51)),
        ('overwritten','Opaque',False,1.,(.1,.1,.1,0.),'overwrite',(.02,.04,.06)),
        ('unlit_alpha','AlphaBlend',True,.5,(3.,3.,3.,0.),'single',(.1,.2,.3)),
        ('lit_downscaled_alpha','DownScaledAlphaBlend',False,.5,(.1,.2,.3,0.),'single',(.01,.04,.09)),
        ('unlit_downscaled_alpha','DownScaledAlphaBlend',True,.5,(3.,3.,3.,0.),'single',(.1,.2,.3)),
    ]
    records=[]
    for i,(name,mode,unlit,alpha,amount,variant,want) in enumerate(cases):
        graphs={'base':base_graph((.2,.4,.6,alpha),unlit),'ambient':ambient_graph(amount)}
        instances=[dict(parent='base'),dict(parent='ambient')]
        if variant=='fanout':
            graphs['ambient']['links'].append(link(ref('AddAmbientLighting',swizzle='xyz') |
                dict(variable='out_albedo'),ref('EmissiveColor',stage='Lighting_Calc')))
        if variant=='instances':instances.append(dict(parent='ambient',custom_parameters=[
            dict(name='ambient',parameters=[dict(value=(.25,.5,.75,0.))])]))
        if variant=='overwrite':
            graphs['replace']=base_graph((.8,.7,.6,1.),False)
            graphs['replace']['links'][0]['dst']['stage']='Lighting_Calc'
            instances.append(dict(parent='replace'))
        material=bpy.data.materials.new(name)
        report=compile_material(material,dict(graphinstances=instances),graphs,{},mode=mode)
        if mode=='DownScaledAlphaBlend':
            assert report['blendPreview']['nativeDownscaledTarget'] is False
        assert len(report['diffuseContributions'])==(2 if variant=='instances' else 1)
        if variant=='overwrite':assert report['elidedWrites']==[]
        bpy.ops.mesh.primitive_plane_add(size=1.7,location=((i%4-1.5)*2.,(1-i//4)*2.,0.))
        obj=bpy.context.object;obj.name=name;obj.data.materials.append(material)
        records.append(dict(case=name,expected=want,material=report))
    source=[]
    source_job=json.loads((folder/'options.json').read_text())['sourceJob']
    if source_job:
        job_path=Path(source_job);job=json.loads(job_path.read_text(encoding='utf-8-sig'))
        asset=job['assets'][0];materials=asset['runtime']['particleData']['materials']
        key=next(key for key in materials if key.lower().endswith('/blocking_slams/dirt_dust.mat'))
        source_material=materials[key];root=Path(job['root'])
        def source_json(path):
            data=path.read_bytes()
            return json.loads(data.decode('utf-16') if data.startswith(b'\xff\xfe') else
                              data.decode('utf-16-le') if b'\0' in data[:200] else data.decode('utf-8-sig'))
        document=source_json(root/key.lower())
        assert document==source_material['document'],'Source material changed since converted textures were prepared'
        graphs={name:source_json(root/name.lower()) for name in source_material['graphs']}
        textures={name:job_path.parent/asset['name']/filename for name,filename in source_material['textures'].items()}
        assert all(path.is_file() for path in textures.values())
        for mode in ('AlphaBlendNoGI','Multiplicitive'):
            name='Source dirt_dust '+mode;material=bpy.data.materials.new(name);material.use_fake_user=True
            try:
                report=compile_material(material,document,graphs,textures,mode=mode,particle=True,terrain_plane=0.)
                assert len(report['diffuseContributions'])==1
                source.append(dict(material=name,status='compiled',report=report))
            except UnsupportedGraph as exc:
                assert 'AddAmbientLighting' not in str(exc),str(exc)
                source.append(dict(material=name,status='unsupported',error=str(exc)))
        assert source[0]['status']=='compiled',source
    assert not any(obj.type=='LIGHT' for obj in scene.objects)
    write(folder/'cases.json',dict(cases=records,sourceMaterials=source,noSceneLights=True))
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'ambient-cases.blend'),compress=True)

def verify(folder):
    import bpy
    from bpy_extras.object_utils import world_to_camera_view
    scene=bpy.context.scene;bpy.context.view_layer.update()
    saved=json.loads((folder/'cases.json').read_text());rows=[]
    enum(scene.render.image_settings,'file_format','OPEN_EXR');enum(scene.render.image_settings,'color_depth','32')
    scene.render.filepath=str(folder/'ambient-cases.exr');bpy.ops.render.render(write_still=True)
    image=bpy.data.images.load(scene.render.filepath,check_existing=False)
    width,height=image.size;pixels=list(image.pixels)
    for case in saved['cases']:
        obj=bpy.data.objects[case['case']];point=world_to_camera_view(scene,scene.camera,obj.location)
        cx,cy=round(point.x*width),round(point.y*height);radius=12
        rgb=[pixels[(y*width+x)*4:(y*width+x)*4+3] for y in range(cy-radius,cy+radius)
             for x in range(cx-radius,cx+radius)]
        actual=[sum(pixel[lane] for pixel in rgb)/len(rgb) for lane in range(3)]
        error=max(abs(a-b) for a,b in zip(actual,case['expected']))
        rows.append(dict(case=case['case'],expected=case['expected'],actual=actual,maxError=error,
                         regionPixels=len(rgb),ok=error<.004))
    for row in saved['sourceMaterials']:
        if row['status']=='compiled':
            material=bpy.data.materials[row['material']]
            report=json.loads(material['poe_effect_graph'])
            assert len(report['diffuseContributions'])==1
            row['reopened']=True
    assert all(image.packed_file for image in bpy.data.images if image.source=='FILE' and image.name!='ambient-cases.exr')
    enum(scene.render.image_settings,'file_format','PNG');enum(scene.render.image_settings,'color_depth','8')
    bpy.data.images['Render Result'].save_render(str(folder/'ambient-cases.png'),scene=scene)
    result=dict(ok=all(row['ok'] for row in rows),reopened=True,linearRgb=True,noSceneLights=True,
                blender=bpy.app.version_string,cases=rows,sourceMaterials=saved['sourceMaterials'])
    write(folder/'verification.json',result)
    if not result['ok']:raise AssertionError(result)

def main():
    if '--' in sys.argv:
        mode,folder=sys.argv[sys.argv.index('--')+1:];(build if mode=='--build' else verify)(Path(folder));return
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--source-job',type=Path);args=parser.parse_args()
    folder=args.out.resolve();folder.mkdir(parents=True,exist_ok=False)
    write(folder/'options.json',dict(sourceJob=str(args.source_job.resolve()) if args.source_job else None))
    from vfxbridge.common import blender
    script=Path(__file__).resolve();blender(script,['--build',folder],folder/'build.log')
    blender(script,['--verify',folder],folder/'reopen-render.log',folder/'ambient-cases.blend')
    print((folder/'verification.json').read_text())

if __name__=='__main__':main()
