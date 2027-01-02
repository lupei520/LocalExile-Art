"""Render source Noise31 at supplied coordinates after a separate Blender reopen."""
from pathlib import Path
import argparse,json,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
CASES=[((0.,0.,0.),0.),((1.,0.,0.),.032819662142001604),
       ((-1.,2.,-3.),.6628036186689314),((.25,.5,.75),.571636883498678),
       ((-.25,1.5,-2.75),.5798569751433809)]

def enum(owner,name,value):
    assert value in {i.identifier for i in owner.bl_rna.properties[name].enum_items}
    setattr(owner,name,value)

def build(folder):
    import bpy
    from vfxbridge.effect_shader import compile_material
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    try:scene.render.engine='CYCLES'
    except TypeError as exc:raise RuntimeError(str(exc)) from exc
    scene.cycles.samples=1;scene.cycles.use_denoising=False
    scene.render.resolution_x=1000;scene.render.resolution_y=200
    scene.render.resolution_percentage=100
    camera=bpy.data.objects.new('Camera',bpy.data.cameras.new('Camera'))
    scene.collection.objects.link(camera);scene.camera=camera
    camera.location=(0,0,10);enum(camera.data,'type','ORTHO');camera.data.ortho_scale=10.
    graph=dict(lighting_disabled=True,nodes=[],links=[
        dict(src=dict(type='ModelOrigin'),dst=dict(type='Add3',variable='a')),
        dict(src=dict(type='ConstantPixel3'),dst=dict(type='Add3',variable='b')),
        dict(src=dict(type='Add3'),dst=dict(type='Noise31',variable='pos')),
        dict(src=dict(type='Noise31',variable='noise'),
             dst=dict(type='AlbedoColor',stage='Texturing',swizzle='xyz'))])
    reports=[]
    for i,(position,expected) in enumerate(CASES):
        bpy.ops.mesh.primitive_plane_add(size=1.6,location=((i-2)*2.,0.,0.))
        obj=bpy.context.object;obj.name='case'+str(i)
        material=bpy.data.materials.new('Noise31 '+str(position))
        # Object colors clamp negative components; use the native object origin
        # and a wired constant offset so negative coordinates reach the shader.
        offset=[position[0],position[1]-obj.location.x,position[2]]
        graph['nodes']=[dict(type='ConstantPixel3',parameters=[dict(value=offset)])]
        reports.append(compile_material(material,dict(graphinstances=[dict(parent='g')]),{'g':graph},{},mode='Opaque'))
        obj.data.materials.append(material)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'noise.blend'),compress=True)
    (folder/'graph.json').write_text(json.dumps(reports,indent=2),'utf-8')

def verify(folder):
    import bpy
    from bpy_extras.object_utils import world_to_camera_view
    scene=bpy.context.scene
    enum(scene.render.image_settings,'file_format','OPEN_EXR')
    enum(scene.render.image_settings,'color_depth','32')
    scene.render.filepath=str(folder/'noise.exr');bpy.ops.render.render(write_still=True)
    image=bpy.data.images.load(scene.render.filepath,check_existing=False)
    pixels=list(image.pixels);width,height=image.size;rows=[]
    for i,(position,expected) in enumerate(CASES):
        obj=bpy.data.objects['case'+str(i)]
        uv=world_to_camera_view(scene,scene.camera,obj.location)
        x,y=int(uv.x*width),int(uv.y*height)
        actual=pixels[(y*width+x)*4:(y*width+x)*4+3]
        error=max(abs(v-expected) for v in actual)
        rows.append(dict(position=position,expected=expected,actual=actual,maxError=error,ok=error<1e-3))
    enum(scene.render.image_settings,'file_format','PNG');enum(scene.render.image_settings,'color_depth','8')
    bpy.data.images['Render Result'].save_render(str(folder/'noise.png'),scene=scene)
    result=dict(ok=all(row['ok'] for row in rows),reopened=True,blender=bpy.app.version_string,cases=rows,
                tolerance=1e-3,precisionNote='Shader arithmetic uses 32-bit intermediates; Python oracle uses 64-bit float')
    (folder/'verification.json').write_text(json.dumps(result,indent=2),'utf-8')
    if not result['ok']:raise AssertionError(result)

if __name__=='__main__':
    if '--' in sys.argv:
        operation,path=sys.argv[sys.argv.index('--')+1:]
        (build if operation=='build' else verify)(Path(path))
    else:
        parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out',type=Path,required=True)
        folder=parser.parse_args().out.resolve();folder.mkdir(parents=True,exist_ok=False)
        from vfxbridge.common import blender
        script=Path(__file__).resolve()
        blender(script,['build',folder],folder/'build.log')
        blender(script,['verify',folder],folder/'reopen.log',folder/'noise.blend')
        print((folder/'verification.json').read_text('utf-8'))
