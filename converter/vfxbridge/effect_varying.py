"""Proven static bind-position expressions for native vertex fade varyings.

legacy OutputVertexFade writes TEXCOORD3 in the vertex shader. Re-evaluating
its nonlinear expression in a surface shader changes triangle interiors.
Only the live VertexInit dependency closure is eligible for this bake.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
import re

from .effect_graph import INPUTS, WIDTHS, NumericBackend, Program, UnsupportedGraph

_CHANNELS={'OutputVertexFade':'vertex_fade','VertexPosition':'vertex_position'}
_PURE={'One','Zero','Half','If','Power','SmoothStep','Clamp','FitRange',
       'FitRangeFromInput','Luminance','DotProduct3','Length3','Normalize3',
       'Sine','Cosine','Ceil','Ceil2','Floor','Abs'}
_PURE_PATTERN=re.compile(r'(?:Constant(?:Pixel|Vertex|Float|Bool)[234]?|(?:Multiply|Add|Subtract|Divide|Max|Min|OneMinus|Negate|Saturate|Lerp)[234]?|(?:MultiplyConst|AddConst)[234]?|Dummy\w*|Connection\w*)$')


def _key(ref):return ref['type'],ref.get('index',0)
def _stage(dst):return dst.get('stage','VertexInit' if dst['type'].startswith('OutputVertex') else 'PreLighting')


def _written_lanes(link,channel):
    """Match assign's scalar broadcast; unknown widths remain conservative."""
    swizzle=link['dst'].get('swizzle')
    if swizzle:
        groups=('xr','yg','zb','wa')
        return {next(i for i,g in enumerate(groups) if c in g) for c in swizzle}
    if WIDTHS[channel]==1:return {0}
    source=link['src'];kind=source['type']
    source_lanes=source.get('swizzle') or (source.get('variable') if source.get('variable') in ('r','g','b','a','rgb','rgba','xy','xyz','xyzw') else None)
    scalar=kind in ('Time','StartTime','One','Zero','Half','If','ConstantVertex','ConstantPixel','ConstantFloat','ConstantBool') or re.fullmatch(r'(?:Multiply|Add|Subtract|Divide|Max|Min|MultiplyConst|AddConst|OneMinus|Negate)',kind)
    width=len(source_lanes) if source_lanes else 4 if kind=='InputVertexPosition' else int(kind[-1]) if kind[-1:].isdigit() else 1 if scalar else 0
    if width==0:return None
    return set(range(WIDTHS[channel] if width==1 else min(width,WIDTHS[channel])))


def _live_roots(graph,needed):
    """Keep original write order while dropping fully covered earlier writes."""
    candidates=[l for l in graph.get('links',[]) if _CHANNELS.get(l['dst']['type']) in needed and _stage(l['dst'])=='VertexInit']
    covered={channel:set() for channel in needed}
    retained=[]
    for link in reversed(candidates):
        channel=_CHANNELS[link['dst']['type']]
        lanes=_written_lanes(link,channel)
        if set(range(WIDTHS[channel])).issubset(covered[channel]):continue
        if lanes is not None:
            if lanes.issubset(covered[channel]):continue
            covered[channel].update(lanes)
        retained.append(link)
    return list(reversed(retained))


@dataclass(frozen=True)
class StaticVertexFade:
    document: dict
    graphs: dict
    fingerprint: str

    @property
    def attribute_name(self):return '.poe_fx_vertex_fade_'+self.fingerprint[:24]

    def evaluate(self,position):
        if len(position)!=3 or any(not math.isfinite(float(x)) for x in position):
            raise UnsupportedGraph('Static vertex fade requires finite native bind positions')
        try:program=Program(self.document,self.graphs,NumericBackend({'vertex_position':(*position,1.)})).run(stages=('VertexInit',))
        except ArithmeticError as exc:raise UnsupportedGraph('Static vertex fade arithmetic is not finite') from exc
        result=program.state['vertex_fade'][0]
        if not math.isfinite(result):raise UnsupportedGraph('Static vertex fade produced a non-finite value')
        return result

    def payload(self):return dict(document=self.document,graphs=self.graphs,fingerprint=self.fingerprint)

    def report(self):
        return dict(attribute=self.attribute_name,fingerprint=self.fingerprint,stage='VertexInit',
                    interpolation='POINT vertex attribute',graphs=len(self.graphs),
                    nodes=sum(len(g['nodes']) for g in self.graphs.values()))


