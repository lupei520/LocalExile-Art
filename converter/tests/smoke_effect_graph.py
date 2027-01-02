"""Render source If/RemapHue graphs after reopening a synthetic Blender file.

Run from the repository root:
    python -B -X utf8 converter/tests/smoke_effect_graph.py --out .local/shader-smoke
No game files, textures, lights, or external Python packages are required.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def ref(kind, index=0, **extra):
    return dict(type=kind, index=index, variable='output', **extra)


def wire(kind, target, variable='input', *, index=0, **source):
    return dict(src=ref(kind, index, **source), dst=ref(target) | dict(variable=variable))


def graph(kind):
    source=ref('InputVertexColor', stage='VertexInit', swizzle='xyz')
    if kind=='If':
        nodes=[dict(type='ConstantPixel', index=i, parameters=[dict(value=v)])
               for i,v in enumerate((.5,.17,.53,.91))]
        links=[wire('InputVertexColor','If','a',stage='VertexInit',swizzle='w')]
        links += [wire('ConstantPixel','If',name,index=i)
                  for i,name in enumerate(('b','lesser','equals','greater'))]
    elif kind=='RemapHueInput':
        nodes=[dict(type='ConstantPixel', index=0, parameters=[dict(value=.5)]),
               dict(type='MultiplyConst', index=0, parameters=[dict(value=120.)])]
        links=[dict(src=source, dst=ref(kind) | dict(variable='color_map')),
               wire('Time','MultiplyConst','a'),wire('MultiplyConst',kind,'hue'),
               wire('ConstantPixel',kind,'saturation'),wire('ConstantPixel',kind,'brightness')]
    else:
        hue=120. if kind=='RemapHue120' else 0.
        kind='RemapHue'
        nodes=[dict(type=kind,index=0,parameters=[dict(value=hue)])]
        links=[dict(src=source,dst=ref(kind) | dict(variable='color_map'))]
    links += [wire(kind,'Saturate3'),
              dict(src=ref('Saturate3'),dst=ref('AlbedoColor',stage='Texturing') | dict(swizzle='xyz'))]
    return dict(nodes=nodes,links=links,lighting_disabled=True)


def enum_value(owner, name, desired):
    values=[v.identifier for v in owner.bl_rna.properties[name].enum_items]
    if desired not in values:raise ValueError((name,desired,values))
    setattr(owner,name,desired)


def build(folder):
    import bpy
    from vfxbridge.effect_shader import compile_material
    from vfxbridge.effect_graph import UnsupportedGraph
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    scene.render.fps=60
    # RenderSettings.engine can omit registered engines from its RNA enum.
    try:scene.render.engine='CYCLES'
    except TypeError as exc:raise RuntimeError(str(exc)) from exc
    scene.cycles.samples=4
    scene.cycles.use_denoising=False
    scene.render.resolution_x=800;scene.render.resolution_y=600
    scene.render.resolution_percentage=100
    from vfxbridge.effect_particle_bake import camera as review_camera
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector
    fits=[]
    for resolution in ((1280,720),(720,1280)):
        scene.render.resolution_x,scene.render.resolution_y=resolution
        for size in ((2.,2.,100.),(100.,2.,2.)):
            points=[(x*size[0],y*size[1],z*size[2]) for x in (-1,1) for y in (-1,1) for z in (-1,1)]
            camera=review_camera(scene,points);bpy.context.view_layer.update()
            projected=[world_to_camera_view(scene,camera,Vector(p)) for p in points]
            fit=all(.01<=p.x<=.99 and .01<=p.y<=.99 and p.z>0 for p in projected)
            fits.append(dict(resolution=resolution,size=size,ok=fit))
            bpy.data.objects.remove(camera,do_unlink=True)
    assert all(row['ok'] for row in fits),fits
    scene.render.resolution_x=800;scene.render.resolution_y=600
    camera=bpy.data.objects.new('Camera',bpy.data.cameras.new('Camera'))
    scene.collection.objects.link(camera);scene.camera=camera
    camera.location=(0.,0.,10.)
    enum_value(camera.data,'type','ORTHO');camera.data.ortho_scale=8.5
    green=(0.,.9999991785765663,.00034906538913204166)
    cases=[('lesser','If',(1.,1.,1.,.2),(.17,)*3),
           ('equals','If',(1.,1.,1.,.5),(.53,)*3),
           ('greater','If',(1.,1.,1.,.8),(.91,)*3),
           ('neutral','RemapHue',(.2,.5,.8,1.),(.2,.5,.8)),
           ('hue120','RemapHue120',(1.,0.,0.,1.),green),
           ('hue_input_time','RemapHueInput',(1.,0.,0.,1.),green),
           ('overwritten','Overwritten',(1.,1.,1.,1.),(.2,.3,.4)),
           ('flat_terrain','Terrain',(1.,1.,1.,1.),(.25,1.,.5)),
           ('plane_contact','Contact',(1.,1.,1.,1.),(.15,.45,.6)),
           ('plane_discard','ContactDiscard',(1.,1.,1.,1.),(0.,0.,0.)),
           ('discard_after_color','ContactOverwrite',(1.,1.,1.,1.),(0.,0.,0.)),
           ('plane_coplanar','ContactCoplanar',(1.,1.,1.,1.),(0.,0.,0.))]
    expected={};reports={}
    for i,(name,kind,color,want) in enumerate(cases):
        bpy.ops.mesh.primitive_plane_add(size=1.6,location=((i%4-1.5)*2.,2.-(i//4)*2.,0.))
        obj=bpy.context.object;obj.name=name;obj.color=color
        material=bpy.data.materials.new(name)
        if kind.startswith('Contact'):
            position_z=-5. if kind=='Contact' else (2.5 if kind=='ContactCoplanar' else 5.)
            distance=0. if kind=='ContactCoplanar' else 1.
            doc=dict(lighting_disabled=True,nodes=[
                dict(type='ConstantPixel4',index=0,parameters=[dict(value=[.2,.6,.8,1.])]),
                dict(type='ConstantPixel3',index=0,parameters=[dict(value=[0.,0.,position_z])]),
                dict(type='ConstantPixel3',index=1,parameters=[dict(value=[0.,0.,-1.])]),
                dict(type='MaskedContactFade',index=0,parameters=[{},{},dict(value=distance)])],links=[
                dict(src=ref('ConstantPixel4'),dst=ref('MaskedContactFade') | dict(variable='in_albedo')),
                dict(src=ref('ConstantPixel3'),dst=ref('MaskedContactFade') | dict(variable='world_pos')),
                dict(src=ref('ConstantPixel3',1),dst=ref('MaskedContactFade') | dict(variable='world_normal')),
                dict(src=ref('MaskedContactFade') | dict(variable='out_albedo'),
                     dst=ref('AlbedoColor',stage='PreLighting'))])
            if kind=='Contact':
                doc['links'][1]=dict(src=ref('InputWorldPos',stage='PreLighting'),
                                    dst=ref('MaskedContactFade') | dict(variable='world_pos'))
                doc['links'].append(dict(src=ref('ConstantPixel3',swizzle='z'),
                    dst=ref('VertexPosition',stage='WorldTransform') | dict(swizzle='z')))
            graphs={'g':doc};instances=[dict(parent='g')]
            if kind=='ContactOverwrite':
                graphs['replace']=dict(nodes=[dict(type='ConstantPixel4',index=0,
                    parameters=[dict(value=[1.,1.,1.,1.])])],links=[dict(src=ref('ConstantPixel4'),
                    dst=ref('AlbedoColor',stage='PreLighting') | dict(swizzle='xyzw'))])
                instances.append(dict(parent='replace'))
            reports[name]=compile_material(material,dict(graphinstances=instances),graphs,{},
                particle=True,mode='AlphaBlend' if kind=='Contact' else 'Opaque',terrain_plane=2.5)
            assert reports[name]['terrainPlaneNativeHeight']==2.5
        elif kind=='Terrain':
            doc=dict(lighting_disabled=True,nodes=[dict(type='MultiplyConst',index=0,
                parameters=[dict(value=.1)]),dict(type='MultiplyConst',index=1,parameters=[dict(value=.1)]),
                dict(type='ConstantPixel3',index=0,parameters=[dict(value=[0.,0.,-2.5])])],
                links=[dict(src=ref('InputUV',stage='PreLighting'),dst=ref('TerrainHeightMapSlopeFade') | dict(variable='planar_pos')),
                       dict(src=ref('TerrainHeightMapSlopeFade') | dict(variable='world_height'),
                            dst=ref('MultiplyConst') | dict(variable='a')),
                       dict(src=ref('MultiplyConst'),dst=ref('AlbedoColor',stage='PreLighting') | dict(swizzle='x')),
                       dict(src=ref('TerrainHeightMapSlopeFade') | dict(variable='fade'),
                            dst=ref('AlbedoColor',stage='PreLighting') | dict(swizzle='y')),
                       dict(src=ref('ConstantPixel3'),dst=ref('DepthDistance') | dict(variable='world_pos')),
                       dict(src=ref('DepthDistance') | dict(variable='distance'),dst=ref('MultiplyConst',1) | dict(variable='a')),
                       dict(src=ref('MultiplyConst',1),dst=ref('AlbedoColor',stage='PreLighting') | dict(swizzle='z'))])
            reports[name]=compile_material(material,dict(graphinstances=[dict(parent='g')]),{'g':doc},{},
                particle=True,mode='Opaque',terrain_plane=2.5)
            assert reports[name]['terrainPlaneNativeHeight']==2.5
            assert any('flat plane' in w for w in reports[name]['warnings'])
            previous=tuple(material.node_tree.nodes);groups=len(bpy.data.node_groups)
            try:
                compile_material(material,dict(graphinstances=[dict(parent='g')]),{'g':doc},{},mode='Opaque')
            except UnsupportedGraph as exc:
                if 'explicit terrain source' not in str(exc):raise
            else:raise AssertionError('Terrain node silently chose a default terrain')
            assert tuple(material.node_tree.nodes)==previous and len(bpy.data.node_groups)==groups
        elif kind=='Overwritten':
            unused=dict(nodes=[dict(type='SampleTexture',index=0,parameters=[{}])],links=[
                dict(src=ref('SampleTexture') | dict(variable='rgba'),
                     dst=ref('AlbedoColor',stage='Texturing_Init') | dict(swizzle='xyzw'))])
            replacement=dict(lighting_disabled=True,nodes=[dict(type='ConstantPixel4',index=0,
                parameters=[dict(value=[.2,.3,.4,1.])])],links=[dict(src=ref('ConstantPixel4'),
                dst=ref('AlbedoColor',stage='Texturing_Init') | dict(swizzle='xyzw'))])
            reports[name]=compile_material(material,dict(graphinstances=[dict(parent='unused'),
                dict(parent='replacement')]),{'unused':unused,'replacement':replacement},{},
                particle=True,mode='Opaque')
            assert len(reports[name]['elidedWrites'])==1
        else:
            doc=graph(kind)
            reports[name]=compile_material(material,dict(graphinstances=[dict(parent='g')]),
                                           {'g':doc},{},particle=True,mode='Opaque')
        obj.data.materials.append(material);expected[name]=want
    previous=tuple(material.node_tree.nodes);groups=len(bpy.data.node_groups)
    invalid=dict(nodes=[dict(type='SampleTexture',index=0,parameters=[{}])],links=[
        dict(src=ref('SampleTexture'),dst=ref('AlbedoColor',stage='Texturing'))])
    try:
        compile_material(material,dict(graphinstances=[dict(parent='g')]),{'g':invalid},{},mode='Opaque')
    except UnsupportedGraph as exc:
        if 'no path' not in str(exc):raise
    else:raise AssertionError('Unbound texture compiled to an invented sample')
    assert tuple(material.node_tree.nodes)==previous and len(bpy.data.node_groups)==groups
    scene.frame_set(60)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'shader-cases.blend'),compress=True)
    (folder/'cases.json').write_text(json.dumps(dict(expected=expected,materials=reports,
                                                    unboundTextureRejectedAtomically=True,cameraFits=fits),indent=2),'utf-8')


def verify(folder):
    import bpy
    from bpy_extras.object_utils import world_to_camera_view
    scene=bpy.context.scene;scene.frame_set(60);bpy.context.view_layer.update()
    expected=json.loads((folder/'cases.json').read_text('utf-8'))['expected']
    enum_value(scene.render.image_settings,'file_format','OPEN_EXR')
    enum_value(scene.render.image_settings,'color_depth','32')
    scene.render.filepath=str(folder/'shader-cases.exr')
    bpy.ops.render.render(write_still=True)
    image=bpy.data.images.load(scene.render.filepath,check_existing=False)
    width,height=image.size;pixels=list(image.pixels)
    rows=[]
    for name,want in expected.items():
        p=world_to_camera_view(scene,scene.camera,bpy.data.objects[name].location)
        x,y=round(p.x*width),round(p.y*height)
        actual=pixels[(y*width+x)*4:(y*width+x)*4+3]
        error=max(abs(a-b) for a,b in zip(actual,want))
        rows.append(dict(case=name,expected=want,actual=actual,maxError=error,ok=error<2e-4))
    enum_value(scene.render.image_settings,'file_format','PNG')
    enum_value(scene.render.image_settings,'color_depth','8')
    bpy.data.images['Render Result'].save_render(str(folder/'shader-cases.png'),scene=scene)
    result=dict(ok=all(r['ok'] for r in rows),blender=bpy.app.version_string,
                reopened=True,frame=scene.frame_current,cases=rows)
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
    blender(script,['--verify',folder],folder/'reopen-render.log',folder/'shader-cases.blend')
    print((folder/'verification.json').read_text('utf-8'))


if __name__=='__main__':main()
