"""Exercise packed vertex textures, object isolation and failed replacement.

Run outside Blender; each phase runs in an independent background process.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def ref(kind,index=0,**kw):return dict(type=kind,index=index,variable='output',**kw)
def link(source,target,variable='input',**kw):return dict(src=source,dst=dict(type=target,index=0,variable=variable,**kw))
def graph(factor):
    return dict(lighting_disabled=True,nodes=[
        dict(type='SampleTextureLod',index=0,parameters=[dict(path='test/vertex.png',srgb=False)]),
        dict(type='ConstantVertex',index=0,parameters=[dict(value=0.)]),
        dict(type='ConstantVertex',index=1,parameters=[dict(value=factor)])],links=[
        link(ref('InputVertexUV',stage='LocalTransform'),'SampleTextureLod','uv'),
        link(ref('ConstantVertex'),'SampleTextureLod','lod'),
        link(ref('SampleTextureLod',swizzle='r'),'Multiply','a'),
        link(ref('InputVertexColor',stage='WorldTransform',swizzle='a'),'Multiply','b'),
        dict(src=ref('Multiply'),dst=dict(type='Multiply',index=1,variable='a')),
        dict(src=ref('ConstantVertex',1),dst=dict(type='Multiply',index=1,variable='b')),
        link(ref('Multiply',1),'Add','a'),link(ref('Time'),'Add','b'),
        link(ref('Add'),'OutputVertexFade','in_fade'),
        link(ref('FromVertexFade'),'AlbedoColor',stage='Texturing',swizzle='rgb')])


def build(folder):
    import bpy
    from vfxbridge.effect_blender import source_attributes,linear_keys
    from vfxbridge.effect_shader import compile_material
    from vfxbridge.effect_geometry import bind_geometry_varyings,key_geometry_uniforms,linear_geometry_clocks
    from vfxbridge.effect_graph import UnsupportedGraph
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene;scene.render.fps=60
    mesh=bpy.data.meshes.new('shared seam mesh')
    mesh.from_pydata([(-1,-1,0),(1,-1,0),(1,1,0),(-1,1,0)],[],[(0,1,2),(0,2,3)])
    uv=mesh.uv_layers.new(name='UVMap')
    uvs=[(.25,.25),(.75,.25),(.25,.75),(.75,.75),(.25,.25),(.75,.25)]
    uv.data.foreach_set('uv',[v for p in uvs for v in p])
    objects=[]
    for i in range(2):
        obj=bpy.data.objects.new('instance '+str(i),mesh);scene.collection.objects.link(obj)
        obj.location.x=(i-.5)*3.;objects.append(obj)
    source_attributes(objects)
    document=dict(graphinstances=[dict(parent='fade')]);textures={'test/vertex.png':str(folder/'vertex.png')}
    plans=[];materials=[]
    for i,factor in enumerate((1.,.5)):
        material=bpy.data.materials.new('dynamic '+str(i));mesh.materials.append(material)
        report=compile_material(material,document,{'fade':graph(factor)},textures,
                                particle=True,source_positions=True,defer_vertex_fade=True,mode='Opaque')
        assert 'geometryVertexFade' in report,report
        materials.append(material);plans.append(json.loads(material['poe_geometry_vertex_fade']))
    mesh.polygons[1].material_index=1
    bind_geometry_varyings(objects)
    assert len(objects[0].modifiers)==len(objects[1].modifiers)==2
    assert objects[0].data==objects[1].data
    assert {m.node_group for m in objects[0].modifiers}=={m.node_group for m in objects[1].modifiers}
    for frame in range(61):
        for i,obj in enumerate(objects):
            alpha=.2+.3*i+.1*frame/60
            obj.color=(1,1,1,alpha);obj.keyframe_insert('color',frame=frame)
            key_geometry_uniforms(obj,color=tuple(obj.color),time=frame/60,frame=frame)
    for obj in objects:linear_keys(obj);linear_geometry_clocks(obj)
    assert objects[0].animation_data.action!=objects[1].animation_data.action
    bind_geometry_varyings(objects)
    assert all(len(obj.modifiers)==2 for obj in objects)
    # The second invalid target must reject before changing the first target
    # or replacing its existing material; scratch images/groups must be freed.
    invalid=bpy.data.objects.new('invalid second target',mesh.copy());scene.collection.objects.link(invalid)
    invalid.data.uv_layers.remove(invalid.data.uv_layers['UVMap'])
    old_nodes=tuple(materials[0].node_tree.nodes);old_groups=set(bpy.data.node_groups);old_images=set(bpy.data.images)
    old_modifiers=tuple(objects[0].modifiers);old_metadata=objects[0].get('poe_geometry_vertex_fades')
    try:
        compile_material(materials[0],document,{'fade':graph(.75)},textures,particle=True,
                         source_positions=True,vertex_fade_meshes=[objects[0],invalid],mode='Opaque')
    except UnsupportedGraph as exc:
        assert 'UVMap' in str(exc),str(exc)
        rejection=str(exc)
    else:raise AssertionError('Invalid second object was accepted')
    assert tuple(materials[0].node_tree.nodes)==old_nodes
    assert set(bpy.data.node_groups)==old_groups
    assert set(bpy.data.images)==old_images
    assert tuple(objects[0].modifiers)==old_modifiers
    assert objects[0].get('poe_geometry_vertex_fades')==old_metadata
    bpy.data.objects.remove(invalid,do_unlink=True)
    # Reuse the actual assembly's shift and until clipping, including handles.
    copied=objects[0].copy();copied.name='shifted clipped instance';scene.collection.objects.link(copied)
    copied.animation_data.action=objects[0].animation_data.action.copy();copied.location.y=3
    for layer in copied.animation_data.action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for curve in bag.fcurves:
                    for key in curve.keyframe_points:
                        key.co.x+=60;key.handle_left.x+=60;key.handle_right.x+=60
                    for i in reversed(range(len(curve.keyframe_points))):
                        if curve.keyframe_points[i].co.x>100:curve.keyframe_points.remove(curve.keyframe_points[i],fast=True)
                    curve.update()
    texel_image=bpy.data.images.load(str(folder/'vertex.png'),check_existing=False)
    texel_image.colorspace_settings.name='Non-Color';texels=list(texel_image.pixels);bpy.data.images.remove(texel_image)
    report=dict(objects=[obj.name for obj in objects],copy=copied.name,plans=plans,uvs=uvs,texels=texels,
                rejectedSecondTarget=rejection,atomicReplacement=True,sharedMesh=True,multiMaterial=True)
    scene['geometry_smoke']=json.dumps(report)
    scene.frame_set(30)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'geometry.blend'),compress=True)
    (folder/'build.json').write_text(json.dumps(report,indent=2),'utf8')


def verify(folder):
    import bpy
    from vfxbridge.effect_vertex_plan import restore_geometry_vertex_fade
    scene=bpy.context.scene;record=json.loads(scene['geometry_smoke'])
    pixels=record['texels']
    rows=[]
    for frame in (0,15,30,60,90,105):
        scene.frame_set(frame);bpy.context.view_layer.update()
        for name in [*record['objects'],record['copy']]:
            shifted=name==record['copy'];source_frame=frame-60 if shifted else frame
            if source_frame<0:continue
            obj=bpy.data.objects[name];index=0 if shifted else record['objects'].index(name)
            # Color clamps beyond the remaining until keys; Time extrapolates.
            color_frame=min(source_frame,40 if shifted else 60)
            alpha=.2+.3*index+.1*color_frame/60
            evaluated=obj.evaluated_get(bpy.context.evaluated_depsgraph_get());mesh=evaluated.to_mesh()
            try:
                for i,payload in enumerate(record['plans']):
                    plan=restore_geometry_vertex_fade(payload);attribute=mesh.attributes[plan.attribute_name]
                    assert attribute.domain=='CORNER' and attribute.data_type=='FLOAT'
                    assert obj.data.attributes.get(plan.attribute_name) is None
                    factor=(1.,.5)[i];errors=[]
                    for uv,value in zip(record['uvs'],attribute.data):
                        x=round(uv[0]*2-.5);y=round(uv[1]*2-.5)
                        expected=pixels[(y*2+x)*4]*alpha*factor+source_frame/60
                        errors.append(abs(value.value-expected))
                    error=max(errors);assert error<3e-5,(frame,name,i,error,alpha)
                    rows.append(dict(frame=frame,object=name,plan=i,maxError=error))
            finally:evaluated.to_mesh_clear()
    packed=[]
    for group in bpy.data.node_groups:
        for node in group.nodes:
            if node.bl_idname=='GeometryNodeImageTexture':
                image=node.inputs['Image'].default_value
                assert image and image.packed_file;packed.append(image.name)
    assert packed
    # Sample the actual material after reload: the pixel must interpolate the
    # baked corner values, including the separate plan on the second triangle.
    scene.frame_set(30)
    try:scene.render.engine='CYCLES'
    except TypeError as exc:raise RuntimeError(str(exc)) from exc
    scene.cycles.samples=32;scene.cycles.use_denoising=False
    scene.render.resolution_x=840;scene.render.resolution_y=400;scene.render.resolution_percentage=100
    scene.world=bpy.data.worlds.new('black');scene.world.color=(0,0,0)
    camera=bpy.data.objects.new('camera',bpy.data.cameras.new('camera'));scene.collection.objects.link(camera)
    camera.location=(0,0,10);camera.data.type='ORTHO';camera.data.ortho_scale=8.4;scene.camera=camera
    scene.render.image_settings.file_format='OPEN_EXR';scene.render.image_settings.color_depth='32'
    scene.render.filepath=str(folder/'reopened.exr');bpy.ops.render.render(write_still=True)
    rendered=bpy.data.images.load(str(folder/'reopened.exr'),check_existing=False);rgba=list(rendered.pixels);w,h=rendered.size
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector
    render_rows=[]
    for index,name in enumerate(record['objects']):
        obj=bpy.data.objects[name]
        for face in obj.data.polygons:
            points=[obj.matrix_world@obj.data.vertices[v].co for v in face.vertices]
            center=sum(points,Vector())/3.;ndc=world_to_camera_view(scene,camera,center)
            px,py=int(ndc.x*w),int(ndc.y*h)
            x=((px+.5)/w-.5)*8.4;y=((py+.5)/h-.5)*8.4*h/w
            (x0,y0,_),(x1,y1,_),(x2,y2,_)=points
            denominator=(y1-y2)*(x0-x2)+(x2-x1)*(y0-y2)
            a=((y1-y2)*(x-x2)+(x2-x1)*(y-y2))/denominator
            b=((y2-y0)*(x-x2)+(x0-x2)*(y-y2))/denominator
            weights=(a,b,1-a-b);factor=(1.,.5)[face.material_index];alpha=.25+.3*index
            values=[]
            for corner in face.loop_indices:
                uv=record['uvs'][corner];tx=round(uv[0]*2-.5);ty=round(uv[1]*2-.5)
                values.append(pixels[(ty*2+tx)*4]*alpha*factor+.5)
            expected=sum(a*b for a,b in zip(weights,values))
            actual=rgba[(py*w+px)*4:(py*w+px)*4+3];error=max(abs(v-expected) for v in actual)
            assert error<2e-4,(name,face.index,expected,actual,error)
            render_rows.append(dict(object=name,face=face.index,pixel=[px,py],expected=expected,actual=actual,maxError=error))
    scene.render.image_settings.file_format='PNG';scene.render.image_settings.color_depth='8'
    bpy.data.images['Render Result'].save_render(str(folder/'reopened.png'),scene=scene)
    result=dict(passed=True,freshProcess=True,reopened=True,maximumError=max(r['maxError'] for r in rows),
                rows=rows,packedImages=sorted(set(packed)),atomicReplacement=record['atomicReplacement'],
                sharedMesh=True,multiMaterial=True,seamsPreserved=True,shiftAndUntil=True,
                externalTextureAbsent=not (folder/'vertex.png').exists(),renderRows=render_rows)
    (folder/'verification.json').write_text(json.dumps(result,indent=2),'utf8')


def main():
    if '--' in sys.argv:
        mode,folder=sys.argv[sys.argv.index('--')+1:]
        return (build if mode=='--build' else verify)(Path(folder))
    parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,required=True);args=parser.parse_args()
    folder=args.out.resolve();folder.mkdir(parents=True,exist_ok=False)
    from PIL import Image
    image=Image.new('RGBA',(2,2));image.putdata([(64,64,64,255),(128,128,128,255),(192,192,192,255),(255,255,255,255)])
    image.save(folder/'vertex.png')
    from vfxbridge.common import blender
    script=Path(__file__).resolve();blender(script,['--build',folder],folder/'build.log')
    (folder/'packed-source').mkdir();(folder/'vertex.png').rename(folder/'packed-source/vertex.png')
    blender(script,['--verify',folder],folder/'verify.log',folder/'geometry.blend')
    print((folder/'verification.json').read_text('utf8'))


if __name__=='__main__':main()
