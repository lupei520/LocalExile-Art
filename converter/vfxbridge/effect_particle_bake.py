"""Bake source PETs to actual mesh instances and ordinary Blender animation."""
from __future__ import annotations

import json
import math
from pathlib import Path

from .effect_animation import pose
from .effect_blender import basis,native_vector,linear_keys
from .effect_graph import UnsupportedGraph
from .effect_shader import compile_material
from .effect_geometry import (bind_geometry_varyings,key_geometry_uniforms,
                              linear_geometry_clocks,release_deferred_geometry)
from .particle_runtime import sample,scalar,births


def frames(animation,clip,emitters,first,last,fps,*,loop_pose=False):
    pose_cache={}
    def pose_at(seconds):
        key=round(seconds,8)
        if key not in pose_cache:
            c=next(c for c in animation['clips'] if c['name']==clip)
            frame=seconds*c['fps']
            if loop_pose and c['frames']>0:frame%=c['frames']
            matrices,_=pose(animation,clip,frame)
            pose_cache[key]={b['name']:list(map(list,m)) for b,m in zip(animation['bones'],matrices)}
        return pose_cache[key]
    clocks=[births(e,last/fps) for e in emitters]
    return {f:[p for e,clock in zip(emitters,clocks)
               for p in sample(e,f/fps,pose_at,birth_clock=clock)] for f in range(first,last+1)}


def camera(scene,points):
    import bpy
    from mathutils import Vector
    points=[Vector(p) for p in points] or [Vector((-1,-1,-1)),Vector((1,1,1))]
    low=Vector(tuple(min(p[i] for p in points) for i in range(3)))
    high=Vector(tuple(max(p[i] for p in points) for i in range(3)))
    center=(low+high)*.5;span=max(max(high-low),1.)
    obj=bpy.data.objects.new('Effect review camera',bpy.data.cameras.new('Effect review camera'))
    scene.collection.objects.link(obj)
    obj.location=center+Vector((.25,-.8,1.35)).normalized()*span*2
    rotation=(center-obj.location).to_track_quat('-Z','Y')
    obj.rotation_euler=rotation.to_euler()
    obj.data.type='ORTHO';obj.data.ortho_scale=1.;obj.data.clip_end=span*15
    # Ortho scale is not necessarily the vertical frame size. Use the actual
    # camera frame so both landscape and portrait renders fit the same points.
    right=rotation.to_matrix().col[0];up=rotation.to_matrix().col[1]
    x=[(p-center).dot(right) for p in points];y=[(p-center).dot(up) for p in points]
    frame=obj.data.view_frame(scene=scene)
    width=max(p.x for p in frame)-min(p.x for p in frame)
    height=max(p.y for p in frame)-min(p.y for p in frame)
    obj.data.ortho_scale=max((max(x)-min(x))/width,(max(y)-min(y))/height,1.)*1.15
    obj.location+=right*((min(x)+max(x))*.5)+up*((min(y)+max(y))*.5)
    scene.camera=obj
    return obj


