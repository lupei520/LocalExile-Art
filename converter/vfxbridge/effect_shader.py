"""Compile effect_graph lanes to Blender shader nodes without scalar/RGBA coercion."""
from __future__ import annotations

import json
import math
from pathlib import Path

from .effect_graph import NumericBackend, Program, UnsupportedGraph, VERTEX_STAGES, widen


class BlenderBackend(NumericBackend):
    def __init__(self, tree, textures, *, fps=60, particle=False, color_attribute=None, inputs=None,envelopes=None,source_positions=False,deformed_positions=False,atlas=(1,1),loop_envelopes=False,terrain_plane=None):
        super().__init__(inputs,terrain_plane=terrain_plane)
        self.tree = tree
        self.textures = textures
        self.warnings = set()
        self.images = {}
        self.samples = []
        self.geometry = self.node('ShaderNodeNewGeometry')
        self.coords = self.node('ShaderNodeTexCoord')
        self.uv = self.split(self.coords.outputs['UV'])[:2]
        if atlas!=(1,1):
            columns,rows=atlas
            info=self.node('ShaderNodeObjectInfo');index=info.outputs['Object Index']
            column=self.math('MODULO',index,float(columns))
            row=self.math('FLOOR',self.math('DIVIDE',index,float(columns)))
            self.uv=(self.math('DIVIDE',self.math('ADD',self.uv[0],column),float(columns)),
                     self.math('DIVIDE',self.math('ADD',self.uv[1],self.math('SUBTRACT',float(rows-1),row)),float(rows)))
        self.time = self.node('ShaderNodeValue')
        self.time.label = 'Source time in seconds'
        self.time.outputs[0].driver_add('default_value').driver.expression = f'frame/{float(fps)!r}'
        if particle:
            source = self.node('ShaderNodeObjectInfo')
            self.vertex_color = (*self.split(source.outputs['Color']), source.outputs['Alpha'])
        elif color_attribute:
            source = self.node('ShaderNodeAttribute')
            source.attribute_name = color_attribute
            self.vertex_color = (*self.split(source.outputs['Color']), source.outputs['Alpha'])
        else:
            self.vertex_color = (1., 1., 1., 1.)
        if envelopes:
            fade=1.
            for attr,item in envelopes.items():
                weight=self.node('ShaderNodeAttribute');weight.attribute_name=attr
                envelope=self.node('ShaderNodeValue');envelope.label='AST envelope '+item['bone']
                for frame,scalar in item['keys']:
                    envelope.outputs[0].default_value=scalar
                    envelope.outputs[0].keyframe_insert('default_value',frame=frame*fps/item['fps'])
                delta=self.math('MULTIPLY',weight.outputs['Fac'],self.math('SUBTRACT',envelope.outputs[0],1.))
                fade=self.math('ADD',fade,delta)
            self.vertex_color=(*self.vertex_color[:3],self.math('MULTIPLY',self.vertex_color[3],fade))
            from .effect_blender import linear_keys
            linear_keys(tree)
            if loop_envelopes:
                from .effect_blender import cycle_keys
                cycle_keys(tree)
        self.source_positions=source_positions
        self.deformed_positions=deformed_positions
        self.vertex_fade_outputs_deferred=True
        self.vertex_fade_factory=None
        self.vertex_fade_plan=None
        self._vertex_fade_resolved=False
        self._vertex_fade_value=None

    def read_vertex_fade(self,current,*,stage,source_stage):
        if stage in VERTEX_STAGES or source_stage in VERTEX_STAGES:
            raise UnsupportedGraph('FromVertexFade is a pixel-stage varying; a vertex-stage snapshot read is not supported')
        if not self._vertex_fade_resolved:
            self.vertex_fade_plan=self.vertex_fade_factory()
            self._vertex_fade_resolved=True
        if self.vertex_fade_plan is None:return (0.,)
        if self._vertex_fade_value is None:
            attribute=self.node('ShaderNodeAttribute')
            attribute.attribute_name=self.vertex_fade_plan.attribute_name
            attribute.label='Native OutputVertexFade interpolated from bind vertices'
            self._vertex_fade_value=(attribute.outputs['Fac'],)
        return self._vertex_fade_value

    def native(self,lanes):
        return lanes[1],lanes[0],self.math('MULTIPLY',lanes[2],-1.)

    def terrain_height(self, planar_position, mip_level):
        result=super().terrain_height(planar_position,mip_level)
        self.warnings.add(f'Terrain sampling uses an explicit flat plane at native Z={self.terrain_plane:g}; source heightmap is not imported')
        return result

    def contact_depth(self, world_position):
        result=super().contact_depth(world_position)
        self.warnings.add('MaskedContactFade uses configured plane depth; source scene depth and other occluders are not reproduced; coplanar zero-distance fade is hidden')
        return result

    def depth_distance(self,world_position):
        if self.terrain_plane is None:
            self.warnings.add('Scene depth intersection fade requires a renderer depth pass')
            return 1e6
        self.warnings.add('DepthDistance uses view-ray intersection with the configured plane; source scene depth, occluders and grazing rays are not reproduced')
        return super().depth_distance(world_position)

    def node(self, kind):
        return self.tree.nodes.new(kind)

    def link(self, source, target):
        if isinstance(source, (float, int)):
            target.default_value = float(source)
        else:
            self.tree.links.new(source, target)

    def split(self, socket):
        node = self.node('ShaderNodeSeparateXYZ')
        self.tree.links.new(socket, node.inputs[0])
        return tuple(node.outputs)

    def vector(self, lanes):
        node = self.node('ShaderNodeCombineXYZ')
        for socket, lane in zip(node.inputs, widen(lanes, 3)):
            self.link(lane, socket)
        return node.outputs[0]

    def input(self, name, default):
        if name in self.inputs:return self.inputs[name]
        if name in ('uv', 'vertex_uv'):return self.uv
        if name == 'vertex_color':return self.vertex_color
        if name == 'Time':return (self.time.outputs[0],)
        if name=='ModelOrigin':
            info=self.node('ShaderNodeObjectInfo')
            return self.native(self.split(info.outputs['Location']))
        if name=='ModelScale':
            # The ordinary ModelOrigin fallback measures transformed native X,
            # which is Blender local Y. A vector transform retains shear and
            # removes translation, unlike an Object Info scale component.
            transform=self.node('ShaderNodeVectorTransform');transform.vector_type='VECTOR'
            transform.convert_from='OBJECT';transform.convert_to='WORLD'
            self.tree.links.new(self.vector(self.native((1.,0.,0.))),transform.inputs['Vector'])
            xyz=self.split(transform.outputs[0])
            squares=[self.math('MULTIPLY',lane,lane) for lane in xyz]
            return (self.math('SQRT',self.math('ADD',self.math('ADD',squares[0],squares[1]),squares[2])),)
        if name in ('vertex_position', 'local_position'):
            if self.source_positions:
                attr=self.node('ShaderNodeAttribute');attr.attribute_name='.poe_fx_bind_position'
                xyz=self.split(attr.outputs['Vector'])
                return (*xyz,1.) if name=='vertex_position' else xyz
            node = self.node('ShaderNodeVectorTransform')
            node.vector_type = 'POINT';node.convert_from = 'WORLD';node.convert_to = 'OBJECT'
            self.tree.links.new(self.geometry.outputs['Position'], node.inputs['Vector'])
            xyz = self.native(self.split(node.outputs[0]))
            return (*xyz,1.) if name == 'vertex_position' else xyz
        if name in ('skinned_position','world_position') and self.source_positions and not self.deformed_positions:
            # Surface shaders see Geometry.Position after Cycles displacement.
            # Rebuild the static source baseline from its bind attribute so
            # the vertex stages are not applied a second time during shading.
            local=self.input('vertex_position',(0.,0.,0.,1.))
            world=self.custom('ModelTransform',{'model_vec':local},[])
            return world if name=='skinned_position' else world[:3]
        if name == 'skinned_position':return (*self.native(self.split(self.geometry.outputs['Position'])),1.)
        if name == 'world_position':return self.native(self.split(self.geometry.outputs['Position']))
        if name=='vertex_normal' and self.source_positions:
            attribute=self.node('ShaderNodeAttribute');attribute.attribute_name='.poe_fx_bind_normal'
            return self.split(attribute.outputs['Vector'])
        if name in ('vertex_normal', 'world_normal','skinned_normal'):return self.native(self.split(self.geometry.outputs['Normal']))
        if name == 'CameraPos':
            # Incoming is Blender's shading-point-to-observer direction.
            pos = self.split(self.geometry.outputs['Position'])
            ray = self.split(self.geometry.outputs['Incoming'])
            return self.native(tuple(self.math('ADD', p, self.math('MULTIPLY', r, 1e5)) for p,r in zip(pos,ray)))
        if name=='ViewDirection':return self.native(self.split(self.geometry.outputs['Incoming']))
        return tuple(default)

    def math(self, operation, *args):
        if all(isinstance(x, (int, float)) for x in args):
            return super().math(operation, *args)
        node = self.node('ShaderNodeMath');node.operation = operation
        for target, source in zip(node.inputs, args):self.link(source, target)
        return node.outputs[0]

    def select(self, condition, a, b):
        if isinstance(condition, (int, float)):
            return super().select(condition, a, b)
        return self.math('ADD', self.math('MULTIPLY', a, self.math('SUBTRACT', 1., condition)),
                         self.math('MULTIPLY', b, condition))

    def sample(self, parameters, uv, lod=None):
        import bpy
        ref = parameters.get('path')
        if not ref:
            raise UnsupportedGraph('Texture parameter has no path; source renderer default texture is not established')
        key = ref.replace(chr(92), '/').lower()
        path = self.textures.get(key)
        if path is None or not Path(path).is_file():raise UnsupportedGraph(f'Missing texture {ref}')
        srgb = bool(parameters.get('srgb', False))
        imkey = key, srgb
        if imkey not in self.images:
            im = bpy.data.images.load(str(path),check_existing=False)
            im.name = Path(ref).name + (' [sRGB]' if srgb else ' [data]')
            im.colorspace_settings.name = 'sRGB' if srgb else 'Non-Color'
            im.alpha_mode = 'CHANNEL_PACKED'
            im.pack()
            self.images[imkey] = im
        node = self.node('ShaderNodeTexImage');node.image = self.images[imkey]
        node.extension = 'REPEAT';node.interpolation = 'Linear'
        self.tree.links.new(self.vector((*uv[:2],0.)),node.inputs['Vector'])
        self.samples.append(node)
        if lod is not None:self.warnings.add('Shader texture LOD uses Blender filtering')
        return (*self.split(node.outputs['Color']),node.outputs['Alpha'])

    def custom(self, kind, inputs, parameters):
        if kind=='ModelTransform':
            lanes=inputs['model_vec'];xyz=self.native(lanes[:3])
            transform=self.node('ShaderNodeVectorTransform');transform.vector_type='POINT'
            transform.convert_from='OBJECT';transform.convert_to='WORLD'
            self.tree.links.new(self.vector(xyz),transform.inputs['Vector'])
            point=self.native(self.split(transform.outputs[0]))
            origin=self.input('ModelOrigin',(0.,0.,0.))
            world=homogeneous_world_point(point,origin,lanes[3],self.math)
            return (*world,lanes[3])
        return super().custom(kind,inputs,parameters)

    def local_displacement_to_world(self, displacement):
        if self.deformed_positions:
            raise UnsupportedGraph('LocalTransform displacement through mesh modifiers or shape keys is not implemented')
        transform=self.node('ShaderNodeVectorTransform');transform.vector_type='VECTOR'
        transform.convert_from='OBJECT';transform.convert_to='WORLD'
        self.tree.links.new(self.vector(self.native(displacement[:3])),transform.inputs['Vector'])
        linear=self.native(self.split(transform.outputs[0]))
        origin=self.input('ModelOrigin',(0.,0.,0.))
        weight=displacement[3] if len(displacement)>3 else 0.
        return tuple(self.math('ADD',delta,self.math('MULTIPLY',translation,weight))
                     for delta,translation in zip(linear,origin))

    def world_position_after_local_transform(self, world_position, displacement):
        offset=self.local_displacement_to_world(displacement)
        xyz=tuple(self.math('ADD',value,delta) for value,delta in zip(world_position[:3],offset))
        weight=self.math('ADD',world_position[3],displacement[3])
        return (*xyz,weight)


