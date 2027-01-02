"""Prove and serialize the live vertex closure behind FromVertexFade.

Plans describe source computation only. Blender object validation, image packing
and transactional modifier installation live in effect_geometry.
"""
from __future__ import annotations

from dataclasses import dataclass
import copy
import hashlib
import json
import math
from pathlib import Path
import re

from .effect_graph import (INPUTS, SINKS, WIDTHS, VERTEX_STAGES, NumericBackend,
                           Program, UnsupportedGraph, output_vertex_fade_stage)
from .effect_varying import _live_roots, _written_lanes, _PURE, _PURE_PATTERN

CONTRACT='vfxbridge.geometry_vertex_fade.v1'
SAMPLING=dict(lod=0, interpolation='Linear', extension='REPEAT',
              alpha='CHANNEL_PACKED', domain='CORNER', uv_name='UVMap')


def _json(value):
    try:return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)
    except (ValueError,TypeError) as exc:
        raise UnsupportedGraph('Vertex fade plan requires finite serializable parameters') from exc


@dataclass(frozen=True)
class GeometryVaryingPlan:
    document: dict
    graphs: dict
    fingerprint: str
    requirements: dict
    required_inputs: tuple
    texture_identities: dict
    texture_samples: tuple
    terrain_plane: float | None
    is_static: bool=False
    stages: tuple=VERTEX_STAGES
    uv_name: str='UVMap'

    @property
    def attribute_name(self):return '.poe_fx_geometry_fade_'+self.fingerprint[:24]

    def _content(self):
        return dict(contract=CONTRACT,document=self.document,graphs=self.graphs,
                    requirements=self.requirements,required_inputs=list(self.required_inputs),
                    texture_identities=self.texture_identities,texture_samples=list(self.texture_samples),
                    terrain_plane=self.terrain_plane,is_static=self.is_static,
                    stages=list(self.stages),uv_name=self.uv_name,sampling=SAMPLING)

    def payload(self):return dict(self._content(),fingerprint=self.fingerprint)

    def report(self):
        return dict(contract=CONTRACT,fingerprint=self.fingerprint,attribute=self.attribute_name,
                    stages=list(self.stages),requirements=self.requirements,
                    requiredInputs=list(self.required_inputs),textureSamples=list(self.texture_samples),
                    terrainPlaneNativeHeight=self.terrain_plane,isStatic=self.is_static,
                    interpolation='CORNER vertex attribute',sampling=SAMPLING)


def _plan(document,graphs,requirements,required_inputs,identities,samples,terrain_plane,is_static=False):
    plan=GeometryVaryingPlan(document,graphs,'',requirements,tuple(sorted(required_inputs)),
                             identities,tuple(samples),terrain_plane,is_static)
    return GeometryVaryingPlan(document,graphs,hashlib.sha256(_json(plan._content()).encode()).hexdigest(),
                               requirements,plan.required_inputs,identities,plan.texture_samples,
                               terrain_plane,is_static)


def restore_geometry_vertex_fade(payload):
    if payload.get('contract')!=CONTRACT or payload.get('sampling')!=SAMPLING:
        raise UnsupportedGraph('Unsupported geometry vertex fade plan contract')
    if payload.get('stages')!=list(VERTEX_STAGES) or payload.get('uv_name')!='UVMap':
        raise UnsupportedGraph('Unsupported geometry vertex fade stage or UV contract')
    plan=_plan(payload['document'],payload['graphs'],payload['requirements'],
               payload['required_inputs'],payload['texture_identities'],payload['texture_samples'],
               payload['terrain_plane'],payload['is_static'])
    if plan.fingerprint!=payload.get('fingerprint'):
        raise UnsupportedGraph('Geometry vertex fade plan fingerprint does not match its expression')
    return plan


def _key(ref):return ref['type'],ref.get('index',0)


