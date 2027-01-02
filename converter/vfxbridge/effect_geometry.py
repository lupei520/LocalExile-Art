"""Object-local Geometry Nodes evaluation of proved native vertex varyings.

The base mesh keeps its source attributes. A shared immutable node group writes
the varying on evaluated CORNER data, before the surface shader interpolates it.
Only effect_vertex_plan may establish the live source semantics.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from .effect_graph import NumericBackend, Program, UnsupportedGraph
from .effect_shader import BlenderBackend

OWNER='vfxbridge.geometry_vertex_fade.v1'
MATERIAL_KEY='poe_geometry_vertex_fade'
OBJECT_KEY='poe_geometry_vertex_fades'
GROUP_KEY='poe_geometry_vertex_fade_fingerprint'
BIND_POSITION='.poe_fx_bind_position'
BIND_NORMAL='.poe_fx_bind_normal'
UV_NAME='UVMap'
UNIFORMS=('Color R','Color G','Color B','Color A','Time','StartTime')


def _json(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)


def _enum(owner,prop,value):
    allowed={i.identifier for i in owner.bl_rna.properties[prop].enum_items}
    if value not in allowed:raise UnsupportedGraph(f'Geometry varying requires {prop}={value}; available: {sorted(allowed)}')
    setattr(owner,prop,value)


def _uniform(modifier,identifier):
    try:return getattr(modifier.properties.inputs,identifier)
    except (AttributeError,TypeError) as exc:
        raise UnsupportedGraph('Geometry varying requires typed modifier socket inputs') from exc


def _restore(payload):
    from .effect_vertex_plan import restore_geometry_vertex_fade
    return restore_geometry_vertex_fade(json.loads(payload) if isinstance(payload,str) else payload)


def _curves(action):
    if action is None:return
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for curve in list(bag.fcurves):yield bag,curve


def _managed(modifier):
    return (modifier.type=='NODES' and modifier.node_group is not None
            and modifier.node_group.get('poe_geometry_owner')==OWNER)


class GeometryBackend(BlenderBackend):
    """Reuse the typed math backend without constructing surface-only nodes."""
    def __init__(self,tree,textures,group_input,plan):
        NumericBackend.__init__(self,terrain_plane=plan.terrain_plane)
        self.tree=tree;self.textures=textures;self.images={};self.samples=[];self.warnings=set()
        self.uniforms=group_input;self.plan=plan;self.matrix=None
        self.uv=self.named(UV_NAME)[:2]
        self.position=self.named(BIND_POSITION)
        self.vertex_color=tuple(group_input.outputs[name] for name in UNIFORMS[:4])

    def named(self,name):
        node=self.node('GeometryNodeInputNamedAttribute');_enum(node,'data_type','FLOAT_VECTOR')
        node.inputs['Name'].default_value=name
        return self.split(node.outputs['Attribute'])

    def transform(self,lanes,point=False):
        if self.matrix is None:
            owner=self.node('GeometryNodeSelfObject');info=self.node('GeometryNodeObjectInfo')
            _enum(info,'transform_space','ORIGINAL')
            self.tree.links.new(owner.outputs['Self Object'],info.inputs['Object'])
            self.matrix=info.outputs['Transform']
        node=self.node('FunctionNodeTransformPoint' if point else 'FunctionNodeTransformDirection')
        self.tree.links.new(self.matrix,node.inputs['Transform'])
        name='Vector' if point else 'Direction'
        self.tree.links.new(self.vector(lanes),node.inputs[name])
        return self.split(node.outputs[name])

    def input(self,name,default):
        if name in ('uv','vertex_uv'):return self.uv
        if name=='vertex_color':return self.vertex_color
        if name in ('vertex_position','local_position'):
            return (*self.position,1.) if name=='vertex_position' else self.position
        if name in ('Time','StartTime'):return (self.uniforms.outputs[name],)
        if name in ('CameraPos','RandomSeed','FromVertexVariance','ViewDirection'):
            raise UnsupportedGraph('Geometry varying has no established source for '+name)
        if name=='vertex_normal':return self.named(BIND_NORMAL)
        if name=='ModelOrigin':return self.native(self.transform((0.,0.,0.),True))
        if name=='ModelScale':
            vector=self.transform(self.native((1.,0.,0.)))
            squares=[self.math('MULTIPLY',value,value) for value in vector]
            return (self.math('SQRT',self.math('ADD',self.math('ADD',squares[0],squares[1]),squares[2])),)
        if name in ('skinned_position','world_position'):
            value=self.custom('ModelTransform',{'model_vec':(*self.position,1.)},[])
            return value if name=='skinned_position' else value[:3]
        # Program initializes unused channels eagerly. The strict immutable
        # planner rejects unsupported live semantics before this backend runs.
        return tuple(default)

    def sample(self,parameters,uv,lod=None):
        import bpy
        if lod is None or len(lod)!=1 or not isinstance(lod[0],(int,float)) or float(lod[0])!=0.:
            raise UnsupportedGraph('Geometry varying accepts only proved static LOD 0')
        ref=parameters.get('path')
        if not ref:raise UnsupportedGraph('Geometry varying texture parameter has no path')
        key=ref.replace(chr(92),'/').lower();path=self.textures.get(key)
        if path is None or not Path(path).is_file():raise UnsupportedGraph('Missing texture '+ref)
        srgb=bool(parameters.get('srgb',False));imkey=key,srgb
        if imkey not in self.images:
            image=bpy.data.images.load(str(path),check_existing=False)
            self.images[imkey]=image
            image.name=Path(ref).name+(' [vertex sRGB]' if srgb else ' [vertex data]')
            image.colorspace_settings.name='sRGB' if srgb else 'Non-Color'
            _enum(image,'alpha_mode','CHANNEL_PACKED');image.pack()
        node=self.node('GeometryNodeImageTexture')
        _enum(node,'interpolation','Linear');_enum(node,'extension','REPEAT')
        node.inputs['Image'].default_value=self.images[imkey]
        self.tree.links.new(self.vector((*uv[:2],0.)),node.inputs['Vector'])
        self.samples.append(dict(path=key,lod=0,srgb=srgb))
        return (*self.split(node.outputs['Color']),node.outputs['Alpha'])

    def custom(self,kind,inputs,parameters):
        if kind=='ModelTransform':
            lanes=inputs['model_vec']
            linear=self.native(self.transform(self.native(lanes[:3])))
            origin=self.input('ModelOrigin',(0.,0.,0.))
            return (*(self.math('ADD',d,self.math('MULTIPLY',o,lanes[3])) for d,o in zip(linear,origin)),lanes[3])
        return NumericBackend.custom(self,kind,inputs,parameters)

    def local_displacement_to_world(self,displacement):
        linear=self.native(self.transform(self.native(displacement[:3])))
        origin=self.input('ModelOrigin',(0.,0.,0.))
        weight=displacement[3] if len(displacement)>3 else 0.
        return tuple(self.math('ADD',d,self.math('MULTIPLY',o,weight)) for d,o in zip(linear,origin))

    def contact_depth(self,world_position):
        raise UnsupportedGraph('Geometry varying cannot read scene depth')

    def depth_distance(self,world_position):
        raise UnsupportedGraph('Geometry varying cannot read view-ray scene depth')


def _find_group(plan):
    import bpy
    candidates=[group for group in bpy.data.node_groups if group.get(GROUP_KEY)==plan.fingerprint]
    for group in candidates:
        if (group.bl_idname!='GeometryNodeTree' or group.get('poe_geometry_owner')!=OWNER
                or group.get('poe_geometry_payload')!=_json(plan.payload())):
            raise UnsupportedGraph('Geometry varying group provenance conflicts with its plan')
    if len(candidates)>1:raise UnsupportedGraph('Geometry varying has duplicate managed groups')
    return candidates[0] if candidates else None


class PreparedGeometryVarying:
    def __init__(self,plan,tree,images=(),*,created=False,report=None):
        self.plan=plan;self.tree=tree;self.images=tuple(images);self.created=created
        self.report=report or {};self.committed=False

    def commit(self,deferred=False):
        # A deferred PET material is created before any object. Keep exactly
        # that prepared group until its first real modifier takes ownership.
        if deferred and self.tree.users==0:self.tree.use_fake_user=True
        self.committed=True
        return self

    def rollback(self):
        import bpy
        if self.committed:return
        if self.created and self.tree.name in bpy.data.node_groups and self.tree.users==0:
            bpy.data.node_groups.remove(self.tree)
        for image in self.images:
            if image.name in bpy.data.images and image.users==0:bpy.data.images.remove(image)


def prepare_geometry_varying(plan,textures):
    """Build without modifying any material, object, mesh or Action."""
    import bpy
    if plan is None or plan.is_static:raise UnsupportedGraph('Geometry varying preparation requires a dynamic vertex plan')
    for ref,identity in plan.texture_identities.items():
        path=textures.get(ref)
        if path is None or not Path(path).is_file():raise UnsupportedGraph('Missing texture '+ref)
        if hashlib.sha256(Path(path).read_bytes()).hexdigest()!=identity['sha256']:
            raise UnsupportedGraph('Geometry varying texture identity changed: '+ref)
    existing=_find_group(plan)
    if existing is not None:return PreparedGeometryVarying(plan,existing)
    tree=bpy.data.node_groups.new('Native vertex fade '+plan.fingerprint[:16],'GeometryNodeTree')
    backend=None
    try:
        tree.is_modifier=True
        tree.interface.new_socket(name='Geometry',in_out='INPUT',socket_type='NodeSocketGeometry')
        tree.interface.new_socket(name='Geometry',in_out='OUTPUT',socket_type='NodeSocketGeometry')
        uniforms={}
        for name in UNIFORMS:
            socket=tree.interface.new_socket(name=name,in_out='INPUT',socket_type='NodeSocketFloat')
            socket.default_value=1. if name.startswith('Color ') else 0.
            uniforms[name]=socket.identifier
        inp=tree.nodes.new('NodeGroupInput');out=tree.nodes.new('NodeGroupOutput')
        backend=GeometryBackend(tree,textures,inp,plan)
        program=Program(plan.document,plan.graphs,backend).run(stages=plan.stages)
        store=tree.nodes.new('GeometryNodeStoreNamedAttribute')
        _enum(store,'data_type','FLOAT');_enum(store,'domain','CORNER')
        store.inputs['Name'].default_value=plan.attribute_name
        tree.links.new(inp.outputs['Geometry'],store.inputs['Geometry'])
        backend.link(program.state['vertex_fade'][0],store.inputs['Value'])
        tree.links.new(store.outputs['Geometry'],out.inputs['Geometry'])
        tree['poe_geometry_owner']=OWNER;tree[GROUP_KEY]=plan.fingerprint
        tree['poe_geometry_payload']=_json(plan.payload())
        tree['poe_geometry_uniforms']=_json(uniforms)
        tree['poe_geometry_attribute']=plan.attribute_name
        report=dict(nodes=len(tree.nodes),links=len(tree.links),samples=backend.samples,stages=program.trace,
                    interpolation='CORNER vertex evaluation, linear triangle interpolation',
                    nativeShaderCaptured=False)
        tree['poe_geometry_report']=_json(report)
        return PreparedGeometryVarying(plan,tree,backend.images.values(),created=True,report=report)
    except BaseException:
        images=tuple(backend.images.values()) if backend is not None else ()
        bpy.data.node_groups.remove(tree)
        for image in images:
            if image.users==0:bpy.data.images.remove(image)
        raise


def _preflight(obj,plan):
    if obj.type!='MESH':raise UnsupportedGraph('Geometry varying binding requires a mesh object')
    if obj.library or obj.data.library:raise UnsupportedGraph('Geometry varying cannot bind linked library objects')
    mesh=obj.data
    if mesh.shape_keys is not None:raise UnsupportedGraph('Geometry varying through shape keys is not implemented')
    if any(not _managed(modifier) for modifier in obj.modifiers):
        raise UnsupportedGraph('Geometry varying through non-managed modifiers or skinning is not implemented')
    if mesh.attributes.get(plan.attribute_name) is not None:
        raise UnsupportedGraph('Geometry varying attribute conflicts with an existing base mesh attribute')
    req=plan.requirements
    requires=lambda name:bool(req.get(name)) if isinstance(req,dict) else name in req
    if requires('bind_position') or requires('model_transform'):
        attribute=mesh.attributes.get(BIND_POSITION)
        if attribute is None or attribute.domain!='POINT' or attribute.data_type!='FLOAT_VECTOR' or len(attribute.data)!=len(mesh.vertices):
            raise UnsupportedGraph('Geometry varying requires the native POINT bind-position attribute')
    if requires('uv'):
        uv=mesh.uv_layers.get(UV_NAME);attribute=mesh.attributes.get(UV_NAME)
        if uv is None or attribute is None or attribute.domain!='CORNER' or attribute.data_type!='FLOAT2' or len(attribute.data)!=len(mesh.loops):
            raise UnsupportedGraph('Geometry varying requires a native CORNER UVMap attribute')
    if requires('bind_normal'):
        attribute=mesh.attributes.get(BIND_NORMAL)
        if attribute is None or attribute.domain!='CORNER' or attribute.data_type!='FLOAT_VECTOR' or len(attribute.data)!=len(mesh.loops):
            raise UnsupportedGraph('Geometry varying requires the native CORNER bind-normal attribute')
    try:metadata=json.loads(obj.get(OBJECT_KEY,'{}'))
    except (TypeError,ValueError) as exc:raise UnsupportedGraph('Geometry varying object metadata is invalid') from exc
    if not isinstance(metadata,dict):raise UnsupportedGraph('Geometry varying object metadata is invalid')
    for modifier in obj.modifiers:
        if not _managed(modifier):continue
        fingerprint=modifier.node_group.get(GROUP_KEY)
        if metadata.get(fingerprint)!=modifier.name:
            raise UnsupportedGraph('Geometry varying modifier has no matching object provenance')


def _object_plans(obj,plans,overrides):
    result={plan.fingerprint:plan for plan in plans}
    for material in obj.data.materials:
        if material is None:continue
        if material in overrides:plan=overrides[material]
        else:
            payload=material.get(MATERIAL_KEY)
            plan=_restore(payload) if payload else None
        if plan is not None and not plan.is_static:result[plan.fingerprint]=plan
    return tuple(result.values())


class GeometryBindingTransaction:
    def __init__(self,entries):
        self.entries=entries;self.added=[];self.metadata=[];self.applied=False;self.finished=False
        self.action_swaps=[]

    def apply(self):
        if self.finished:raise UnsupportedGraph('Geometry binding transaction is already finished')
        if self.applied:return self
        try:
            for obj,plans,trees in self.entries:
                previous=obj.get(OBJECT_KEY)
                self.metadata.append((obj,previous))
                metadata=json.loads(previous or '{}')
                for plan in plans:
                    tree=trees[plan.fingerprint]
                    existing=next((modifier for modifier in obj.modifiers if _managed(modifier) and modifier.node_group==tree),None)
                    if existing is not None:continue
                    modifier=obj.modifiers.new('Native vertex fade '+plan.fingerprint[:16],'NODES')
                    self.added.append((obj,modifier))
                    modifier.node_group=tree
                    uniforms=json.loads(tree['poe_geometry_uniforms'])
                    values=dict(zip(UNIFORMS,(*tuple(obj.color),0.,0.)))
                    for name,identifier in uniforms.items():_uniform(modifier,identifier).value=values[name]
                    metadata[plan.fingerprint]=modifier.name
                if metadata:obj[OBJECT_KEY]=_json(metadata)
                obj.update_tag()
            self.applied=True
            return self
        except BaseException:
            self.rollback();raise

    def commit(self):
        if self.finished:return self
        if not self.applied:self.apply()
        for obj,plans,trees in self.entries:
            needed={plan.fingerprint for plan in plans}
            obsolete=[modifier for modifier in obj.modifiers if _managed(modifier) and modifier.node_group.get(GROUP_KEY) not in needed]
            action=obj.animation_data.action if obj.animation_data else None
            if obsolete and action is not None and action.users>1:
                copied=action.copy();obj.animation_data.action=copied
                self.action_swaps.append((obj,action,copied));action=copied
            metadata=json.loads(obj.get(OBJECT_KEY,'{}'))
            for modifier in obsolete:
                prefix=modifier.path_from_id()+'.'
                for bag,curve in _curves(action):
                    if curve.data_path.startswith(prefix):bag.fcurves.remove(curve)
                metadata.pop(modifier.node_group.get(GROUP_KEY),None)
                obj.modifiers.remove(modifier)
            if metadata:obj[OBJECT_KEY]=_json(metadata)
            elif OBJECT_KEY in obj:del obj[OBJECT_KEY]
            for tree in trees.values():
                if tree.use_fake_user:tree.use_fake_user=False
            obj.update_tag()
        self.finished=True
        return self

    def rollback(self):
        import bpy
        if self.finished:return
        for obj,modifier in reversed(self.added):
            if modifier.name in obj.modifiers:
                prefix=modifier.path_from_id()+'.'
                action=obj.animation_data.action if obj.animation_data else None
                for bag,curve in _curves(action):
                    if curve.data_path.startswith(prefix):bag.fcurves.remove(curve)
                obj.modifiers.remove(modifier)
        for obj,previous in reversed(self.metadata):
            if previous is None:
                if OBJECT_KEY in obj:del obj[OBJECT_KEY]
            else:obj[OBJECT_KEY]=previous
            obj.update_tag()
        for obj,previous,copy in reversed(self.action_swaps):
            obj.animation_data.action=previous
            if copy.users==0:bpy.data.actions.remove(copy)
        self.finished=True


def prepare_geometry_bindings(objects,*,plans=(),prepared=(),material_overrides=None):
    """Validate every target before the first modifier or metadata write."""
    plans=tuple(plans);prepared=tuple(prepared);overrides=material_overrides or {}
    available={item.plan.fingerprint:item.tree for item in prepared}
    entries=[];seen=set()
    for obj in objects:
        if obj in seen:continue
        seen.add(obj)
        if obj.type!='MESH':raise UnsupportedGraph('Geometry varying requires object bindings, not mesh datablocks')
        selected=_object_plans(obj,plans,overrides);trees={}
        for plan in selected:
            _preflight(obj,plan)
            tree=available.get(plan.fingerprint) or _find_group(plan)
            if tree is None:raise UnsupportedGraph('Geometry varying has no prepared node group')
            uniforms=json.loads(tree['poe_geometry_uniforms'])
            if set(uniforms)!=set(UNIFORMS):raise UnsupportedGraph('Geometry varying uniform interface is invalid')
            trees[plan.fingerprint]=tree
        # Include already managed objects even when a replacement removes the
        # last consumer, so commit can remove exactly those obsolete bindings.
        if selected or obj.get(OBJECT_KEY):entries.append((obj,selected,trees))
    return GeometryBindingTransaction(entries)


def bind_geometry_varyings(objects,**kwargs):
    transaction=prepare_geometry_bindings(objects,**kwargs)
    transaction.apply();transaction.commit()
    return transaction


def key_geometry_uniforms(obj,*,color,time,frame,start_time=0.):
    """Key source-clock uniforms in the object's ordinary Action."""
    values=tuple(color)+(time,start_time)
    if len(values)!=6 or not math.isfinite(float(frame)) or any(not math.isfinite(float(value)) for value in values):
        raise UnsupportedGraph('Geometry varying uniforms require finite RGBA, time and frame')
    targets=[]
    for modifier in obj.modifiers:
        if not _managed(modifier):continue
        uniforms=json.loads(modifier.node_group['poe_geometry_uniforms'])
        for name,value in zip(UNIFORMS,values):targets.append((_uniform(modifier,uniforms[name]),float(value)))
    for target,value in targets:
        target.value=value
        target.keyframe_insert('value',frame=frame)
    if targets:obj.update_tag()
    return len(targets)//6


