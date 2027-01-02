"""Typed execution of local effect graphs, shared by numeric and Blender backends.

Values are tuples of scalar lanes. Alpha is a real fourth lane, never an alias
for whichever texture happened to be sampled last. Graph instances execute in
shader stage order, with immutable inputs for each instance and stage.
"""
from __future__ import annotations

import math
import re

VERTEX_STAGES = ('VertexInit', 'Animation', 'LocalTransform', 'LocalTransform_Calc',
                 'LocalTransform_Final', 'WorldTransform_Init', 'WorldTransform',
                 'WorldTransform_Calc', 'WorldTransform_Final', 'ProjectionTransform_Init',
                 'ProjectionTransform', 'ProjectionTransform_Calc', 'ProjectionTransform_Final',
                 'VertexOutput', 'VertexOutput_Calc', 'VertexOutput_Final', 'VertexOutput_Pass')
STAGES = (*VERTEX_STAGES, 'UVSetup', 'UVSetup_Final',
          'Texturing_Init', 'Texturing', 'Texturing_Calc', 'Texturing_Final',
          'PreLighting', 'Lighting_Calc', 'PixelOutput_Calc')
SINKS = {'VertexUV': 'vertex_uv', 'UV': 'uv', 'VertexColor': 'vertex_color',
         'AlbedoColor': 'albedo', 'EmissiveColor': 'emissive', 'SpecularColor': 'specular',
         'SpecularPower': 'specular_power', 'Glossiness': 'glossiness',
         'VertexPosition': 'vertex_position', 'OutputVertexLocalPosition': 'local_position',
         'OutputVertexFade': 'vertex_fade', 'VertexNormal': 'vertex_normal',
         'WorldPos': 'world_position', 'WorldNormal': 'world_normal',
         'IndirectColor': 'indirect', 'TbnNormal': 'tbn_normal'}
INPUTS = {'InputVertexUV': 'vertex_uv', 'InputUV': 'uv', 'InputVertexColor': 'vertex_color',
          'FromVertexColor': 'vertex_color', 'InputAlbedoColor': 'albedo',
          'InputEmissiveColor': 'emissive', 'InputSpecularColor': 'specular',
          'InputSpecularPower': 'specular_power', 'InputGlossiness': 'glossiness',
          'InputVertexPosition': 'vertex_position', 'FromVertexLocalPosition': 'local_position',
          'InputVertexNormal': 'vertex_normal', 'InputWorldPos': 'world_position',
          'InputWorldNormal': 'world_normal', 'FromVertexFade': 'vertex_fade',
          'InputIndirectColor': 'indirect', 'InputTbnNormal': 'tbn_normal'}
WIDTHS = dict(uv=2, vertex_uv=2, vertex_color=4, albedo=4, emissive=3, specular=3,
              specular_power=1, glossiness=1, vertex_position=4, local_position=3,
              vertex_fade=1, vertex_normal=3, world_position=3, world_normal=3, indirect=4, tbn_normal=3)
LANES = {c: i for i, group in enumerate(('xr', 'yg', 'zb', 'wa')) for c in group}


class UnsupportedGraph(ValueError):
    """A reachable operation has no implemented semantics; do not pass it through."""


_FADE_VERTEX_INPUT_STAGES = {'InputVertexUV':'LocalTransform',
                             'InputVertexPosition':'WorldTransform',
                             'InputVertexNormal':'WorldTransform',
                             'InputVertexColor':'WorldTransform'}
_FADE_STAGE_NODES = {'One','Zero','Half','If','Power','SmoothStep','Clamp','FitRange',
                     'FitRangeFromInput','Luminance','DotProduct3','Length3','Normalize3',
                     'Sine','Cosine','Ceil','Ceil2','Floor','Abs','Time','StartTime',
                     'RandomSeed','CameraPos','ModelOrigin','ModelTransform','Noise31',
                     'InputTexture','SampleTextureLod','SampleInputTextureLod'}
_FADE_STAGE_PATTERN = re.compile(
    r'(?:Constant(?:Vertex(?:Bool|[234])?|Float[234]?|Bool)|'
    r'(?:Multiply|Add|Subtract|Divide|Max|Min|OneMinus|Negate|Saturate|Lerp)[234]?|'
    r'(?:MultiplyConst|AddConst)[234]?|Dummy[234]?|Connection[234]?)$')


def output_vertex_fade_stage(graph, dst=None):
    """Resolve this vertex-only fragment's stage without modifying its graph.

    Native 141107B40/14111D420 infer the latest known incoming-node stage;
    141107A20 restricts shader usage, and an unanchored vertex node falls
    back to stage 16 (VertexOutput_Pass). Only the proven vertex-compatible
    closure is accepted here. Other sinks retain their existing defaults.
    """
    dst = dst or {'type':'OutputVertexFade','index':0}
    if dst['type'] != 'OutputVertexFade':
        raise UnsupportedGraph('Vertex fade stage resolution requires OutputVertexFade')
    order = {stage:i for i,stage in enumerate(VERTEX_STAGES)}
    def rank(stage, kind):
        if stage not in order:
            raise UnsupportedGraph(f'OutputVertexFade has unsupported vertex stage {stage} on {kind}')
        return order[stage]
    into, keyed = {}, {}
    for link in graph.get('links',[]):
        target = link['dst']
        into.setdefault((target['type'],target.get('index',0),target.get('stage')),[]).append(link)
        keyed.setdefault((target['type'],target.get('index',0)),[]).append(link)
    cache, visiting, explicit_nodes = {}, set(), set()
    def visit(source):
        kind = source['type']
        stage = source.get('stage')
        key = kind, source.get('index',0), stage
        if key in cache:
            return cache[key]
        if key in visiting:
            raise UnsupportedGraph(f'Graph cycle at {kind}#{key[1]}')
        if kind in INPUTS:
            default = _FADE_VERTEX_INPUT_STAGES.get(kind)
            if default is None:
                raise UnsupportedGraph(f'OutputVertexFade has unsupported vertex dependency {kind}')
            result = rank(stage or default,kind)
        else:
            if kind not in _FADE_STAGE_NODES and not _FADE_STAGE_PATTERN.fullmatch(kind):
                raise UnsupportedGraph(f'OutputVertexFade has unsupported vertex dependency {kind}')
            visiting.add(key)
            incoming = into.get(key,[])
            if stage is None:
                if any(link['dst'].get('stage') is not None for link in keyed.get(key[:2],[])):
                    raise UnsupportedGraph(f'OutputVertexFade has ambiguous arithmetic stage on {kind}')
            else:
                # Match feed(): unqualified wires also feed a node evaluated
                # at an explicit stage. They must not hide pixel dependencies.
                incoming = [*incoming,*into.get((*key[:2],None),[])]
            dependencies = [visit(link['src']) for link in incoming]
            visiting.remove(key)
            if stage is not None:
                result = rank(stage,kind)
                explicit_nodes.add((kind,stage))
                if any(item is not None and item>result for item in dependencies):
                    raise UnsupportedGraph(f'OutputVertexFade reads a future vertex dependency on {kind}')
            else:
                result = max((item for item in dependencies if item is not None),default=None)
        cache[key] = result
        return result
    key = dst['type'], dst.get('index',0), dst.get('stage')
    dependencies = [visit(link['src']) for link in into.get(key,[])]
    latest = max((item for item in dependencies if item is not None),default=None)
    if dst.get('stage') is not None:
        resolved = rank(dst['stage'],dst['type'])
        if latest is not None and latest>resolved:
            raise UnsupportedGraph('OutputVertexFade reads a future vertex dependency')
    else:
        resolved = len(VERTEX_STAGES)-1 if latest is None else latest
    for kind,stage in explicit_nodes:
        if rank(stage,kind) != resolved:
            raise UnsupportedGraph(f'OutputVertexFade cross-stage arithmetic dependency {kind} is not implemented')
    return VERTEX_STAGES[resolved]