def compile_material(material, document, graphs, textures, **kwargs):
    """Atomically replace a material only when every reachable node compiles."""
    import bpy
    mode = kwargs.pop('mode', None)
    vertex_fade_meshes=kwargs.pop('vertex_fade_meshes',None)
    defer_vertex_fade=kwargs.pop('defer_vertex_fade',False)
    scratch = bpy.data.node_groups.new(material.name+' source graphs','ShaderNodeTree')
    scratch.interface.new_socket(name='Surface',in_out='OUTPUT',socket_type='NodeSocketShader')
    scratch.interface.new_socket(name='Displacement',in_out='OUTPUT',socket_type='NodeSocketVector')
    success=False;geometry_prepared=None;geometry_binding=None;backend=None
    try:
        backend = BlenderBackend(scratch,textures,**kwargs)
        from .effect_varying import static_vertex_fade,bake_vertex_fade
        geometry_plan=None
        def vertex_fade_factory():
            nonlocal geometry_plan
            from .effect_vertex_plan import geometry_vertex_fade
            plan=geometry_vertex_fade(document,graphs,textures,consumed=True,
                particle=bool(kwargs.get('particle')),atlas=kwargs.get('atlas',(1,1)),
                skinned=bool(kwargs.get('deformed_positions')),
                envelopes=bool(kwargs.get('envelopes')),terrain_plane=kwargs.get('terrain_plane'))
            if plan is None:return None
            if plan.is_static:return static_vertex_fade(document,graphs)
            geometry_plan=plan
            return plan
        backend.vertex_fade_factory=vertex_fade_factory
        program = Program(document,graphs,backend).run()
        build_surface(scratch,program,mode)
        baked=0
        if geometry_plan is not None:
            from .effect_geometry import prepare_geometry_varying,prepare_geometry_bindings
            if vertex_fade_meshes is None and not defer_vertex_fade:
                raise UnsupportedGraph('Geometry vertex fade requires mesh objects; deferred binding must be requested explicitly')
            geometry_prepared=prepare_geometry_varying(geometry_plan,textures)
            if vertex_fade_meshes is not None:
                geometry_binding=prepare_geometry_bindings(vertex_fade_meshes,
                    plans=(geometry_plan,),prepared=(geometry_prepared,),material_overrides={material:geometry_plan})
        elif backend.vertex_fade_plan is not None:
            if vertex_fade_meshes is None and not defer_vertex_fade:
                raise UnsupportedGraph('Static vertex fade requires meshes with native bind positions; deferred baking must be requested explicitly')
            if vertex_fade_meshes is not None:baked=bake_vertex_fade(vertex_fade_meshes,backend.vertex_fade_plan)
        if geometry_binding is None and material.get('poe_geometry_vertex_fade') and vertex_fade_meshes is not None:
            from .effect_geometry import prepare_geometry_bindings
            geometry_binding=prepare_geometry_bindings(vertex_fade_meshes,material_overrides={material:None})
        report = program.report()
        report['warnings'] = sorted(backend.warnings)
        if 'poe_effect_blend_preview' in scratch:
            report['blendPreview']=json.loads(scratch['poe_effect_blend_preview'])
        static_payload=geometry_payload=None
        if geometry_plan is not None:
            report['geometryVertexFade']=dict(geometry_plan.report(),
                geometry=geometry_prepared.report,boundObjects=len(vertex_fade_meshes or ()))
            geometry_payload=json.dumps(geometry_plan.payload(),ensure_ascii=False,allow_nan=False)
        elif backend.vertex_fade_plan is not None:
            report['staticVertexFade']=dict(backend.vertex_fade_plan.report(),bakedMeshes=baked)
            static_payload=json.dumps(backend.vertex_fade_plan.payload(),ensure_ascii=False,allow_nan=False)
        if {'TerrainHeightMapSlopeFade','MaskedContactFade','DepthDistance','GetDepthDistance'} & program.used_nodes and backend.terrain_plane is not None:
            report['terrainPlaneNativeHeight']=backend.terrain_plane
        report_payload=json.dumps(report,ensure_ascii=False,allow_nan=False)
        if geometry_binding is not None:geometry_binding.apply()
        material.use_nodes=True
        material.node_tree.nodes.clear()
        group=material.node_tree.nodes.new('ShaderNodeGroup');group.node_tree=scratch
        output=material.node_tree.nodes.new('ShaderNodeOutputMaterial')
        material.node_tree.links.new(group.outputs['Surface'],output.inputs['Surface'])
        material.node_tree.links.new(group.outputs['Displacement'],output.inputs['Displacement'])
        if hasattr(material,'displacement_method'):
            allowed={item.identifier for item in material.bl_rna.properties['displacement_method'].enum_items}
            if 'DISPLACEMENT' in allowed:material.displacement_method='DISPLACEMENT'
        if static_payload is not None:material['poe_static_vertex_fade']=static_payload
        elif 'poe_static_vertex_fade' in material:del material['poe_static_vertex_fade']
        if geometry_payload is not None:material['poe_geometry_vertex_fade']=geometry_payload
        elif 'poe_geometry_vertex_fade' in material:del material['poe_geometry_vertex_fade']
        material['poe_effect_graph'] = report_payload
        material['poe_effect_blend']=scratch['poe_effect_blend']
        if geometry_binding is not None:geometry_binding.commit()
        if geometry_prepared is not None:
            geometry_prepared.commit(deferred=vertex_fade_meshes is None)
        success=True
        return report
    finally:
        if not success:
            if geometry_binding is not None:geometry_binding.rollback()
            if geometry_prepared is not None:geometry_prepared.rollback()
            bpy.data.node_groups.remove(scratch)
            if backend is not None:
                for image in backend.images.values():
                    if image.users==0:bpy.data.images.remove(image)


