"""Verify source vertex-fade interpolation after an independent Blender reopen."""
from __future__ import annotations
import argparse,json,subprocess,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def ref(kind,index=0,**kw):return dict(type=kind,index=index,variable='output',**kw)
def link(src,target,variable='input',**kw):return dict(src=src,dst=dict(type=target,index=0,variable=variable,**kw))
def graph(exponent):
    return dict(lighting_disabled=True,nodes=[dict(type='ConstantVertex',index=0,parameters=[dict(value=exponent)])],links=[
        link(ref('InputVertexPosition',stage='VertexInit',swizzle='y'),'Power','base'),
        link(ref('ConstantVertex'),'Power','exp'),link(ref('Power'),'OutputVertexFade','in_fade'),
        link(ref('FromVertexFade'),'AlbedoColor',stage='Texturing',swizzle='xyz')])
def enum(owner,name,value):
    if value not in {i.identifier for i in owner.bl_rna.properties[name].enum_items}:raise ValueError((name,value))
    setattr(owner,name,value)


def build(folder):
    import bpy
    from vfxbridge.effect_graph import UnsupportedGraph
    from vfxbridge.effect_shader import compile_material
    from vfxbridge.effect_varying import static_vertex_fade,bake_material_varyings,bake_vertex_fade
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    try:scene.render.engine='CYCLES'
    except TypeError as exc:raise RuntimeError(str(exc)) from exc
    scene.cycles.samples=1;scene.cycles.use_denoising=False
    scene.render.resolution_x=900;scene.render.resolution_y=300;scene.render.resolution_percentage=100
    scene.world=bpy.data.worlds.new('Black world');scene.world.use_nodes=True
    next(n for n in scene.world.node_tree.nodes if n.type=='BACKGROUND').inputs['Color'].default_value=(0,0,0,1)
    camera=bpy.data.objects.new('Verification camera',bpy.data.cameras.new('Verification camera'));scene.collection.objects.link(camera)
    camera.location=(0,0,10);camera.data.type='ORTHO';camera.data.ortho_scale=5.4;scene.camera=camera
    document={'graphinstances':[{'parent':'fade'}]};rows=[]
    def quad(mesh,x):
        offset=len(mesh[0]);mesh[0].extend([(x-.6,-.5,0),(x+.6,-.5,0),(x+.6,.5,0),(x-.6,.5,0)]);mesh[1].append(tuple(range(offset,offset+4)))
    vertices=[];faces=[]
    for x in (-1.5,0):quad((vertices,faces),x)
    mesh=bpy.data.meshes.new('Native shared multi-material mesh');mesh.from_pydata(vertices,[],faces)
    obj=bpy.data.objects.new('Native shared multi-material object',mesh);scene.collection.objects.link(obj)
    pos=mesh.attributes.new('.poe_fx_bind_position','FLOAT_VECTOR','POINT')
    pos.data.foreach_set('vector',[lane for index in range(2) for y in (.2,.2,.8,.8) for lane in (0,y,0)])
    for index,exponent in enumerate((2.,3.)):
        material=bpy.data.materials.new('Native exponent '+str(exponent));material.use_nodes=True
        compile_material(material,document,{'fade':graph(exponent)},{},source_positions=True,vertex_fade_meshes=[obj])
        mesh.materials.append(material);mesh.polygons[index].material_index=index
        plan=static_vertex_fade(document,{'fade':graph(exponent)})
        rows.append(dict(material=material.name,mesh=mesh.name,attribute=plan.attribute_name,x=(-1.5,0)[index],expected=(.2**exponent+.8**exponent)/2,vertexExpected=[.2**exponent,.2**exponent,.8**exponent,.8**exponent]*2))
    # PET has to compile before its geometry exists, then bake its bind data.
    petmat=bpy.data.materials.new('PET deferred exponent 4');petmat.use_nodes=True
    compile_material(petmat,document,{'fade':graph(4.)},{},particle=True,source_positions=True,defer_vertex_fade=True)
    pet=bpy.data.meshes.new('PET deferred geometry');v=[];f=[];quad((v,f),1.5);pet.from_pydata(v,[],f)
    pos=pet.attributes.new('.poe_fx_bind_position','FLOAT_VECTOR','POINT');pos.data.foreach_set('vector',[lane for y in (.2,.2,.8,.8) for lane in (0,y,0)])
    bake_material_varyings([pet],petmat);pet.materials.append(petmat)
    petobj=bpy.data.objects.new('PET deferred object',pet);scene.collection.objects.link(petobj)
    plan=static_vertex_fade(document,{'fade':graph(4.)})
    rows.append(dict(material=petmat.name,mesh=pet.name,attribute=plan.attribute_name,x=1.5,expected=(.2**4+.8**4)/2,vertexExpected=[.2**4,.2**4,.8**4,.8**4]))
    cases=[]
    def fails(name,callback,needle):
        try:callback()
        except UnsupportedGraph as exc:
            assert needle in str(exc),(name,str(exc));cases.append(dict(name=name,rejected=True,error=str(exc)))
        else:raise AssertionError(name+' did not reject')
    missing=bpy.data.materials.new('Missing binding must reject');missing.use_nodes=True
    fails('missing binding',lambda:compile_material(missing,document,{'fade':graph(2.)},{}),'requires meshes')
    dynamic=graph(2.);dynamic['links'][0]['src']=ref('CameraPos')
    fails('live scene input',lambda:compile_material(missing,document,{'fade':dynamic},{},vertex_fade_meshes=[obj]),'CameraPos')
    dead=dict(lighting_disabled=True,nodes=[dict(type='ConstantPixel',index=0,parameters=[dict(value=.2)])],links=[
        link(ref('UnknownFormula'),'OutputVertexFade','in_fade'),link(ref('ConstantPixel'),'AlbedoColor',stage='Texturing',swizzle='xyz')])
    compile_material(missing,document,{'fade':dead},{})
    assert 'poe_static_vertex_fade' not in missing
    cases.append(dict(name='unconsumed unknown fade',compiled=True))
    conflict=bpy.data.meshes.new('Conflicting user attribute');conflict.from_pydata([(0,0,0)],[],[])
    conflict.attributes.new('.poe_fx_bind_position','FLOAT_VECTOR','POINT');conflict.attributes.new(plan.attribute_name,'FLOAT','POINT')
    fails('attribute provenance conflict',lambda:bake_vertex_fade([conflict],plan),'conflicts')
    untouched=bpy.data.meshes.new('First target remains untouched');untouched.from_pydata([(0,0,0)],[],[])
    untouched.attributes.new('.poe_fx_bind_position','FLOAT_VECTOR','POINT')
    fails('second mesh conflict is atomic',lambda:bake_vertex_fade([untouched,conflict],plan),'conflicts')
    assert untouched.attributes.get(plan.attribute_name) is None and 'poe_static_vertex_fades' not in untouched
    report=dict(rows=rows,buildCases=cases)
    scene['poe_varying_smoke']=json.dumps(report)
    folder.mkdir(parents=True,exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'varying.blend'),compress=True)
    (folder/'build.json').write_text(json.dumps(report,indent=2),'utf-8')