def static_vertex_fade(document,graphs):
    """Extract a live final fade expression using backward instance dataflow.

    Call only when a pixel FromVertexFade is actually consumed. Unrelated
    position writes and dead fade expressions are excluded, including writes
    replaced by a later complete write. Dynamic inputs in the retained closure
    are errors; no renderer defaults are substituted for them.
    """
    instances=[];has_output=False
    for instance in document.get('graphinstances',[]):
        ref=instance['parent'].replace(chr(92),'/').lower();graph=graphs.get(ref)
        if graph is None:raise UnsupportedGraph(f'Missing graph {ref}')
        for link in graph.get('links',[]):
            if link['dst']['type']=='OutputVertexFade':
                has_output=True
                if _stage(link['dst'])!='VertexInit':
                    raise UnsupportedGraph('Static vertex fade supports OutputVertexFade only in VertexInit')
        instances.append((instance,ref,graph))
    if not has_output:return None
    needed={'vertex_fade'};selected=[]
    for index in range(len(instances)-1,-1,-1):
        instance,source_ref,graph=instances[index]
        roots=_live_roots(graph,needed)
        if not roots:continue
        before=set(needed)
        for channel in set(_CHANNELS[l['dst']['type']] for l in roots):
            lanes=set()
            for link in roots:
                if _CHANNELS[link['dst']['type']]!=channel:continue
                written=_written_lanes(link,channel)
                if written is not None:lanes.update(written)
            if set(range(WIDTHS[channel])).issubset(lanes):before.discard(channel)
        retained=[];keys=set();visiting=set()
        def visit(ref):
            kind=ref['type'];key=_key(ref)
            if ref.get('stage','VertexInit')!='VertexInit':
                raise UnsupportedGraph(f'Static vertex fade cannot read {kind} from {ref["stage"]}')
            if kind in INPUTS:
                channel=INPUTS[kind]
                if kind!='InputVertexPosition':
                    raise UnsupportedGraph(f'Static vertex fade has unsupported semantic dependency {kind}')
                before.add(channel);keys.add(key);return
            if kind not in _PURE and not _PURE_PATTERN.fullmatch(kind):
                raise UnsupportedGraph(f'Static vertex fade has dynamic or unsupported dependency {kind}')
            if key in visiting:raise UnsupportedGraph(f'Graph cycle at {kind}#{key[1]}')
            if key in keys:return
            visiting.add(key);keys.add(key)
            for link in graph.get('links',[]):
                if _key(link['dst'])==key and link['dst'].get('stage','VertexInit')=='VertexInit':
                    retained.append(link);visit(link['src'])
            visiting.remove(key)
        for link in roots:retained.append(link);visit(link['src']);keys.add(_key(link['dst']))
        # Preserve original wire ordering for source swizzle overwrites.
        links=[dict(l,dst=dict(l['dst'],stage='VertexInit'))
               if l['dst']['type']=='OutputVertexFade' else l
               for l in graph.get('links',[]) if any(l is r for r in retained)]
        # This projection has already proved every live input is an immutable
        # VertexInit bind value. Lower only its fade writer into that stage:
        # native inference places an unanchored constant at VertexOutput_Pass,
        # which is deliberately outside this CPU bake's execution interval.
        # Copy endpoints so the source graph retains its native scheduling.
        nodes=[{k:v for k,v in n.items() if k in ('type','index','stage','parameters','custom_parameter')} for n in graph.get('nodes',[]) if _key(n) in keys]
        params={n.get('custom_parameter') for n in nodes if n.get('custom_parameter')}
        projected_instance=dict(parent=f'.poe_static_vertex_fade/{index}',
                                custom_parameters=[p for p in instance.get('custom_parameters',[]) if p['name'] in params])
        selected.append((projected_instance,dict(nodes=nodes,links=links)))
        needed=before
    projected_document={'graphinstances':[i for i,g in reversed(selected)]}
    projected_graphs={i['parent']:g for i,g in reversed(selected)}
    try:encoded=json.dumps(dict(document=projected_document,graphs=projected_graphs),sort_keys=True,separators=(',',':'),allow_nan=False)
    except ValueError as exc:raise UnsupportedGraph('Static vertex fade parameters must be finite') from exc
    return StaticVertexFade(projected_document,projected_graphs,hashlib.sha256(encoded.encode('utf-8')).hexdigest())