def build_surface(material,program,mode=None):
    b=program.backend;tree=b.tree
    mode = program.flags.get('overriden_blend_mode') or mode or 'AlphaBlend'
    albedo = program.state['albedo']
    alpha = b.math('MINIMUM',b.math('MAXIMUM',albedo[3],0.),1.)
    unlit = bool(program.flags.get('lighting_disabled'))
    if unlit:
        shader=b.node('ShaderNodeEmission')
        radiance=program.op('ADD',albedo[:3],program.state['emissive'])
        tree.links.new(b.vector(radiance),shader.inputs['Color'])
    else:
        shader=b.node('ShaderNodeBsdfPrincipled')
        tree.links.new(b.vector(albedo[:3]),shader.inputs['Base Color'])
        emitted=program.state['emissive']
        if program.diffuse_contributions:
            emitted=program.op('ADD',emitted,program.state['diffuse'],width=3)
            b.warnings.add('AddAmbientLighting native diffuse increment is mapped to direct surface radiance; engine GI, fog and BRDF are not reproduced')
        tree.links.new(b.vector(emitted),shader.inputs['Emission Color'])
        shader.inputs['Emission Strength'].default_value=1.
        roughness=program.clamp(program.op('SUBTRACT',(1.,),program.state['glossiness']))[0]
        b.link(roughness,shader.inputs['Roughness'])
        if any('tbn_normal' in row['channels'] for row in program.trace):
            normal=b.node('ShaderNodeNormalMap')
            encoded=program.op('MULTIPLY',program.op('ADD',program.state['tbn_normal'],(1.,)),(.5,))
            tree.links.new(b.vector(encoded),normal.inputs['Color']);tree.links.new(normal.outputs['Normal'],shader.inputs['Normal'])
        b.warnings.add('Source spec/gloss uses Blender lighting; engine BRDF and scene lighting are not reproduced')
    transparent=b.node('ShaderNodeBsdfTransparent')
    output=b.node('NodeGroupOutput')
    if mode in ('Opaque',):surface=shader.outputs[0]
    elif mode in ('Additive','AdditiveBlend'):
        contribution=shader.outputs[0]
        if unlit:b.link(alpha,shader.inputs['Strength'])
        else:
            # Native SRC_ALPHA / ONE weights the complete lit result, including
            # specular and emission. Scaling Base Color alone cannot do that.
            # An unconnected Mix Shader input is the zero closure, not another
            # transparent closure, so destination transmission remains one.
            weighted=b.node('ShaderNodeMixShader');b.link(alpha,weighted.inputs[0])
            tree.links.new(shader.outputs[0],weighted.inputs[2])
            contribution=weighted.outputs[0]
            material['poe_effect_blend_preview']=json.dumps(dict(
                implementation='Cycles transparent plus source-alpha weighted Principled closure',
                colorEquation='dst.rgb + src.a * litSource.rgb',
                clientBrdfMatched=False,strictFramebufferAlpha=False,
                limitations=['Finite-sample Cycles film alpha can have a positive bias on transparent backgrounds',
                             'Engine BRDF, indirect lighting and framebuffer draw order are not reproduced']))
            b.warnings.add('Lit additive uses a Cycles weighted Principled preview; finite-sample film alpha is not exact and engine BRDF, indirect lighting and framebuffer draw order are not reproduced')
        add=b.node('ShaderNodeAddShader')
        tree.links.new(transparent.outputs[0],add.inputs[0]);tree.links.new(contribution,add.inputs[1])
        surface=add.outputs[0]
    elif mode == 'Subtractive':
        if not unlit:raise UnsupportedGraph('Lit subtractive material requires a separate lighting pass')
        # Native SRC_ALPHA / ONE / REVERSE_SUBTRACT preserves destination
        # alpha. Cycles supports signed emission, so transparent transmission
        # plus -src.rgb*src.a implements the color equation without absorption.
        signed=program.op('MULTIPLY',radiance,(b.math('MULTIPLY',alpha,-1.),))
        tree.links.new(b.vector(signed),shader.inputs['Color'])
        add=b.node('ShaderNodeAddShader')
        tree.links.new(transparent.outputs[0],add.inputs[0]);tree.links.new(shader.outputs[0],add.inputs[1])
        b.warnings.add('Subtractive blend uses signed Cycles emission; engine draw order, fog and framebuffer clamping are not reproduced')
        surface=add.outputs[0]
    elif mode in ('Multiplicitive','MultiplicitiveBlend','Multiplicative'):
        if not unlit:raise UnsupportedGraph('Lit multiplicative material requires a separate lighting pass')
        # PixelOutputColor folds source alpha into the final RGB before the
        # native ZERO / SRC_COLOR blend. Alpha zero must transmit unchanged.
        transmission=program.lerp((1.,),radiance,(albedo[3],))
        tree.links.new(b.vector(transmission),transparent.inputs['Color'])
        b.warnings.add('Multiplicative blend uses source alpha-folded RGB in colored transparent transmission; depth order and backface behavior remain renderer-dependent')
        surface=transparent.outputs[0]
    elif mode in ('Addablend','PremultipliedAlphaBlend'):
        if not unlit:raise UnsupportedGraph('Lit premultiplied material requires a separate lighting pass')
        # The local native blend records for both modes use ONE /
        # INV_SRC_ALPHA. Preserve the graph's RGB without multiplying it again.
        transmission=program.op('SUBTRACT',(1.,),(alpha,))
        tree.links.new(b.vector(transmission),transparent.inputs['Color'])
        add=b.node('ShaderNodeAddShader')
        tree.links.new(transparent.outputs[0],add.inputs[0]);tree.links.new(shader.outputs[0],add.inputs[1])
        surface=add.outputs[0]
    elif mode in ('AlphaBlend','AlphaBlendNoGI','ForegroundAlphaBlend','DownScaledAlphaBlend','AlphaTest','AlphaTestNoGI'):
        if mode=='DownScaledAlphaBlend':
            # Native technique record 19 uses SRC_ALPHA / INV_SRC_ALPHA.
            # The separate reduced-resolution render target is not available
            # in this material preview; preserve its source blend equation.
            b.warnings.add('DownScaledAlphaBlend is previewed at full resolution; native reduced-resolution target filtering and composition are not reproduced')
            material['poe_effect_blend_preview']=json.dumps(dict(
                implementation='Full-resolution Cycles source-alpha surface preview',
                colorEquation='src.a * src.rgb + (1 - src.a) * dst.rgb',
                nativeDownscaledTarget=False,strictFramebufferAlpha=False))
        if 'Test' in mode:
            parameters=[instance[2] for instance in program.instances]
            cutoff=alpha_test_cutoff(program.flags,parameters)
            alpha=b.math('SUBTRACT',1.,b.math('LESS_THAN',alpha,cutoff))
        mix=b.node('ShaderNodeMixShader');b.link(alpha,mix.inputs[0])
        tree.links.new(transparent.outputs[0],mix.inputs[1]);tree.links.new(shader.outputs[0],mix.inputs[2])
        surface=mix.outputs[0]
    else:raise UnsupportedGraph(f'Unsupported blend mode {mode}')
    if program.has_fragment_discard:
        discard=b.node('ShaderNodeMixShader');b.link(program.fragment_keep[0],discard.inputs[0])
        absent=b.node('ShaderNodeBsdfTransparent')
        tree.links.new(absent.outputs[0],discard.inputs[1]);tree.links.new(surface,discard.inputs[2])
        surface=discard.outputs[0]
    tree.links.new(surface,output.inputs['Surface'])
    if any('vertex_position' in row['channels'] for row in program.trace):
        baseline=b.input('skinned_position',(0.,0.,0.,1.))
        delta=program.op('SUBTRACT',program.state['vertex_position'][:3],baseline[:3],width=3)
        vector=b.native(delta)
        displacement=b.node('ShaderNodeVectorDisplacement');displacement.space='WORLD'
        displacement.inputs['Midlevel'].default_value=0.;displacement.inputs['Scale'].default_value=1.
        tree.links.new(b.vector(vector),displacement.inputs['Vector'])
        tree.links.new(displacement.outputs[0],output.inputs['Displacement'])
        b.warnings.add('Vertex displacement uses Cycles true displacement; viewport engines may differ')
    material['poe_effect_blend']=mode