def _static_candidate(instances):
    """A positive proof, independent of exception text from the static baker."""
    needed={'vertex_fade'}
    for _,_,graph in instances:
        if any(l['dst']['type']=='OutputVertexFade' and l['dst'].get('stage','VertexInit')!='VertexInit'
               for l in graph.get('links',[])):return False
    for instance,_,graph in reversed(instances):
        roots=_live_roots(graph,needed)
        if not roots:continue
        before=set(needed)
        for channel in {SINKS[l['dst']['type']] for l in roots}:
            lanes=set()
            for link in roots:
                if SINKS[link['dst']['type']]==channel:
                    lanes.update(_written_lanes(link,channel) or ())
            if lanes>=set(range(WIDTHS[channel])):before.discard(channel)
        seen=set();visiting=set()
        def visit(ref):
            kind=ref['type'];key=_key(ref)
            if ref.get('stage','VertexInit')!='VertexInit':return False
            if kind in INPUTS:
                if kind!='InputVertexPosition':return False
                before.add('vertex_position');return True
            if kind not in _PURE and not _PURE_PATTERN.fullmatch(kind):return False
            if kind.startswith('ConstantPixel'):return False
            if key in visiting:return False
            if key in seen:return True
            visiting.add(key)
            for link in graph.get('links',[]):
                if _key(link['dst'])==key and link['dst'].get('stage','VertexInit')=='VertexInit':
                    if not visit(link['src']):return False
            visiting.remove(key);seen.add(key);return True
        if not all(visit(link['src']) for link in roots):return False
        needed=before
    return True


_PURE_VERTEX_PATTERN=re.compile(
    r'(?:Constant(?:Vertex(?:Bool|[234])?|Float[234]?|Bool)|'
    r'(?:Multiply|Add|Subtract|Divide|Max|Min|OneMinus|Negate|Saturate|Lerp)[234]?|'
    r'(?:MultiplyConst|AddConst)[234]?|Dummy[234]?|Connection[234]?)$')
_KNOWN=_PURE|{'Time','StartTime','ModelTransform','ModelOrigin','InputTexture',
               'SampleTextureLod','SampleInputTextureLod','TerrainHeightMapSlopeFade','Noise31'}
_INPUT_CHANNELS={'InputVertexUV':'vertex_uv','InputVertexColor':'vertex_color',
                 'InputVertexPosition':'vertex_position'}
_INPUT_DEFAULT_STAGES={'InputVertexUV':'LocalTransform','InputVertexColor':'WorldTransform',
                       'InputVertexPosition':'WorldTransform','InputVertexNormal':'WorldTransform'}


def _fade_hint(graph,dst):
    """Order unresolved writers; validate only the final live dependency closure."""
    if dst.get('stage') is not None:
        if dst['stage'] not in VERTEX_STAGES:
            raise UnsupportedGraph('OutputVertexFade has unsupported vertex stage '+dst['stage'])
        return dst['stage']
    into={}
    for link in graph.get('links',[]):into.setdefault(_key(link['dst']),[]).append(link)
    def visit(ref,seen):
        key=(*_key(ref),ref.get('stage'))
        if key in seen:return []
        seen=seen|{key};stage=ref.get('stage') or _INPUT_DEFAULT_STAGES.get(ref['type'])
        result=[VERTEX_STAGES.index(stage)] if stage in VERTEX_STAGES else []
        if ref['type'] not in INPUTS:
            for link in into.get(_key(ref),[]):result.extend(visit(link['src'],seen))
        return result
    ranks=[]
    for link in graph.get('links',[]):
        if _key(link['dst'])==_key(dst) and link['dst'].get('stage') is None:
            ranks.extend(visit(link['src'],set()))
    return VERTEX_STAGES[max(ranks,default=len(VERTEX_STAGES)-1)]


class _NotConstant(Exception):pass