def verify(folder):
    import bpy
    from mathutils import Vector
    from bpy_extras.object_utils import world_to_camera_view
    bpy.ops.wm.open_mainfile(filepath=str(folder/'varying.blend'),load_ui=False)
    scene=bpy.context.scene;report=json.loads(scene['poe_varying_smoke']);rows=[]
    enum(scene.render.image_settings,'file_format','OPEN_EXR');scene.render.filepath=str(folder/'reopened.exr')
    bpy.ops.render.render(write_still=True)
    image=bpy.data.images.load(str(folder/'reopened.exr'),check_existing=False);pixels=list(image.pixels);w,h=image.size
    for expected in report['rows']:
        mesh=bpy.data.meshes[expected['mesh']];attribute=mesh.attributes[expected['attribute']]
        assert attribute.domain=='POINT' and attribute.data_type=='FLOAT'
        errors=[abs(a.value-v) for a,v in zip(attribute.data,expected['vertexExpected'])]
        assert max(errors)<1e-7,errors
        camera=world_to_camera_view(scene,scene.camera,Vector((expected['x'],0,0)))
        x=int(camera.x*w);y=int(camera.y*h)
        # Pixel centers fall half a pixel above the geometric center. Account
        # for the known linear varying at the sampled pixel center.
        half_height=scene.camera.data.ortho_scale*h/w/2
        world_y=((y+.5)/h-.5)*half_height*2
        exponent=(2.,3.,4.)[len(rows)]
        pixel_expected=.2**exponent+(.8**exponent-.2**exponent)*(world_y+.5)
        actual=pixels[(y*w+x)*4:(y*w+x)*4+3]
        error=max(abs(v-pixel_expected) for v in actual)
        assert error<2e-5,(expected,actual,pixel_expected,error)
        rows.append(dict(material=expected['material'],attribute=attribute.name,pixel=[x,y],expected=pixel_expected,actual=actual,maximumError=error,maximumVertexError=max(errors)))
    enum(scene.render.image_settings,'file_format','PNG');scene.render.filepath=str(folder/'reopened.png');bpy.data.images['Render Result'].save_render(scene.render.filepath,scene=scene)
    result=dict(reopened=True,rows=rows,buildCases=report['buildCases'],maximumError=max(r['maximumError'] for r in rows),passed=True)
    (folder/'verification.json').write_text(json.dumps(result,indent=2),'utf-8');print(json.dumps(result))


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--out',required=True);parser.add_argument('--blender',default='F:/Blender/blender.exe');parser.add_argument('--stage',choices=('build','verify'))
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else None);folder=Path(args.out).resolve()
    if args.stage:return globals()[args.stage](folder)
    folder.mkdir(parents=True,exist_ok=False)
    for stage in ('build','verify'):
        command=[args.blender,'--background','--factory-startup','--python',str(Path(__file__).resolve()),'--','--out',str(folder),'--stage',stage]
        result=subprocess.run(command,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
        (folder/(stage+'.log')).write_text(result.stdout,'utf-8')
        if result.returncode or not (folder/('varying.blend' if stage=='build' else 'verification.json')).is_file():raise RuntimeError(result.stdout)
    print((folder/'verification.json').read_text('utf-8'))


if __name__=='__main__':main()