def value(raw):
    if raw is None:
        return (0.,)
    if isinstance(raw, (tuple, list)):
        return tuple(float(x) for x in raw)
    return (float(raw),)


def widen(v, width):
    if len(v) == 1:
        return v * width
    if len(v) < width:
        raise UnsupportedGraph(f'Cannot broadcast {len(v)} lanes to {width}')
    return tuple(v[:width])


def swizzle(v, lanes):
    if not lanes:
        return v
    indices = [LANES[c] for c in lanes]
    if len(v) == 1:
        return v * len(indices)
    if max(indices) >= len(v):
        raise UnsupportedGraph(f'Swizzle .{lanes} reads past {len(v)} lanes')
    return tuple(v[i] for i in indices)


def assign(base, incoming, lanes=None):
    """Merge a wire into its named destination lanes, preserving unwritten lanes."""
    result = list(base)
    indices = [LANES[c] for c in lanes] if lanes else list(range(min(len(base), max(len(incoming), 1))))
    if len(incoming) == 1 and not lanes:
        indices = list(range(len(base)))
    incoming = widen(incoming, len(indices))
    if indices and max(indices) >= len(base):
        raise UnsupportedGraph('Destination swizzle exceeds declared width')
    for index, lane in zip(indices, incoming):
        result[index] = lane
    return tuple(result)


class NumericBackend:
    def __init__(self, inputs=None, sampler=None, *, terrain_plane=None):
        self.inputs = inputs or {}
        self.sampler = sampler
        if terrain_plane is not None and (type(terrain_plane) not in (int,float)
                                          or not math.isfinite(terrain_plane)):
            raise ValueError('Terrain plane native height must be finite')
        self.terrain_plane=terrain_plane

    def terrain_height(self, planar_position, mip_level):
        if self.terrain_plane is None:
            raise UnsupportedGraph('TerrainHeightMapSlopeFade requires an explicit terrain source; source heightmap is not imported')
        return float(self.terrain_plane),(0.,0.)

    def contact_depth(self, world_position):
        if self.terrain_plane is None:
            raise UnsupportedGraph('MaskedContactFade requires explicit plane depth; source scene depth is not imported')
        return float(self.terrain_plane)

    def depth_distance(self,world_position):
        if self.terrain_plane is None:
            raise UnsupportedGraph('DepthDistance requires explicit plane depth; source scene depth is not imported')
        view=self.input('ViewDirection',(0.,0.,-1.))
        return self.math('DIVIDE',self.math('SUBTRACT',world_position[2],float(self.terrain_plane)),view[2])

    def input(self, name, default):
        return value(self.inputs.get(name, default))

    def read_vertex_fade(self, current, *, stage, source_stage):
        return current

    def sample(self, parameters, uv, lod=None):
        if not parameters.get('path'):
            raise UnsupportedGraph('Texture parameter has no path; source renderer default texture is not established')
        if self.sampler is None:
            raise UnsupportedGraph('Texture sampler is required')
        return tuple(self.sampler(parameters, uv, lod))

    def custom(self, kind, inputs, parameters):
        raise UnsupportedGraph(f'Unsupported graph node {kind}')

    def select(self, condition, a, b):
        return b if condition else a

    def local_displacement_to_world(self, displacement):
        """Apply an identity linear transform plus the homogeneous translation delta."""
        origin=self.input('ModelOrigin',(0.,0.,0.))
        weight=displacement[3] if len(displacement)>3 else 0.
        return tuple(self.math('ADD',delta,self.math('MULTIPLY',translation,weight))
                     for delta,translation in zip(displacement[:3],origin))

    def world_position_after_local_transform(self, world_position, displacement):
        """Keep the local state when no separate transformed-world input exists."""
        if 'skinned_position' not in self.inputs:
            return None
        offset=self.local_displacement_to_world(displacement)
        xyz=tuple(self.math('ADD',value,delta) for value,delta in zip(world_position[:3],offset))
        weight=self.math('ADD',world_position[3],displacement[3])
        return (*xyz,weight)

    def math(self, op, *a):
        if op == 'ADD': return a[0] + a[1]
        if op == 'SUBTRACT': return a[0] - a[1]
        if op == 'MULTIPLY': return a[0] * a[1]
        if op == 'DIVIDE': return a[0] / a[1] if a[1] else 0.
        if op == 'MINIMUM': return min(a)
        if op == 'MAXIMUM': return max(a)
        if op == 'POWER': return max(a[0], 0.) ** a[1] if a[0] or a[1] >= 0 else 0.
        if op == 'SQRT': return math.sqrt(max(0., a[0]))
        if op == 'ABSOLUTE': return abs(a[0])
        if op == 'SINE': return math.sin(a[0])
        if op == 'COSINE': return math.cos(a[0])
        if op == 'FLOOR': return math.floor(a[0])
        if op == 'CEIL': return math.ceil(a[0])
        if op == 'GREATER_THAN': return float(a[0] > a[1])
        if op == 'LESS_THAN': return float(a[0] < a[1])
        raise UnsupportedGraph(f'Unsupported scalar operation {op}')