def alpha_test_cutoff(flags,instance_parameters=()):
    """Resolve a source cutoff with the same precedence as native material import."""
    cutoff=flags.get('alpha_cutoff')
    parameter_cutoff=None
    for parameters in instance_parameters:
        values=parameters.get('AlphaCutoff')
        if values:
            parameter_cutoff=values[0].get('value')
    for value in (cutoff,parameter_cutoff):
        if value is not None and (type(value) not in (int,float) or not 0<=value<=1):
            raise UnsupportedGraph(f'Invalid alpha-test cutoff {value!r}')
    if cutoff is not None and parameter_cutoff is not None and not math.isclose(cutoff,parameter_cutoff,abs_tol=1e-6):
        raise UnsupportedGraph('Conflicting alpha-test cutoffs in material settings')
    result=cutoff if cutoff is not None else parameter_cutoff
    return .5 if result is None else float(result)


def homogeneous_world_point(point,origin,weight,math_op):
    """Correct an OBJECT→WORLD point result for its source homogeneous weight."""
    correction=math_op('SUBTRACT',weight,1.)
    if isinstance(correction,(int,float)) and correction==0.:
        return tuple(point)
    return tuple(math_op('ADD',value,math_op('MULTIPLY',translation,correction))
                 for value,translation in zip(point,origin))