def restore_static_vertex_fade(payload):
    plan=StaticVertexFade(payload['document'],payload['graphs'],payload['fingerprint'])
    encoded=json.dumps(dict(document=plan.document,graphs=plan.graphs),sort_keys=True,separators=(',',':'),allow_nan=False)
    if hashlib.sha256(encoded.encode('utf-8')).hexdigest()!=plan.fingerprint:
        raise UnsupportedGraph('Static vertex fade plan fingerprint does not match its expression')
    return plan


def bake_vertex_fade(meshes,plan):
    """Bake per-material POINT attributes, including shared multi-material meshes."""
    if plan is None:return 0
    seen=set();prepared=[]
    for mesh in meshes:
        if hasattr(mesh,'type') and mesh.type=='MESH':mesh=mesh.data
        if mesh in seen:continue
        seen.add(mesh)
        position=mesh.attributes.get('.poe_fx_bind_position')
        if position is None or position.domain!='POINT' or position.data_type!='FLOAT_VECTOR':
            raise UnsupportedGraph('Static vertex fade requires the native POINT bind-position attribute')
        previous_metadata=mesh.get('poe_static_vertex_fades')
        metadata=json.loads(previous_metadata or '{}')
        attribute=mesh.attributes.get(plan.attribute_name)
        if attribute is not None and (attribute.domain!='POINT' or attribute.data_type!='FLOAT' or metadata.get(plan.attribute_name)!=plan.fingerprint):
            raise UnsupportedGraph('Static vertex fade attribute conflicts with a different expression or existing mesh attribute')
        values=[plan.evaluate(tuple(v.vector)) for v in position.data]
        metadata[plan.attribute_name]=plan.fingerprint
        previous_values=[item.value for item in attribute.data] if attribute is not None else None
        prepared.append((mesh,attribute,values,json.dumps(metadata,sort_keys=True),
                         previous_metadata,previous_values))
    # Validate and evaluate the entire target set before writing any mesh.
    applied=[]
    try:
        for mesh,attribute,values,metadata,old_metadata,old_values in prepared:
            attribute=attribute if attribute is not None else mesh.attributes.new(plan.attribute_name,'FLOAT','POINT')
            applied.append((mesh,attribute,old_metadata,old_values))
            attribute.data.foreach_set('value',values)
            mesh['poe_static_vertex_fades']=metadata
    except BaseException:
        for mesh,attribute,old_metadata,old_values in reversed(applied):
            if old_values is None:mesh.attributes.remove(attribute)
            else:attribute.data.foreach_set('value',old_values)
            if old_metadata is None:
                if 'poe_static_vertex_fades' in mesh:del mesh['poe_static_vertex_fades']
            else:mesh['poe_static_vertex_fades']=old_metadata
        raise
    return len(prepared)


def bake_material_varyings(meshes,material):
    payload=material.get('poe_static_vertex_fade')
    return bake_vertex_fade(meshes,restore_static_vertex_fade(json.loads(payload))) if payload else 0