def linear_geometry_clocks(obj):
    """Time remains linear if an assembly clips future source-frame keys."""
    action=obj.animation_data.action if obj.animation_data else None
    paths=set()
    for modifier in obj.modifiers:
        if not _managed(modifier):continue
        uniforms=json.loads(modifier.node_group['poe_geometry_uniforms'])
        paths.add(_uniform(modifier,uniforms['Time']).path_from_id('value'))
    for _,curve in _curves(action):
        if curve.data_path in paths:
            _enum(curve,'extrapolation','LINEAR')
            for key in curve.keyframe_points:_enum(key,'interpolation','LINEAR')


def release_deferred_geometry(material):
    """Release an unused deferred group after an entire PET key is omitted."""
    import bpy
    payload=material.get(MATERIAL_KEY)
    if not payload:return
    plan=_restore(payload);group=_find_group(plan)
    if group is None:return
    for other in bpy.data.materials:
        if other==material or not other.get(MATERIAL_KEY):continue
        if _restore(other[MATERIAL_KEY]).fingerprint==plan.fingerprint:return
    if group.users>int(group.use_fake_user):return
    images={node.inputs['Image'].default_value for node in group.nodes
            if node.bl_idname=='GeometryNodeImageTexture' and node.inputs['Image'].default_value is not None}
    group.use_fake_user=False
    bpy.data.node_groups.remove(group)
    for image in images:
        if image.users==0:bpy.data.images.remove(image)