class Program:
    def __init__(self, material, graphs, backend):
        self.backend = backend
        self.graphs = graphs
        self.instances = []
        for instance in material.get('graphinstances', []):
            ref = instance['parent'].replace(chr(92), '/').lower()
            doc = graphs.get(ref)
            if doc is None:
                raise UnsupportedGraph(f'Missing graph {ref}')
            params = {p['name']: p.get('parameters', []) for p in instance.get('custom_parameters', [])}
            self.instances.append((ref, doc, params))
        self.state = self.initial_state()
        self.snapshots = {}
        self.trace = []
        self.flags = dict(material.get('defaultgraph') or {})
        self.used_nodes = set()
        self.pre_world_position_output = False
        self.elided_writes = []
        self.fragment_keep=(1.,)
        self.has_fragment_discard=False
        self.diffuse_contributions=[]

    def initial_state(self):
        inputs = self.backend.input
        state = {k: inputs(k, (0.,) * n) for k, n in WIDTHS.items()}
        for key in ('vertex_uv', 'uv'): state[key] = inputs(key, (0., 0.))
        for key in ('vertex_color', 'albedo'): state[key] = inputs(key, (1., 1., 1., 1.))
        state['vertex_fade'] = inputs('vertex_fade', (0.,))
        state['vertex_position'] = inputs('vertex_position', (0., 0., 0., 1.))
        state['vertex_normal'] = inputs('vertex_normal', (0., 0., 1.))
        state['world_normal'] = inputs('world_normal', (0., 0., 1.))
        state['tbn_normal'] = inputs('tbn_normal', (0.,0.,1.))
        state['indirect'] = inputs('indirect', (0.,0.,0.,1.))
        # InitEmission starts native diffuse at zero. This stores graph-added
        # light only, independently of albedo and the backend's scene lighting.
        state['diffuse'] = (0.,0.,0.)
        return state

    def op(self, operation, *operands, width=None):
        width = width or max(map(len, operands))
        operands = [widen(v, width) for v in operands]
        return tuple(self.backend.math(operation, *(v[i] for v in operands)) for i in range(width))

    def clamp(self, v, low=(0.,), high=(1.,)):
        return self.op('MINIMUM', self.op('MAXIMUM', v, low), high)

    def lerp(self, a, b, factor):
        return self.op('ADD', a, self.op('MULTIPLY', self.op('SUBTRACT', b, a), factor))

    def smooth(self, v, center, curve):
        # Effect editor SmoothStep is the symmetric power curve used by its
        # runtime, rather than the unrelated edge0/edge1 GLSL smoothstep.
        power = self.clamp(self.op('SUBTRACT', self.op('DIVIDE', (2.,), self.op('MAXIMUM', (1e-3,), self.op('SUBTRACT', (1.,), curve))), (1.,)), (-1e5,), (1e5,))
        upper_base = self.op('SUBTRACT', (1.,), center)
        upper = self.clamp(self.op('DIVIDE', self.op('SUBTRACT', (1.,), self.op('MAXIMUM', center, v)), upper_base))
        lower = self.clamp(self.op('DIVIDE', self.op('MINIMUM', center, v), center))
        # Divide before raising to a power. Factoring this into separately
        # enormous/small powers creates inf*0 at the source's high steepness.
        negative = self.op('MULTIPLY', self.op('POWER', upper, power), upper_base)
        positive = self.op('MULTIPLY', self.op('POWER', lower, power), center)
        return self.op('ADD', self.op('SUBTRACT', self.op('SUBTRACT', (1.,), center), negative), positive)

    def parameters(self, kind, index):
        node = self.nodes.get((kind, index), {})
        name = node.get('custom_parameter')
        return self.params[name] if name in self.params else node.get('parameters', [])

    def noise31(self, position):
        """Source vnoise31: smooth interpolation of hash33's first lane."""
        position=widen(position,3)
        cell=self.op('FLOOR',position)
        fraction=self.op('SUBTRACT',position,cell)
        weight=self.op('MULTIPLY',self.op('MULTIPLY',fraction,fraction),
                       self.op('SUBTRACT',(3.,),self.op('MULTIPLY',(2.,),fraction)))
        def hashed(offset):
            scaled=self.op('MULTIPLY',self.op('ADD',cell,offset,width=3),(.1031,.1030,.0973),width=3)
            p=self.op('SUBTRACT',scaled,self.op('FLOOR',scaled))
            products=self.op('MULTIPLY',p,self.op('ADD',(p[1],p[0],p[2]),(19.19,)),width=3)
            dot=self.backend.math('ADD',self.backend.math('ADD',products[0],products[1]),products[2])
            p=self.op('ADD',p,(dot,),width=3)
            first=self.backend.math('MULTIPLY',self.backend.math('ADD',p[0],p[1]),p[2])
            return (self.backend.math('SUBTRACT',first,self.backend.math('FLOOR',first)),)
        levels=[]
        for z in (0.,1.):
            rows=[self.lerp(hashed((0.,y,z)),hashed((1.,y,z)),(weight[0],)) for y in (0.,1.)]
            levels.append(self.lerp(rows[0],rows[1],(weight[1],)))
        return self.lerp(levels[0],levels[1],(weight[2],))

    def parameter(self, kind, index, i=0):
        params = self.parameters(kind, index)
        return params[i] if i < len(params) else {}

    def feed(self, key, variable, width=1, default=None):
        base = (0.,) * width if default is None else widen(default, width)
        links = [l for l in self.into.get(key, []) if l['dst'].get('variable') == variable
                 and l['dst'].get('stage', self.stage) == self.stage]
        for link in links:
            incoming = self.socket(link['src'])
            # An unqualified input wire determines its natural width.
            if not link['dst'].get('swizzle') and len(links) == 1:
                return incoming
            base = assign(base, incoming, link['dst'].get('swizzle'))
        return base

    def socket(self, ref):
        kind, index = ref['type'], ref.get('index', 0)
        source_stage = ref.get('stage', self.stage)
        key = kind, index, source_stage
        if key in self.visiting:
            raise UnsupportedGraph(f'Graph cycle at {kind}#{index}')
        if key not in self.cache:
            self.visiting.add(key)
            try:
                if kind in INPUTS:
                    snapshot = self.snapshots.get((self.instance, source_stage), self.before)
                    self.cache[key] = snapshot[INPUTS[kind]]
                    if kind=='FromVertexFade':
                        self.cache[key]=self.backend.read_vertex_fade(self.cache[key],stage=self.stage,source_stage=source_stage)
                else:
                    self.used_nodes.add(kind)
                    self.cache[key] = self.build(kind, index)
            finally:
                self.visiting.remove(key)
        v = self.cache[key]
        variable = ref.get('variable', '')
        if isinstance(v,dict):
            if variable in ('','output') and kind in ('ModelOrigin','LookUpTexture'):
                variable='model_origin' if kind=='ModelOrigin' else 'rgb'
            if kind=='LookUpTexture' and variable=='a':
                raise UnsupportedGraph("LookUpTexture output 'a' is not assigned by the source fragment")
            if variable not in v:raise UnsupportedGraph(f'Unknown {kind} output {variable!r}')
            v=v[variable]
        elif variable in ('r', 'g', 'b', 'a', 'rgb', 'rgba', 'xy', 'xyz', 'xyzw'):
            v = swizzle(v, variable)
        return swizzle(v, ref.get('swizzle'))

    def build(self, kind, index):
        key = kind, index
        get = lambda name, width=1, default=None: self.feed(key, name, width, default)
        raw = lambda i=0: self.parameter(kind, index, i).get('value')
        def parameter(i, default):
            parameters = self.parameters(kind, index)
            # Serialized empty parameter objects encode zero, just as they do
            # for constants and the other uniform-backed source nodes. Only
            # an absent list entry may use the existing preview default.
            return value(parameters[i].get('value')) if i < len(parameters) else value(default)
        if kind.startswith(('ConstantPixel', 'ConstantVertex', 'ConstantFloat', 'ConstantBool')):
            width = int(kind[-1]) if kind[-1].isdigit() else 1
            return widen(value(raw()), width)
        if kind in ('One', 'Zero', 'Half'): return ({'One':1., 'Zero':0., 'Half':.5}[kind],)
        if kind=='AddAmbientLighting':
            if self.stage!='Lighting_Calc':
                raise UnsupportedGraph(f'AddAmbientLighting requires Lighting_Calc; got {self.stage}')
            albedo=widen(get('in_albedo',4),4)
            ambient=widen(parameter(0,(0.,0.,0.,0.)),4)
            # legacy AddAmbientLighting mutates EmissionData.diffuse; its
            # output is the unchanged albedo, including its alpha.
            self.state['diffuse']=self.op('ADD',self.state['diffuse'],
                self.op('MULTIPLY',ambient[:3],albedo[:3],width=3),width=3)
            self.diffuse_contributions.append(dict(stage=self.stage,graph=self.instances[self.instance][0],
                                                   instance=self.instance,nodeIndex=index))
            return albedo
        if kind=='ModelOrigin':
            return dict(model_origin=self.backend.input('ModelOrigin',(0.,0.,0.)),
                        scale=self.backend.input('ModelScale',(1.,)))
        if kind in ('Time', 'StartTime', 'RandomSeed', 'CameraPos', 'FromVertexVariance'):
            return self.backend.input(kind, (0., 0., 0.) if kind=='CameraPos' else (0.,))
        if kind.startswith(('Dummy', 'Connection')): return get('in_value')
        binary = {'Multiply':'MULTIPLY', 'Add':'ADD', 'Subtract':'SUBTRACT', 'Divide':'DIVIDE',
                  'Max':'MAXIMUM', 'Min':'MINIMUM'}
        for prefix, operation in binary.items():
            if re.fullmatch(prefix + r'[234]?', kind):
                width = int(kind[-1]) if kind[-1].isdigit() else 1
                return self.op(operation, get('a', width), get('b', width), width=width)
        if kind.startswith(('MultiplyConst', 'AddConst')):
            width = int(kind[-1]) if kind[-1].isdigit() else 1
            return self.op('MULTIPLY' if kind.startswith('Multiply') else 'ADD', get('a', width), value(raw()), width=width)
        if kind.startswith(('OneMinus', 'Negate')):
            width = int(kind[-1]) if kind[-1].isdigit() else 1
            return self.op('SUBTRACT', (1.,) if kind.startswith('OneMinus') else (0.,), get('input', width), width=width)
        if kind.startswith('Saturate'): return self.clamp(get('input'))
        if kind.startswith('Lerp'): return self.lerp(get('a'), get('b'), get('alpha'))
        if kind == 'If':
            a, b = get('a'), get('b')
            greater = self.op('GREATER_THAN', a, b, width=1)
            lesser = self.op('LESS_THAN', a, b, width=1)
            # Source If uses exact comparisons, with a distinct equality arm.
            fallback = self.backend.select(lesser[0], get('equals')[0], get('lesser')[0])
            return (self.backend.select(greater[0], fallback, get('greater')[0]),)
        if kind in ('RemapHue', 'RemapHueInput'):
            if kind == 'RemapHue':
                hue, saturation, brightness = (parameter(0, 0.), parameter(1, .5), parameter(2, .5))
            else:
                hue, saturation, brightness = get('hue'), get('saturation'), get('brightness')
            color = widen(get('color_map', 3), 3)
            # utilitynodes RemapHueHelper: retain its constants, ordering and
            # unbounded RGB output. Saturation/brightness are centered at .5.
            angle = self.backend.math('MULTIPLY', self.backend.math('DIVIDE', hue[0], 180.), 3.1425)
            cosine, sine = self.backend.math('COSINE', angle), self.backend.math('SINE', angle)
            k = .57735
            cross = tuple(self.backend.math('MULTIPLY', k, self.backend.math('SUBTRACT', x, y))
                          for x, y in ((color[2], color[1]), (color[0], color[2]), (color[1], color[0])))
            dot = self.backend.math('ADD', self.backend.math('ADD',
                self.backend.math('MULTIPLY', k, color[0]),
                self.backend.math('MULTIPLY', k, color[1])), self.backend.math('MULTIPLY', k, color[2]))
            axis = self.backend.math('MULTIPLY', self.backend.math('MULTIPLY', k, dot),
                                     self.backend.math('SUBTRACT', 1., cosine))
            rotated = self.op('ADD', self.op('ADD', self.op('MULTIPLY', color, (cosine,), width=3),
                                            self.op('MULTIPLY', cross, (sine,), width=3)), (axis,), width=3)
            bright = self.op('ADD', rotated, self.op('SUBTRACT',
                self.op('MULTIPLY', brightness, (2.,)), (1.,)), width=3)
            weighted = self.op('MULTIPLY', bright, (.299, .587, .114), width=3)
            intensity = (self.backend.math('ADD', self.backend.math('ADD', weighted[0], weighted[1]), weighted[2]),)
            return self.lerp(intensity, bright, self.op('MULTIPLY', saturation, (2.,)))
        if kind == 'Power': return self.op('POWER', get('base'), get('exp'))
        if kind == 'Noise31': return self.noise31(get('pos',3))
        if kind == 'SmoothStep': return self.smooth(get('in_value'), get('center'), get('steepness'))
        if kind == 'Clamp': return self.clamp(get('input'), get('iMin'), get('iMax'))
        if kind in ('Muddle', 'MuddleInput'):
            uv = get('in_uv', 2)
            if kind == 'Muddle':
                uv_scale, frequency, intensity = parameter(0, (2., 2.)), parameter(1, 30.), parameter(2, .1)
            else:
                uv_scale, frequency, intensity = get('uv_scale', 2), get('freq'), get('intensity')
            time = self.backend.input('Time', (0.,))
            phase = self.op('ADD', self.op('MULTIPLY', uv, frequency, width=2),
                            self.op('MULTIPLY', uv_scale, time, width=2), width=2)
            oscillation = (self.backend.math('SINE', phase[0]), self.backend.math('COSINE', phase[1]))
            denominator = self.op('MAXIMUM', (1e-7,), frequency)
            amplitude = self.op('DIVIDE', intensity, denominator)
            return self.op('ADD', uv, self.op('MULTIPLY', oscillation, amplitude, width=2), width=2)
        if kind == 'LookUpTexture':
            params=dict(self.parameter(kind,index))
            source_albedo=get('source_albedo',4)
            multiplier=parameter(2,1.)[0]
            scale=parameter(3,1.)[0]
            lookup_u=self.backend.math('ADD',self.backend.math('MULTIPLY',self.clamp((self.backend.math('MULTIPLY',source_albedo[3],scale),))[0],.95),.025)
            color=self.backend.sample(params,(lookup_u,0.),lod=-.5)
            rgba=(*self.op('MULTIPLY',color[:3],(multiplier,),width=3),color[3])
            # The source declares float4 rgb and separately assigns r/g/b.
            # Its a output is declared but never assigned.
            return dict(rgb=rgba,r=rgba[:1],g=rgba[1:2],b=rgba[2:3])
        if kind == 'Muddle3':
            in_pos = get('in_pos', 3)
            normal = get('normal', 3)
            frequency, speed, intensity, align = (parameter(0, .5), parameter(1, 30.),
                                                   parameter(2, .1), parameter(3, .1))
            time = self.backend.input('Time', (0.,))
            angles = self.op('ADD', self.op('MULTIPLY', in_pos, frequency, width=3),
                             self.op('MULTIPLY', time, speed, width=3), width=3)
            sine = tuple(self.backend.math('SINE', lane) for lane in angles)
            sum_sine = (self.backend.math('ADD', self.backend.math('ADD', sine[0], sine[1]), sine[2]),)
            normal_offset = self.op('MULTIPLY', normal, sum_sine, width=3)
            offset = self.lerp(sine, normal_offset, align)
            return self.op('ADD', in_pos, self.op('MULTIPLY', offset, intensity, width=3), width=3)
        if kind in ('FitRange', 'FitRangeFromInput'):
            v = get('value')
            if kind == 'FitRange': low, high, out_low, out_high = [value(raw(i)) for i in range(4)]
            else: low, high, out_low, out_high = [get(n) for n in ('in_min', 'in_max', 'out_min', 'out_max')]
            divisor = self.op('SUBTRACT', high, low)
            nonzero = self.op('GREATER_THAN', self.op('ABSOLUTE', divisor), (0.,))
            divisor = self.lerp((1.,), divisor, nonzero)
            t = self.op('DIVIDE', self.op('SUBTRACT', v, low), divisor)
            return self.lerp(out_low, out_high, t)
        if kind in ('Luminance', 'DotProduct3', 'Length3', 'Normalize3'):
            a = get('vec' if kind == 'Length3' else ('a' if kind == 'DotProduct3' else 'input'), 3)
            b = (.299, .587, .114) if kind == 'Luminance' else (get('b', 3) if kind == 'DotProduct3' else a)
            terms = self.op('MULTIPLY', a, b, width=3)
            dot = (self.backend.math('ADD', self.backend.math('ADD', terms[0], terms[1]), terms[2]),)
            if kind in ('Luminance', 'DotProduct3'): return dot
            length = self.op('SQRT', dot)
            return self.op('DIVIDE', a, self.op('ADD', length, (1e-7,)), width=3) if kind == 'Normalize3' else length
        unary = {'Sine':'SINE', 'Cosine':'COSINE', 'Ceil':'CEIL', 'Ceil2':'CEIL', 'Floor':'FLOOR', 'Abs':'ABSOLUTE'}
        if kind in unary: return self.op(unary[kind], get('input'))
        if kind in ('SampleTexture', 'SampleTextureLod'):
            p = dict(self.parameter(kind, index))
            defaults = self.nodes.get(key, {}).get('parameters', [{}])
            p.setdefault('srgb', defaults[0].get('srgb', False) if defaults else False)
            return self.backend.sample(p, get('uv', 2), get('lod') if kind.endswith('Lod') else None)
        if kind=='InputTexture':return (dict(self.parameter(kind,index)),)
        if kind in ('SampleInputTextureLod','SampleInputTexture'):
            texture=get('in_texture')[0]
            if not isinstance(texture,dict):raise UnsupportedGraph('Expected a texture handle')
            return self.backend.sample(texture,get('uv',2),get('lod') if kind.endswith('Lod') else None)
        if kind=='OutCustomDepth':return (0.,)
        if kind=='MuddleTexFlipbook':
            params=self.parameters(kind,index)
            frames=params[5].get('value') if len(params)>5 else None
            if (type(frames) not in (int,float) or not math.isfinite(frames) or
                    frames<=0 or frames!=int(frames)):
                raise UnsupportedGraph('MuddleTexFlipbook requires an explicit positive integer frame count; '
                    'the source binding for an empty/zero integer parameter is not established')
            uv=get('in_uv',2);time=self.backend.input('Time',(0.,))
            phase=self.backend.math('MULTIPLY',uv[0],float(frames))
            phase=self.backend.math('SUBTRACT',phase,self.backend.math('FLOOR',phase))
            lookup=self.op('ADD',self.op('MULTIPLY',(phase,uv[1]),parameter(2,1.),width=2),
                           self.op('MULTIPLY',time,parameter(3,(0.,0.)),width=2),width=2)
            sample=self.backend.sample(self.parameter(kind,index),lookup)[:2]
            offset=self.op('DIVIDE',self.op('MULTIPLY',self.op('SUBTRACT',sample,(.5,)),
                                                      parameter(4,0.),width=2),(float(frames),),width=2)
            return self.op('ADD',uv,offset,width=2)
        if kind in ('MuddleTexFromInput','MuddleTex','MuddleTex2'):
            uv = get('in_uv',2);time = self.backend.input('Time',(0.,))
            params=self.parameters(kind,index)
            def p(i):return value(params[i].get('value')) if i<len(params) else (0.,)
            def layer(frequency,scroll,intensity,variance=(0.,)):
                lookup=self.op('ADD',self.op('ADD',self.op('MULTIPLY',uv,frequency,width=2),self.op('MULTIPLY',time,scroll,width=2)),variance,width=2)
                sample=self.backend.sample(self.parameter(kind,index),lookup)[:2]
                return self.op('MULTIPLY',self.op('SUBTRACT',sample,(.5,)),intensity,width=2)
            if kind=='MuddleTexFromInput':
                offset=layer(get('flow_frequency'),get('flow_scroll',2),get('flow_intensity'),get('flow_variance'))
            elif kind=='MuddleTex':offset=layer(p(2),p(3),p(4),get('variance'))
            else:
                a=widen(p(2),4);b=widen(p(3),4)
                offset=self.op('ADD',layer(a[:1],a[1:3],a[3:]),layer(b[:1],b[1:3],b[3:]),width=2)
            return self.op('ADD',uv,offset,width=2)
        if kind=='FresnelFactor':
            pos=get('world_pos',3);normal=get('world_normal',3)
            delta=self.op('SUBTRACT',self.backend.input('CameraPos',(0.,0.,0.)),pos,width=3)
            square=self.op('MULTIPLY',delta,delta,width=3)
            length=(self.backend.math('SQRT',self.backend.math('ADD',self.backend.math('ADD',square[0],square[1]),square[2])),)
            direction=self.op('DIVIDE',delta,self.op('MAXIMUM',length,(1e-12,)),width=3)
            terms=self.op('MULTIPLY',direction,normal,width=3)
            dot=(self.backend.math('ADD',self.backend.math('ADD',terms[0],terms[1]),terms[2]),)
            fresnel=self.op('POWER',self.clamp(self.op('SUBTRACT',(1.,),dot)),(5.,))
            zero=value(raw())
            return self.clamp(self.lerp(zero,(1.,),fresnel),(1e-5,),(1.-1e-5,))
        if kind=='RGBToTbn':return self.op('SUBTRACT',self.op('MULTIPLY',get('rgb_vec',3),(2.,)),(1.,),width=3)
        if kind in ('NormalTexToTbn','CombineTbnNormals'):
            if kind=='NormalTexToTbn':
                xy=self.op('MULTIPLY',self.op('SUBTRACT',self.op('MULTIPLY',(get('x')[0],get('y')[0]),(2.,)),(1.,)),value(raw()),width=2)
            else:
                xy=self.op('ADD',self.op('MULTIPLY',get('tbn_normal1',3)[:2],value(raw(0)),width=2),
                           self.op('MULTIPLY',get('tbn_normal2',3)[:2],value(raw(1)),width=2),width=2)
            length=self.backend.math('ADD',self.backend.math('MULTIPLY',xy[0],xy[0]),self.backend.math('MULTIPLY',xy[1],xy[1]))
            z=self.backend.math('SQRT',self.backend.math('MAXIMUM',self.backend.math('SUBTRACT',1.,length),0.))
            return (*xy,z)
        if kind=='ModelTransform':return self.backend.custom(kind,{'model_vec':get('model_vec',4)},self.parameters(kind,index))
        if kind=='TerrainHeightMapSlopeFade':
            mip=get('mip_level')[0]
            height,gradient=self.backend.terrain_height(get('planar_pos',2),mip)
            origin=self.backend.input('ModelOrigin',(0.,0.,0.))
            origin_height,_=self.backend.terrain_height(origin[:2],mip)
            squared=self.op('MULTIPLY',gradient,gradient,width=2)
            slope=(self.backend.math('SQRT',self.backend.math('ADD',*squared)),)
            slope_fade=self.op('DIVIDE',(1.,),self.op('ADD',(1.,),self.op('DIVIDE',
                slope,self.op('ADD',get('fade_angle'),(1e-7,)))))
            height_fade=self.op('DIVIDE',(1.,),self.op('ADD',(1.,),self.op('DIVIDE',
                self.op('ABSOLUTE',self.op('SUBTRACT',(height,),(origin_height,))),
                self.op('ADD',get('fade_height'),(1e-7,)))))
            return dict(world_height=(height,),fade=self.op('MULTIPLY',slope_fade,height_fade))
        if kind=='MaskedContactFade':
            albedo=widen(get('in_albedo',4),4);position=get('world_pos',3)
            bottom=self.backend.contact_depth(position)
            surface_dist=self.op('SUBTRACT',(bottom,),(position[2],))
            normal_z=self.op('ABSOLUTE',(get('world_normal',3)[2],))
            # The source's sampled mask_color_sample is unused. It does not
            # contribute to the result or its discard/depth test.
            params=self.parameters(kind,index)
            distance=value(params[2].get('value',0.)) if len(params)>2 else (10.,)
            angle=self.op('SUBTRACT',(1.,),self.op('POWER',
                self.clamp(self.op('SUBTRACT',(1.,),normal_z)),(.2,)))
            fade_dist=self.op('MULTIPLY',self.op('MULTIPLY',distance,(10.,)),angle)
            nonzero=self.op('GREATER_THAN',self.op('ABSOLUTE',fade_dist),(0.,))
            denominator=self.lerp((1.,),fade_dist,nonzero)
            faded=self.clamp(self.op('DIVIDE',surface_dist,denominator))
            # At zero fade distance use the positive-distance limit. Exactly
            # coplanar 0/0 is undefined in the source; this preview hides it.
            hard=self.op('GREATER_THAN',surface_dist,(0.,))
            ratio=self.lerp(hard,faded,nonzero)
            keep=self.op('SUBTRACT',(1.,),self.op('LESS_THAN',surface_dist,(0.,)))
            coplanar=self.op('SUBTRACT',(1.,),self.op('GREATER_THAN',self.op('ABSOLUTE',surface_dist),(0.,)))
            undefined=self.op('MULTIPLY',self.op('SUBTRACT',(1.,),nonzero),coplanar)
            keep=self.op('MULTIPLY',keep,self.op('SUBTRACT',(1.,),undefined))
            self.fragment_keep=self.op('MULTIPLY',self.fragment_keep,keep)
            self.has_fragment_discard=True
            return (*albedo[:3],self.op('MULTIPLY',self.op('MULTIPLY',albedo[3:],ratio),keep)[0])
        if kind in ('DepthDistance','GetDepthDistance'):
            distance=self.backend.depth_distance(get('world_pos',3))
            if kind=='DepthDistance':
                keep=self.op('SUBTRACT',(1.,),self.op('LESS_THAN',(distance,),(0.,)))
                self.fragment_keep=self.op('MULTIPLY',self.fragment_keep,keep)
                self.has_fragment_discard=True
            return (distance,)
        if kind.startswith('SelectFloat'):
            condition = self.op('GREATER_THAN', get('condition'), (0.,))
            return self.lerp(get('a'), get('b'), condition)
        return self.backend.custom(kind, {l['dst']['variable']:self.socket(l['src']) for l in self.into.get(key, [])}, self.parameters(kind,index))

    def overwritten_material_writes(self, stages):
        """Find writes replaced before any later instance can read them.

        Only explicit, complete destination lane coverage proves replacement.
        Trace input reads to their actual instance/stage snapshot, including
        snapshots read by later stages. Treat every connected node input as
        live, without guessing branch or lane dependencies.
        Geometry/UV channels have extra stage propagation and are excluded.
        """
        channels={'albedo','emissive','specular','specular_power','glossiness',
                  'indirect','tbn_normal'}
        pure_nodes={'SampleTexture','SampleTextureLod','InputTexture','SampleInputTexture',
                    'SampleInputTextureLod','One','Zero','Half','Time','StartTime','RandomSeed',
                    'CameraPos','ModelOrigin','FromVertexVariance'}
        def known_pure(kind):
            return (kind in INPUTS or kind in pure_nodes or
                    bool(re.fullmatch(r'(?:Constant(?:Pixel|Vertex|Float|Bool)[A-Za-z0-9]*|Dummy[234]?|Connection[234]?|(?:Multiply|Add|Subtract|Divide|Max|Min)[234]?|(?:MultiplyConst|AddConst|OneMinus|Negate)[234]?)',kind)))
        order={stage:i for i,stage in enumerate(stages)}
        def sink_stage(dst):
            return dst.get('stage','VertexInit' if dst['type'].startswith('OutputVertex') else 'PreLighting')
        reads=[]
        for _,doc,_ in self.instances:
            observed={stage:set() for stage in stages};into={}
            for link in doc.get('links',[]):
                dst=link['dst'];into.setdefault((dst['type'],dst.get('index',0)),[]).append(link)
            for link in doc.get('links',[]):
                dst=link['dst'];stage=sink_stage(dst)
                if dst['type'] not in SINKS or stage not in order:continue
                visited=set()
                def visit(ref):
                    kind=ref['type'];key=kind,ref.get('index',0)
                    if kind in INPUTS:
                        snapshot=ref.get('stage',stage)
                        # Match socket(): a not-yet-recorded snapshot reads
                        # the current instance/stage's immutable input.
                        if order.get(snapshot,math.inf)>order[stage]:snapshot=stage
                        observed[snapshot].add(INPUTS[kind])
                    elif key not in visited:
                        visited.add(key)
                        for incoming in into.get(key,[]):
                            if incoming['dst'].get('stage',stage)==stage:visit(incoming['src'])
                visit(link['src'])
            reads.append(observed)
        elided=set()
        for stage in stages:
            writes=[]
            for _,doc,_ in self.instances:
                lanes={};into={}
                for link in doc.get('links',[]):
                    dst=link['dst'];into.setdefault((dst['type'],dst.get('index',0)),[]).append(link)
                def pure(ref,visiting=None):
                    kind=ref['type'];key=kind,ref.get('index',0)
                    if not known_pure(kind):return False
                    if kind in INPUTS:return True
                    visiting=set() if visiting is None else visiting
                    if key in visiting:return False
                    return all(pure(l['src'],visiting|{key}) for l in into.get(key,[])
                               if l['dst'].get('stage',stage)==stage)
                prunable={}
                for link in doc.get('links',[]):
                    dst=link['dst'];channel=SINKS.get(dst['type'])
                    if channel not in channels or dst.get('stage','PreLighting')!=stage:continue
                    written=lanes.setdefault(channel,set())
                    prunable[channel]=prunable.get(channel,True) and pure(link['src'])
                    # An unqualified source may be a scalar broadcast, RGB,
                    # or RGBA. Do not assume which without evaluating it.
                    written.update(LANES[c] for c in (dst.get('swizzle') or ''))
                writes.append((lanes,prunable))
            for i,(lanes,prunable) in enumerate(writes):
                for channel in lanes:
                    if not prunable[channel]:continue
                    for j in range(i+1,len(writes)):
                        if channel in reads[j][stage]:break
                        if set(range(WIDTHS[channel])).issubset(writes[j][0].get(channel,set())):
                            elided.add((stage,i,channel))
                            self.elided_writes.append(dict(stage=stage,graph=self.instances[i][0],
                                channel=channel,replacedBy=self.instances[j][0]))
                            break
        return elided

    def validate_ambient_stages(self):
        """Validate reachable side effects even at stages run() cannot execute."""
        for _,doc,_ in self.instances:
            links=doc.get('links',[])
            if not any(link['src']['type']=='AddAmbientLighting' for link in links):continue
            into={}
            for link in links:
                dst=link['dst'];into.setdefault((dst['type'],dst.get('index',0)),[]).append(link)
            for link in links:
                dst=link['dst']
                if dst['type'] not in SINKS:continue
                stage=dst.get('stage','VertexInit' if dst['type'].startswith('OutputVertex') else 'PreLighting')
                visited=set()
                def visit(ref):
                    key=ref['type'],ref.get('index',0)
                    if ref['type']=='AddAmbientLighting':
                        if stage!='Lighting_Calc':
                            raise UnsupportedGraph(f'AddAmbientLighting requires Lighting_Calc; got {stage}')
                        if ref.get('stage',stage)!=stage:
                            raise UnsupportedGraph('AddAmbientLighting cross-stage output reads are not implemented')
                    if key in visited or ref['type'] in INPUTS:return
                    visited.add(key)
                    for incoming in into.get(key,[]):
                        if incoming['dst'].get('stage',stage)==stage:visit(incoming['src'])
                visit(link['src'])

    def run(self, stages=None):
        stages=tuple(stages or STAGES)
        self.validate_ambient_stages()
        fade_stages={}
        deferred_fade=getattr(self.backend,'vertex_fade_outputs_deferred',False)
        if not deferred_fade:
            for _,doc,_ in self.instances:
                for link in doc.get('links',[]):
                    if link['dst']['type']=='OutputVertexFade':
                        fade_stages[id(link)]=output_vertex_fade_stage(doc,link['dst'])
        elided=self.overwritten_material_writes(stages)
        for _, doc, _ in self.instances:
            self.flags.update({k:v for k,v in doc.items() if k not in ('nodes','links','textures','version','shader_group','unused_links','_file')})
        for stage in stages:
            self.stage = stage
            if stage=='WorldTransform':
                position=self.state['vertex_position']
                if self.pre_world_position_output:
                    source=self.backend.input('vertex_position',position)
                    displacement=self.op('SUBTRACT',position,source,width=4)
                    world=self.backend.input('skinned_position',position)
                    propagated=self.backend.world_position_after_local_transform(world,displacement)
                    self.state['vertex_position']=position if propagated is None else propagated
                else:
                    self.state['vertex_position']=self.backend.input('skinned_position',position)
                self.state['vertex_normal']=self.backend.input('skinned_normal',self.state['vertex_normal'])
            for self.instance, (ref, doc, self.params) in enumerate(self.instances):
                self.nodes = {(n['type'], n.get('index',0)):n for n in doc.get('nodes', [])}
                self.into = {}
                for link in doc.get('links', []):
                    dst = link['dst'];self.into.setdefault((dst['type'], dst.get('index',0)), []).append(link)
                self.cache, self.visiting = {}, set()
                self.before = self.state.copy()
                self.snapshots[self.instance,stage] = self.before
                updates = {}
                for link in doc.get('links', []):
                    dst = link['dst'];channel = SINKS.get(dst['type'])
                    if channel is None:
                        continue
                    # Surface backends recover this native varying at a real
                    # pixel read; its separate planner validates live writers.
                    if channel=='vertex_fade' and deferred_fade:continue
                    target_stage = (fade_stages[id(link)] if channel=='vertex_fade'
                                    else dst.get('stage','VertexInit' if dst['type'].startswith('OutputVertex') else 'PreLighting'))
                    if target_stage != stage:continue
                    if (stage,self.instance,channel) in elided:continue
                    incoming = self.socket(link['src'])
                    updates[channel] = assign(updates.get(channel, self.before[channel]), incoming, dst.get('swizzle'))
                self.state.update(updates)
                # Source graphs also write the input position straight back
                # (for example HeightFade). That identity write needs no local
                # displacement propagated through a skin or other modifier.
                if (stage in ('VertexInit','LocalTransform') and 'vertex_position' in updates
                        and updates['vertex_position'] != self.before['vertex_position']):
                    self.pre_world_position_output=True
                if 'vertex_uv' in updates and stage in ('VertexInit','WorldTransform'): self.state['uv'] = self.state['vertex_uv']
                if updates:self.trace.append(dict(stage=stage, graph=ref, channels=sorted(updates)))
            if stage=='WorldTransform':
                # VertexOutput writes world_pos to TEXCOORD0, which PixelInit
                # restores to semanticsData.world_pos. Keep this varying tied
                # to transformed vertex data, rather than the bind plane.
                if any(r['stage'] in ('LocalTransform','WorldTransform','VertexInit')
                       and 'vertex_position' in r['channels'] for r in self.trace):
                    self.state['world_position']=self.state['vertex_position'][:3]
                if any(r['stage']=='WorldTransform' and 'vertex_normal' in r['channels'] for r in self.trace):
                    self.state['world_normal']=self.state['vertex_normal']
        return self

    def report(self):
        return dict(graphs=len(self.instances), stages=self.trace, nodes=sorted(self.used_nodes),
                    flags=self.flags,elidedWrites=self.elided_writes,
                    diffuseContributions=self.diffuse_contributions)