class _Constants(Program):
    def socket(self,ref):
        kind=ref['type']
        if (kind not in _PURE and not _PURE_VERTEX_PATTERN.fullmatch(kind)
                and kind!='InputTexture'):
            raise _NotConstant(kind)
        return super().socket(ref)


def _constant_program(instance,graph,stage):
    program=_Constants(dict(graphinstances=[dict(instance,parent='g')]),{'g':graph},NumericBackend())
    program.stage=stage;program.instance=0;program.params=program.instances[0][2]
    program.nodes={_key(n):n for n in graph.get('nodes',[])}
    program.into={}
    for link in graph.get('links',[]):program.into.setdefault(_key(link['dst']),[]).append(link)
    program.before=program.state.copy();program.cache={};program.visiting=set()
    return program


def geometry_vertex_fade(document,graphs,textures=None,*,consumed=False,particle=False,
                         atlas=(1,1),skinned=False,envelopes=False,terrain_plane=None):
    """Return a proved live plan only for an actually consumed pixel varying.

    Unknown operations are errors when live. Dead sink writes and unused graph
    branches are removed before capability checks; no shader approximation is
    substituted when a dependency is unsupported.
    """
    if not consumed:return None
    instances=[];has_fade=False
    for instance in document.get('graphinstances',[]):
        ref=instance['parent'].replace(chr(92),'/').lower();graph=graphs.get(ref)
        if graph is None:raise UnsupportedGraph('Missing graph '+ref)
        instances.append((instance,ref,graph))
        has_fade|=any(l['dst']['type']=='OutputVertexFade' for l in graph.get('links',[]))
    if not has_fade:return None
    if terrain_plane is not None and (not isinstance(terrain_plane,(int,float)) or not math.isfinite(terrain_plane)):
        raise UnsupportedGraph('Geometry vertex fade requires finite explicit terrain height')
    if _static_candidate(instances):
        from .effect_varying import static_vertex_fade
        static=static_vertex_fade(document,graphs)
        return _plan(copy.deepcopy(static.document),copy.deepcopy(static.graphs),
                     dict(bind_position=True),('vertex_position',),{},(),None,True)
    if skinned or envelopes:
        raise UnsupportedGraph('Geometry vertex fade does not support skinning, shape keys or AST envelopes')
    if tuple(atlas)!=(1,1):
        raise UnsupportedGraph('Geometry vertex fade does not support animated particle atlases')
    return _dynamic_plan(instances,textures or {},particle,terrain_plane)


