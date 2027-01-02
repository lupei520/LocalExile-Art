"""Check pre-displacement source coordinates in a shader after Blender reopen."""
from pathlib import Path
import sys,argparse,json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
def build(folder):
    import bpy
    from vfxbridge.effect_shader import compile_material
    from vfxbridge.effect_blender import source_attributes
    bpy.ops.wm.read_factory_settings(use_empty=True);s=bpy.context.scene
    try:s.render.engine='CYCLES'
    except TypeError as exc:raise RuntimeError(str(exc)) from exc
    s.cycles.samples=4;s.cycles.use_denoising=False
    s.render.resolution_x=400;s.render.resolution_y=200;s.render.resolution_percentage=100
    camera=bpy.data.objects.new('Camera',bpy.data.cameras.new('Camera'));s.collection.objects.link(camera)
    s.camera=camera;camera.location=(0,0,10)
    allowed={e.identifier for e in camera.data.bl_rna.properties['type'].enum_items};assert 'ORTHO' in allowed
    camera.data.type='ORTHO';camera.data.ortho_scale=4.
    graph=dict(lighting_disabled=True,nodes=[dict(type='ConstantPixel3',parameters=[dict(value=[0.,0.,-2.])]),
        dict(type='MultiplyConst',parameters=[dict(value=-.1)])],links=[
        dict(src=dict(type='InputVertexPosition',stage='WorldTransform',swizzle='xyz'),dst=dict(type='Add3',variable='a')),
        dict(src=dict(type='ConstantPixel3'),dst=dict(type='Add3',variable='b')),
        dict(src=dict(type='Add3'),dst=dict(type='VertexPosition',stage='WorldTransform',swizzle='xyz')),
        dict(src=dict(type='InputWorldPos',stage='PreLighting',swizzle='z'),dst=dict(type='MultiplyConst',variable='a')),
        dict(src=dict(type='MultiplyConst'),dst=dict(type='AlbedoColor',stage='PreLighting',swizzle='xyz'))])
    bpy.ops.mesh.primitive_plane_add(size=2);obj=bpy.context.object
    obj.name='Displaced source plane';source_attributes([obj])
    mat=bpy.data.materials.new('Source displacement and world varying')
    compile_material(mat,dict(graphinstances=[dict(parent='g')]),{'g':graph},{},
                     source_positions=True,deformed_positions=False,mode='Opaque')
    obj.data.materials.append(mat)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'vertex.blend'),compress=True)
def verify(folder):
    import bpy
    s=bpy.context.scene
    for name,value in [('file_format','OPEN_EXR'),('color_depth','32')]:
        assert value in {e.identifier for e in s.render.image_settings.bl_rna.properties[name].enum_items}
        setattr(s.render.image_settings,name,value)
    s.render.filepath=str(folder/'vertex.exr');bpy.ops.render.render(write_still=True)
    im=bpy.data.images.load(s.render.filepath,check_existing=False);w,h=im.size
    actual=list(im.pixels)[((h//2)*w+w//2)*4:((h//2)*w+w//2)*4+3]
    result=dict(reopened=True,expected=[.2,.2,.2],actual=actual,ok=max(abs(v-.2) for v in actual)<1e-4)
    (folder/'verification.json').write_text(json.dumps(result,indent=2),'utf-8')
    if not result['ok']:raise AssertionError(result)
if __name__=='__main__':
    if '--' in sys.argv:
        op,path=sys.argv[sys.argv.index('--')+1:];(build if op=='build' else verify)(Path(path))
    else:
        parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out',type=Path,required=True)
        folder=parser.parse_args().out.resolve();folder.mkdir(parents=True,exist_ok=False)
        from vfxbridge.common import blender
        script=Path(__file__).resolve();blender(script,['build',folder],folder/'build.log')
        blender(script,['verify',folder],folder/'reopen.log',folder/'vertex.blend')
        print((folder/'verification.json').read_text('utf-8'))
