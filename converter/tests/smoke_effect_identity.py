"""Render identity vertex writes on animated skin and shape keys after reopen."""
from pathlib import Path
import argparse
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

def graph(stage, changed=False):
    return dict(lighting_disabled=True,nodes=[
        dict(type='MultiplyConst',parameters=[dict(value=-.5)]),
        dict(type='ConstantVertex4',parameters=[dict(value=[0.,0.,0.,1.])])],links=[
        dict(src=dict(type='ConstantVertex4') if changed else
                 dict(type='InputVertexPosition',stage=stage),
             dst=dict(type='VertexPosition',stage=stage)),
        dict(src=dict(type='InputWorldPos',stage='PreLighting',swizzle='z'),
             dst=dict(type='MultiplyConst',variable='a')),
        dict(src=dict(type='MultiplyConst'),
             dst=dict(type='AlbedoColor',stage='PreLighting',swizzle='xyz'))])

def build(folder):
    import bpy
    from vfxbridge.effect_blender import source_attributes,linear_keys
    from vfxbridge.effect_graph import UnsupportedGraph
    from vfxbridge.effect_shader import compile_material
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    scene.render.engine='CYCLES';scene.cycles.samples=4;scene.cycles.use_denoising=False
    scene.render.resolution_x=400;scene.render.resolution_y=200;scene.render.resolution_percentage=100
    scene.frame_start=1;scene.frame_end=3
    camera=bpy.data.objects.new('Camera',bpy.data.cameras.new('Camera'))
    scene.collection.objects.link(camera);scene.camera=camera;camera.location=(0,0,10)
    camera.data.type='ORTHO';camera.data.ortho_scale=4.
    for name,x,stage in [('Skin',-1.,'VertexInit'),('Shape',1.,'LocalTransform')]:
        bpy.ops.mesh.primitive_plane_add(size=1.,location=(x,0,0));obj=bpy.context.object;obj.name=name
        source_attributes([obj])
        if name=='Skin':
            arm=bpy.data.armatures.new('Animated skin');rig=bpy.data.objects.new('Animated skin',arm)
            scene.collection.objects.link(rig);rig.location=obj.location
            bpy.context.view_layer.objects.active=rig;rig.select_set(True)
            bpy.ops.object.mode_set(mode='EDIT');bone=arm.edit_bones.new('Bone')
            bone.head=(0,0,0);bone.tail=(0,1,0);bpy.ops.object.mode_set(mode='OBJECT')
            group=obj.vertex_groups.new(name='Bone');group.add(list(range(4)),1.,'REPLACE')
            modifier=obj.modifiers.new('Skin','ARMATURE');modifier.object=rig
            for frame,z in [(1,.4),(3,.8)]:
                rig.pose.bones['Bone'].location.z=z
                rig.pose.bones['Bone'].keyframe_insert('location',frame=frame)
            linear_keys(rig)
        else:
            obj.shape_key_add(name='Basis');shape=obj.shape_key_add(name='Lift')
            for item in shape.data:item.co.z=.8
            for frame,v in [(1,.5),(3,1.)]:
                shape.value=v;shape.keyframe_insert('value',frame=frame)
            linear_keys(obj.data.shape_keys)
        material=bpy.data.materials.new(name+' identity')
        report=compile_material(material,dict(graphinstances=[dict(parent='g')]),{'g':graph(stage)},
                                {},source_positions=True,deformed_positions=True,mode='Opaque')
        obj.data.materials.append(material)
        assert report['stages'][0]['channels']==['vertex_position']
    rejected=False
    try:
        compile_material(bpy.data.materials.new('Changed position must still reject'),
                         dict(graphinstances=[dict(parent='g')]),{'g':graph('LocalTransform',True)},
                         {},source_positions=True,deformed_positions=True,mode='Opaque')
    except UnsupportedGraph as exc:
        assert 'through mesh modifiers or shape keys' in str(exc);rejected=True
    assert rejected
    scene['nonidentity_rejected']=rejected
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'identity.blend'),compress=True)

def verify(folder):
    import bpy
    scene=bpy.context.scene;rows=[]
    scene.render.image_settings.file_format='OPEN_EXR';scene.render.image_settings.color_depth='32'
    for frame,expected in [(1,.2),(2,.3),(3,.4)]:
        scene.frame_set(frame);bpy.context.view_layer.update()
        scene.render.filepath=str(folder/f'frame-{frame}.exr');bpy.ops.render.render(write_still=True)
        im=bpy.data.images.load(scene.render.filepath,check_existing=False);w,h=im.size;pixels=list(im.pixels)
        for name,u in [('Skin',.25),('Shape',.75)]:
            actual=pixels[((h//2)*w+round(w*u))*4:((h//2)*w+round(w*u))*4+4]
            z=[v.co.z for v in bpy.data.objects[name].evaluated_get(bpy.context.evaluated_depsgraph_get()).data.vertices]
            error=max(abs(v-expected) for v in actual[:3])
            rows.append(dict(frame=frame,object=name,expected=expected,actual=actual,maxError=error,
                             evaluatedVertexZ=z,ok=error<1e-4 and abs(actual[3]-1.)<1e-5
                             and max(abs(v-expected*2) for v in z)<1e-5))
    result=dict(reopened=True,nonidentityRejected=bool(scene['nonidentity_rejected']),cases=rows,
                ok=all(r['ok'] for r in rows))
    (folder/'verification.json').write_text(json.dumps(result,indent=2),'utf-8')
    assert result['ok'],result

if __name__=='__main__':
    if '--' in sys.argv:
        op,path=sys.argv[sys.argv.index('--')+1:];(build if op=='build' else verify)(Path(path))
    else:
        parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out',type=Path,required=True)
        folder=parser.parse_args().out.resolve();folder.mkdir(parents=True,exist_ok=False)
        from vfxbridge.common import blender
        script=Path(__file__).resolve();blender(script,['build',folder],folder/'build.log')
        blender(script,['verify',folder],folder/'reopen.log',folder/'identity.blend')
        print((folder/'verification.json').read_text('utf-8'))