def bake(scene,payload,animation,folder,first,last,*,loop_pose=False,terrain_plane=None):
    import bpy
    from mathutils import Matrix,Vector
    collection=bpy.data.collections.new('Source PET runtime bake');scene.collection.children.link(collection)
    print(f'PET sampling {payload["clip"]}: frames {first}..{last}',flush=True)
    sampled=frames(animation,payload['clip'],payload['emitters'],first,last,scene.render.fps,loop_pose=loop_pose)
    all_particles={p['key']:p for values in sampled.values() for p in values}
    report=dict(objects=0,materials=0,meshPrototypes=0,errors=list(payload.get('errors',[])),counts={},
                clip=payload['clip'],frameRange=[first,last],
                limitations=['Offline particle random sequence, shape conventions and depth sorting are not client validated',
                              'Cylinder/Sphere radii inferred from attachment bones; movement-lock-only mode is not implemented',
                              'Rectangular PET atlas dimensions are preserved; UV origin, filtering, and client frame timing remain unvalidated',
                              'Mesh PET face/lock/flip/offset field scope is not client validated; bake currently uses anchor matrix, scale/stretch, and Z spin',
                              ('Runtime bake uses an explicit duration, looping source bone poses while infinite emitters keep a continuous birth clock'
                               if loop_pose else 'Runtime bake covers the selected source action interval; switching actions requires rebuilding it'),
                              'Infinite emitters start at the first frame; a seamless steady-state loop is not implemented'])
    made_camera=not scene.camera
    if terrain_plane is not None:
        report['terrainPlaneNativeHeight']=terrain_plane
        report['limitations'].append('Terrain-dependent particle materials use an explicitly configured flat plane; source heightmap is not imported')
    if made_camera:
        points=[native_vector(p['location']) for values in sampled.values() for p in values if p['scale']>0 and p['color'][3]>0]
        points.extend(tuple(o.matrix_world@Vector(v)) for o in scene.objects if o.type=='MESH' for v in o.bound_box)
        camera(scene,points)
    models={}
    for ref,path in payload['meshes'].items():
        before=set(bpy.data.objects);previous=set(bpy.data.materials)
        bpy.ops.import_scene.gltf(filepath=str(folder/path))
        added=set(bpy.data.objects)-before
        meshes=[o for o in added if o.type=='MESH']
        if len(meshes)!=1:raise ValueError('Particle model requires exactly one mesh: '+ref)
        mesh=meshes[0].data.copy();mesh.transform(meshes[0].matrix_world);mesh.materials.clear()
        models[ref]=mesh
        for obj in added:bpy.data.objects.remove(obj,do_unlink=True)
        for material in set(bpy.data.materials)-previous:
            if not material.users:bpy.data.materials.remove(material)
    report['meshPrototypes']=len(models)
    materials={};geometry={};objects={};failed=set();object_material_keys={}
    def discard_material(material):
        # This material was created by this bake. Follow only its referenced
        # groups/images, then delete datablocks that have no remaining owner.
        release_deferred_geometry(material)
        if material.users:return
        groups=[];images=set();seen=set()
        def visit(tree):
            if tree is None or tree in seen:return
            seen.add(tree)
            for node in tree.nodes:
                if node.type=='TEX_IMAGE' and node.image is not None:images.add(node.image)
                if node.type=='GROUP' and node.node_tree is not None and node.node_tree not in seen:
                    groups.append(node.node_tree);visit(node.node_tree)
        visit(material.node_tree)
        bpy.data.materials.remove(material)
        for group in groups:
            if group.users==0:bpy.data.node_groups.remove(group)
        for image in images:
            if image.users==0:bpy.data.images.remove(image)
    def fail_material(mkey,error,staged=None):
        # Binding is a property of the complete material key. Never leave an
        # earlier object shading from an attribute that failed on a later mesh.
        report['errors'].append(dict(material=mkey[0],blend=mkey[1],error=str(error)))
        doomed=[key for key in objects if object_material_keys[key]==mkey]
        victims=[objects.pop(key) for key in doomed]
        for key in doomed:object_material_keys.pop(key,None)
        if staged is not None and staged not in victims:victims.append(staged)
        for obj in victims:
            action=obj.animation_data.action if obj.animation_data else None
            bpy.data.objects.remove(obj,do_unlink=True)
            if action is not None and action.users==0:bpy.data.actions.remove(action)
        for gkey in [key for key in geometry if key[0]==mkey]:
            mesh=geometry.pop(gkey)
            if mesh.users==0:bpy.data.meshes.remove(mesh)
        material=materials.pop(mkey,None)
        if material is not None:
            discard_material(material)
        failed.add(mkey)
    source_basis=basis()
    def visibility_key(obj,visible,frame):
        # World-space shader displacement can expand zero-scale dormant
        # geometry. Gate the particle's lifetime explicitly as well.
        obj.hide_render=not visible;obj.hide_viewport=not visible
        for path in ('hide_render','hide_viewport'):obj.keyframe_insert(path,frame=frame)
    for key,p in all_particles.items():
        emitter=p['emitter'];ref=emitter['material'];fields=emitter['fields']
        mode=(fields.get('blend_mode') or fields.get('blend_type') or ['AlphaBlend'])[0]
        mkey=ref,mode,p['atlas']
        if mkey in failed:continue
        if mkey not in materials:
            material=bpy.data.materials.new(Path(ref).stem+' PET');material.use_nodes=True
            payload_material=payload['materials'][ref]
            previous_images=set(bpy.data.images)
            try:
                compile_material(material,payload_material['document'],payload_material['graphs'],
                                 {k:str(folder/v) for k,v in payload_material['textures'].items()},
                                 fps=scene.render.fps,particle=True,mode=mode,atlas=p['atlas'],
                                 terrain_plane=terrain_plane,source_positions=True,defer_vertex_fade=True)
                materials[mkey]=material
            except UnsupportedGraph as exc:
                report['errors'].append(dict(material=ref,blend=mode,error=str(exc)))
                discard_material(material)
                for image in set(bpy.data.images)-previous_images:
                    if image.users==0:bpy.data.images.remove(image)
                failed.add(mkey);continue
        obj=None
        try:
            model=(fields.get('mesh_filename') or [''])[0]
            offset=tuple(float(v) for v in fields.get('particle_offset',['0','0']))
            gkey=mkey,model,p['flip'],offset
            if gkey not in geometry:
                if model:mesh=models[model].copy()
                else:
                    mesh=bpy.data.meshes.new('PET source sprite')
                    mesh.from_pydata([(x+offset[0],y+offset[1],0) for x,y in ((-.5,-.5),(.5,-.5),(.5,.5),(-.5,.5))],[],[(0,1,2,3)])
                    uv=mesh.uv_layers.new(name='UVMap')
                    x=(1.,0.) if p['flip'][0] else (0.,1.);y=(1.,0.) if p['flip'][1] else (0.,1.)
                    uv.data.foreach_set('uv',(x[0],y[0],x[1],y[0],x[1],y[1],x[0],y[1]))
                geometry[gkey]=mesh
                mesh.materials.clear();mesh.materials.append(materials[mkey])
                position=mesh.attributes.get('.poe_fx_bind_position') or mesh.attributes.new('.poe_fx_bind_position','FLOAT_VECTOR','POINT')
                position.data.foreach_set('vector',[x for v in mesh.vertices for x in native_vector(v.co)])
                from .effect_blender import mesh_bind_normals
                mesh_bind_normals(mesh)
                from .effect_varying import bake_material_varyings
                bake_material_varyings([mesh],materials[mkey])
            obj=bpy.data.objects.new(f'PET {Path(ref).stem} {key}',geometry[gkey]);collection.objects.link(obj)
            obj['poe_generated_effect']=True;obj['poe_source_pet']=emitter['event']['path'];obj['poe_source_model']=model
            if materials[mkey].get('poe_effect_graph'):
                flags=json.loads(materials[mkey]['poe_effect_graph'])['flags']
                if flags.get('lighting_disabled') and hasattr(obj,'visible_shadow'):obj.visible_shadow=False
            obj.rotation_mode='QUATERNION'
            bind_geometry_varyings([obj])
            objects[key]=obj;object_material_keys[key]=mkey
            obj.scale=(0,0,0);obj.keyframe_insert('scale',frame=first-1)
            visibility_key(obj,False,first-1)
        except UnsupportedGraph as exc:
            fail_material(mkey,exc,obj)
            continue
    previous=set()
    print(f'PET keying {len(objects)} objects',flush=True)
    bpy.context.view_layer.update()
    review_rotation=scene.camera.rotation_euler.to_quaternion()
    project=review_rotation.inverted()
    review_low=[math.inf]*3;review_high=[-math.inf]*3
    mesh_bounds={mesh:tuple(Vector(p) for p in mesh_obj.bound_box)
                 for mesh,mesh_obj in {o.data:o for o in objects.values()}.items()}
    for frame,particles in sampled.items():
        current={p['key']:p for p in particles if p['key'] in objects and p['scale']>0 and p['color'][3]>0}
        for key in previous-current.keys():
            obj=objects[key];obj.scale=(0,0,0);obj.keyframe_insert('scale',frame=frame)
            visibility_key(obj,False,frame)
        for key,p in current.items():
            if key not in objects:continue
            obj=objects[key]
            if key not in previous:
                obj.scale=(0,0,0);obj.keyframe_insert('scale',frame=frame-1)
                visibility_key(obj,False,frame-1)
                visibility_key(obj,True,frame)
            e=p['emitter'];fields=e['fields'];model=obj['poe_source_model']
            obj.location=native_vector(p['location'])
            obj.scale=(p['scale'],p['scale']*p['stretch'],p['scale']) if model else (p['scale'],p['scale']*p['stretch'],1.)
            angle=p['rotation'];face=(fields.get('face_type') or ['FaceCamera'])[0]
            if model:
                rotation=(source_basis@Matrix(p['matrix'])@source_basis).to_quaternion()
            elif face in ('FaceCamera','Camera'):
                rotation=scene.camera.rotation_euler.to_quaternion()
                if scalar(e,'rotation_locked') or fields.get('rotation_lock_type')==['Velocity']:
                    v=Vector(native_vector(p['velocity']))
                    right=scene.camera.matrix_world.to_3x3().col[0];up=scene.camera.matrix_world.to_3x3().col[1]
                    if v.length>1e-9:angle+=math.atan2(-v.dot(right),v.dot(up))
            elif face in ('XYLock','XZLock','YZLock','NoLock'):
                plane=Matrix.Identity(4)
                if face=='XZLock':plane=Matrix.Rotation(math.pi/2,4,'X')
                if face=='YZLock':plane=Matrix.Rotation(math.pi/2,4,'Y')
                rotation=(source_basis@Matrix(p['matrix'])@plane).to_quaternion()
            elif face in ('XLock','YLock','ZLock'):
                source_axis={'XLock':(1.,0.,0.),'YLock':(0.,1.,0.),'ZLock':(0.,0.,1.)}[face]
                up=Vector(native_vector(source_axis))
                toward=scene.camera.location-obj.location
                normal=(toward-up*toward.dot(up)).normalized()
                right=up.cross(normal).normalized()
                rotation=Matrix((right,up,normal)).transposed().to_quaternion()
            else:
                raise ValueError('Unsupported particle face type '+face)
            obj.rotation_quaternion=rotation@Matrix.Rotation(angle,4,'Z').to_quaternion()
            obj.color=p['color'];obj.pass_index=p['frame_index']
            for path in ('location','rotation_quaternion','scale','color','pass_index'):obj.keyframe_insert(path,frame=frame)
            try:key_geometry_uniforms(obj,color=p['color'],time=frame/scene.render.fps,frame=frame,start_time=0.)
            except UnsupportedGraph as exc:
                fail_material(object_material_keys[key],exc)
                continue
            if made_camera and p['color'][3]>.01:
                matrix=Matrix.LocRotScale(obj.location,obj.rotation_quaternion,obj.scale)
                for corner in mesh_bounds[obj.data]:
                    point=project@(matrix@corner)
                    for i in range(3):
                        review_low[i]=min(review_low[i],point[i]);review_high[i]=max(review_high[i],point[i])
        current={key:p for key,p in current.items() if key in objects}
        report['counts'][str(frame)]=len(current)
        previous=set(current)
    for obj in objects.values():
        linear_keys(obj)
        linear_geometry_clocks(obj)
    if made_camera:
        # Frame only geometry that survived material compilation. Distortion
        # passes that were explicitly omitted must not set the review bounds.
        points=([tuple(review_rotation@Vector((x,y,z)))
                 for x in (review_low[0],review_high[0]) for y in (review_low[1],review_high[1])
                 for z in (review_low[2],review_high[2])] if all(math.isfinite(v) for v in review_low+review_high) else [])
        source_meshes=[o for o in scene.objects if o.type=='MESH' and not o.get('poe_generated_effect') and not o.hide_render]
        print('PET fitting review camera',flush=True)
        clip=next(c for c in animation['clips'] if c['name']==payload['clip'])
        source_last=min(last,math.ceil(clip['frames']*scene.render.fps/clip['fps'])) if loop_pose else last
        for frame in range(first,source_last+1) if source_meshes else ():
            scene.frame_set(frame);bpy.context.view_layer.update()
            depsgraph=bpy.context.evaluated_depsgraph_get()
            for source in source_meshes:
                evaluated=source.evaluated_get(depsgraph)
                points.extend(tuple(evaluated.matrix_world@Vector(p)) for p in evaluated.bound_box)
        if points:
            previous=scene.camera
            scene.camera=camera(scene,points)
            bpy.data.objects.remove(previous,do_unlink=True)
            # FaceCamera particles need the final camera orientation.
            changed=abs(review_rotation.dot(scene.camera.rotation_euler.to_quaternion()))<1.-1e-7
            for frame,particles in sampled.items() if changed else ():
                scene.frame_set(frame)
                for p in particles:
                    obj=objects.get(p['key'])
                    face=(p['emitter']['fields'].get('face_type') or ['FaceCamera'])[0]
                    if obj is not None and not obj['poe_source_model'] and face in ('FaceCamera','Camera'):
                        angle=p['rotation']
                        if scalar(p['emitter'],'rotation_locked') or p['emitter']['fields'].get('rotation_lock_type')==['Velocity']:
                            v=Vector(native_vector(p['velocity']))
                            right=scene.camera.matrix_world.to_3x3().col[0];up=scene.camera.matrix_world.to_3x3().col[1]
                            if v.length>1e-9:angle+=math.atan2(-v.dot(right),v.dot(up))
                        obj.rotation_quaternion=scene.camera.rotation_euler.to_quaternion()@Matrix.Rotation(angle,4,'Z').to_quaternion()
                        obj.keyframe_insert('rotation_quaternion',frame=frame)
            for obj in objects.values():linear_keys(obj)
    # Camera refitting can add quaternion keys and linearize the actions again.
    # Apply discrete interpolation only after every animation edit is finished.
    for obj in objects.values():
        linear_geometry_clocks(obj)
        for layer in obj.animation_data.action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for fc in bag.fcurves:
                        if fc.data_path in ('pass_index','hide_render','hide_viewport'):
                            for key in fc.keyframe_points:key.interpolation='CONSTANT'
    report.update(objects=len(objects),materials=len(materials))
    scene['poe_particle_bake']=json.dumps(report,ensure_ascii=False)
    return report