def _dynamic_plan(instances,textures,particle,terrain_plane):
    # Each lane stores its most recent writer. Snapshots are immutable tuples,
    # so explicit reads of an earlier stage cannot accidentally see a later
    # graph instance's state. Synthetic world transitions retain local writes.
    state={c:tuple(('initial',c,lane) for lane in range(n)) for c,n in WIDTHS.items()}
    events=[];snapshots={};stage_steps={};has_local_position=False;has_world_rows=False
    for stage in VERTEX_STAGES:
        if stage=='WorldTransform':
            previous=state['vertex_position']
            state['vertex_position']=tuple(('world',lane,previous if has_local_position else ()) for lane in range(4))
            state['vertex_normal']=tuple(('initial','skinned_normal',lane) for lane in range(3))
        for instance_index,(instance,ref,graph) in enumerate(instances):
            event_index=len(events);snapshots[stage,instance_index]=state.copy()
            stage_steps[stage,instance_index]=event_index
            events.append((stage,instance_index,instance,ref,graph))
            updates={}
            for link_index,link in enumerate(graph.get('links',[])):
                dst=link['dst'];channel=SINKS.get(dst['type'])
                if channel is None:continue
                target=_fade_hint(graph,dst) if channel=='vertex_fade' else dst.get('stage','VertexInit' if dst['type'].startswith('OutputVertex') else 'PreLighting')
                if target!=stage:continue
                values=list(updates.get(channel,state[channel]))
                for lane in _written_lanes(link,channel) or range(WIDTHS[channel]):
                    if lane<WIDTHS[channel]:values[lane]=('link',event_index,link_index)
                updates[channel]=tuple(values)
                if channel=='vertex_position' and stage in ('VertexInit','LocalTransform'):has_local_position=True
                if channel=='vertex_position' and stage in ('VertexInit','LocalTransform','WorldTransform'):has_world_rows=True
            state.update(updates)
            if 'vertex_uv' in updates and stage in ('VertexInit','WorldTransform'):state['uv']=state['vertex_uv']
        if stage=='WorldTransform' and has_world_rows:state['world_position']=state['vertex_position'][:3]
    selected={};active_nodes={};visited_origins=set();visited_nodes=set();visiting=set()
    requirements={};required_inputs=set();samples=[];identities={}
    def require_initial(channel):
        required_inputs.add(channel)
        if channel in ('vertex_position','local_position'):
            requirements['bind_position']=True
        elif channel in ('uv','vertex_uv'):requirements['uv']=True
        elif channel=='vertex_color':
            if not particle:raise UnsupportedGraph('Geometry vertex fade requires explicit particle color uniforms; mesh vertex colors are not implemented')
            requirements['particle_color']=True
        elif channel=='vertex_fade':pass
        else:raise UnsupportedGraph('Geometry vertex fade has unsupported live initial semantic '+channel)
    def visit_origin(origin):
        if origin in visited_origins:return
        visited_origins.add(origin)
        if origin[0]=='initial':require_initial(origin[1]);return
        if origin[0]=='world':
            requirements['bind_position']=True;requirements['model_transform']=True
            required_inputs.update(('vertex_position','ModelTransform'))
            for source in origin[2]:visit_origin(source)
            return
        _,event_index,link_index=origin
        stage,index,instance,ref,graph=events[event_index]
        link=graph['links'][link_index]
        selected.setdefault(index,set()).add(link_index)
        visit_ref(event_index,link['src'])
    def visit_ref(event_index,source):
        stage,index,instance,ref,graph=events[event_index];kind=source['type']
        source_stage=source.get('stage',stage)
        if source_stage not in VERTEX_STAGES or VERTEX_STAGES.index(source_stage)>VERTEX_STAGES.index(stage):
            raise UnsupportedGraph('Geometry vertex fade reads unsupported or future stage '+str(source_stage))
        key=(event_index,*_key(source),source_stage)
        if kind in INPUTS:
            key=(*key,source.get('variable'),source.get('swizzle'))
        if key in visiting:raise UnsupportedGraph('Graph cycle at '+kind)
        if key in visited_nodes:return
        if kind in INPUTS:
            channel=_INPUT_CHANNELS.get(kind)
            if channel is None:raise UnsupportedGraph('Geometry vertex fade has unsupported semantic dependency '+kind)
            snapshot=snapshots[source_stage,index][channel]
            lanes=source.get('swizzle') or source.get('variable','')
            groups=('xr','yg','zb','wa')
            read={next(i for i,g in enumerate(groups) if c in g) for c in lanes} if lanes and all(c in 'xyrgz b wa'.replace(' ','') for c in lanes) else set(range(WIDTHS[channel]))
            for lane in read:
                if lane>=len(snapshot):raise UnsupportedGraph('Geometry vertex fade has invalid input swizzle')
                visit_origin(snapshot[lane])
            visited_nodes.add(key);return
        if source_stage!=stage:
            raise UnsupportedGraph('Geometry vertex fade cross-stage arithmetic is not implemented')
        if kind not in _KNOWN and not _PURE_VERTEX_PATTERN.fullmatch(kind):
            raise UnsupportedGraph('Geometry vertex fade has dynamic or unsupported dependency '+kind)
        visiting.add(key);active_nodes.setdefault(index,set()).add(_key(source))
        if kind in ('Time','StartTime'):
            requirements['time' if kind=='Time' else 'start_time']=True;required_inputs.add(kind)
        if kind in ('ModelOrigin','ModelTransform'):
            requirements['model_transform']=True;required_inputs.add(kind)
        if kind=='TerrainHeightMapSlopeFade':
            if terrain_plane is None:raise UnsupportedGraph('Geometry vertex fade terrain sampling requires an explicit flat plane')
            requirements['terrain']=True;requirements['model_transform']=True
        for link_index,link in enumerate(graph.get('links',[])):
            if _key(link['dst'])==_key(source) and link['dst'].get('stage',stage)==stage:
                selected.setdefault(index,set()).add(link_index);visit_ref(event_index,link['src'])
        if kind in ('SampleTextureLod','SampleInputTextureLod'):
            constants=_constant_program(instance,graph,stage)
            try:
                lod=constants.feed(_key(source),'lod')
                if len(lod)!=1 or lod[0]!=0.:raise _NotConstant('nonzero LOD')
                parameters=(dict(constants.parameter(kind,source.get('index',0))) if kind=='SampleTextureLod'
                            else constants.feed(_key(source),'in_texture')[0])
                if kind=='SampleTextureLod':
                    defaults=constants.nodes.get(_key(source),{}).get('parameters',[])
                    parameters.setdefault('srgb',defaults[0].get('srgb',False) if defaults else False)
            except (_NotConstant,ArithmeticError,TypeError,IndexError) as exc:
                raise UnsupportedGraph('Geometry vertex fade accepts only proved static LOD 0 and constant texture handles') from exc
            path=parameters.get('path') if isinstance(parameters,dict) else None
            if not path:raise UnsupportedGraph('Geometry vertex fade texture parameter has no path')
            path=path.replace(chr(92),'/').lower();actual=textures.get(path)
            if actual is None or not Path(actual).is_file():raise UnsupportedGraph('Missing texture '+path)
            srgb=bool(parameters.get('srgb',False));digest=hashlib.sha256(Path(actual).read_bytes()).hexdigest()
            if path in identities and identities[path]['srgb']!=srgb:
                raise UnsupportedGraph('Geometry vertex fade texture has conflicting color-space bindings')
            identities[path]=dict(sha256=digest,srgb=srgb)
            linked=any(_key(l['dst'])==_key(source) and l['dst'].get('variable')=='lod'
                       and l['dst'].get('stage',stage)==stage for l in graph.get('links',[]))
            samples.append(dict(path=path,srgb=srgb,lod=0,
                                lodSource='constant-expression' if linked else 'native-unconnected-zero'))
        visiting.remove(key);visited_nodes.add(key)
    for origin in state['vertex_fade']:visit_origin(origin)
    document=dict(graphinstances=[]);projected={}
    for index,(instance,ref,graph) in enumerate(instances):
        if index not in selected:continue
        links=[copy.deepcopy(link) for n,link in enumerate(graph.get('links',[])) if n in selected[index]]
        for link in links:
            if link['dst']['type']=='OutputVertexFade':link['dst']['stage']=_fade_hint(graph,link['dst'])
        keys=active_nodes.get(index,set())|{_key(l['dst']) for l in links}
        nodes=[copy.deepcopy(n) for n in graph.get('nodes',[]) if _key(n) in keys]
        custom={n.get('custom_parameter') for n in nodes if n.get('custom_parameter')}
        name=f'.poe_geometry_vertex_fade/{index}'
        document['graphinstances'].append(dict(parent=name,custom_parameters=[copy.deepcopy(p) for p in instance.get('custom_parameters',[]) if p['name'] in custom]))
        projected[name]=dict(nodes=nodes,links=links)
        for link in links:
            if link['dst']['type']=='OutputVertexFade':
                output_vertex_fade_stage(projected[name],link['dst'])
    return _plan(document,projected,requirements,required_inputs,identities,samples,terrain_plane)
