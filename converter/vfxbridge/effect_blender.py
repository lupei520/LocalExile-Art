"""Blender-space adapters for the AssetPipeline's native coordinate conversion."""
from __future__ import annotations


def cycle_keys(owner):
    """Repeat a preview copy's keyframes while retaining source Actions."""
    action=owner.animation_data.action if owner.animation_data else None
    if action is None:return
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for fc in bag.fcurves:
                    allowed={i.identifier for i in fc.modifiers.bl_rna.functions['new'].parameters['type'].enum_items}
                    if 'CYCLES' not in allowed:raise ValueError('Cycles F-curve modifier unavailable')
                    fc.modifiers.new(type='CYCLES')


def native_vector(vector):
    return vector[1],vector[0],-vector[2]


def basis():
    from mathutils import Matrix
    return Matrix(((0,1,0,0),(1,0,0,0),(0,0,-1,0),(0,0,0,1)))


def mesh_bind_normals(mesh):
    """Retain raw native bind normals per corner without changing mesh normals."""
    values=[value for normal in mesh.corner_normals for value in native_vector(normal.vector)]
    name='.poe_fx_bind_normal'
    attribute=mesh.attributes.get(name)
    if attribute is None:
        attribute=mesh.attributes.new(name,'FLOAT_VECTOR','CORNER')
    elif attribute.data_type!='FLOAT_VECTOR' or attribute.domain!='CORNER':
        raise ValueError('Source bind-normal attribute requires FLOAT_VECTOR on CORNER domain')
    attribute.data.foreach_set('vector',values)
    return attribute


def source_attributes(objects,animation=None,clip=None):
    """Retain native bind positions/corner normals and stream 5 skin weights."""
    clipdata=next((c for c in (animation or {}).get('clips',[]) if c['name']==clip),None)
    envelopes={}
    if clipdata:
        for track in clipdata['tracks']:
            rows=track['streams'][5]
            if not rows:continue
            name=animation['bones'][track['bone']]['name']
            attr='.poe_fx_weight_'+str(track['bone'])
            envelopes[attr]=dict(bone=name,keys=[(row[0],row[-1]) for row in rows],fps=clipdata['fps'])
    for obj in objects:
        if obj.type!='MESH':continue
        mesh=obj.data
        position=mesh.attributes.get('.poe_fx_bind_position') or mesh.attributes.new('.poe_fx_bind_position','FLOAT_VECTOR','POINT')
        position.data.foreach_set('vector',[x for v in mesh.vertices for x in native_vector(v.co)])
        mesh_bind_normals(mesh)
        for attr,item in envelopes.items():
            weights=mesh.attributes.get(attr) or mesh.attributes.new(attr,'FLOAT','POINT')
            group=obj.vertex_groups.get(item['bone'])
            values=[]
            for vertex in mesh.vertices:
                values.append(sum(g.weight for g in vertex.groups if group and g.group==group.index))
            weights.data.foreach_set('value',values)
    return envelopes


def linear_keys(idblock):
    action=idblock.animation_data.action if idblock.animation_data else None
    if action:
        for layer in action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for curve in bag.fcurves:
                        for key in curve.keyframe_points:key.interpolation='LINEAR'


def import_armature(scene,animation,fps):
    import bpy
    from mathutils import Matrix,Vector
    from .effect_animation import pose
    data=bpy.data.armatures.new('Native AST');rig=bpy.data.objects.new('Native AST',data)
    scene.collection.objects.link(rig);bpy.context.view_layer.objects.active=rig;rig.select_set(True)
    native_basis=basis()
    locals_=[Matrix([b['matrix'][i:i+4] for i in range(0,16,4)]).transposed() for b in animation['bones']]
    rest=[None]*len(locals_)
    def world(i):
        if rest[i] is None:
            p=animation['bones'][i]['parent'];rest[i]=world(p)@locals_[i] if p!=-1 else locals_[i]
        return rest[i]
    order=[]
    def ordered(i):
        if i in order:return
        p=animation['bones'][i]['parent']
        if p!=-1:ordered(p)
        order.append(i)
    for i in range(len(locals_)):ordered(i)
    bpy.ops.object.mode_set(mode='EDIT')
    for i in order:
        bone=animation['bones'][i];edit=data.edit_bones.new(bone['name'])
        edit.matrix=native_basis@world(i)@native_basis;edit.length=10.
        if bone['parent']!=-1:edit.parent=data.edit_bones[animation['bones'][bone['parent']]['name']]
    bpy.ops.object.mode_set(mode='OBJECT');rig.animation_data_create()
    for clip in animation['clips']:
        action=bpy.data.actions.new(clip['name']);rig.animation_data.action=action
        last=max(1,round(clip['frames']*fps/clip['fps']))
        for frame in range(last+1):
            scene.frame_set(frame);matrices,_=pose(animation,clip['name'],frame*clip['fps']/fps)
            for i in order:
                pb=rig.pose.bones[animation['bones'][i]['name']];pb.rotation_mode='QUATERNION'
                pb.matrix=native_basis@matrices[i]@native_basis
                bpy.context.view_layer.update()
                for path in ('location','rotation_quaternion','scale'):pb.keyframe_insert(path,frame=frame)
        action.use_fake_user=True;linear_keys(rig)
    return rig
