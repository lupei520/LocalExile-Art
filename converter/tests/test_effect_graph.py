import math
import unittest

from vfxbridge.effect_graph import (NumericBackend, Program, UnsupportedGraph, VERTEX_STAGES,
                                    assign, output_vertex_fade_stage, swizzle)


def ref(kind, index=0, **kw):
    return dict(type=kind, index=index, **(dict(variable='output') | kw))


def wire(source, target, variable='input', **kw):
    return dict(src=source, dst=dict(target, variable=variable, **kw))


def constant(raw, index=0, width=1, name=None):
    return dict(type='ConstantPixel'+(str(width) if width>1 else ''), index=index,
                parameters=[{} if raw is None else dict(value=raw)], custom_parameter=name)


def execute(docs, instances=None, inputs=None, sampler=None):
    graphs={'g'+str(i):d for i,d in enumerate(docs)}
    material=dict(graphinstances=instances or [dict(parent=n) for n in graphs])
    return Program(material,graphs,NumericBackend(inputs,sampler)).run()


class EffectGraphTests(unittest.TestCase):
    def test_model_origin_named_outputs_keep_scale_separate_from_translation(self):
        graph=dict(nodes=[],links=[
            wire(ref('ModelOrigin',variable='model_origin'),ref('AlbedoColor',stage='PreLighting'),swizzle='xyz'),
            wire(ref('ModelOrigin',variable='scale'),ref('AlbedoColor',stage='PreLighting'),swizzle='w')])
        for origin in ((0.,0.,0.),(7.,8.,9.)):
            with self.subTest(origin=origin):
                self.assertEqual(execute([graph],inputs={'ModelOrigin':origin}).state['albedo'],(*origin,1.))
                self.assertEqual(execute([graph],inputs={'ModelOrigin':origin,'ModelScale':(3.5,)}).state['albedo'],
                                 (*origin,3.5))
        graph['links'][1]['src']['variable']='unknown'
        with self.assertRaisesRegex(UnsupportedGraph,'Unknown ModelOrigin output'):
            execute([graph])

    def test_length3_reads_native_vec_socket_and_partial_swizzles(self):
        for incoming,lanes,expected in [((3.,4.,12.),None,13.),((3.,4.),'xy',5.),
                                        ((-2.,-3.,-6.),None,7.)]:
            with self.subTest(incoming=incoming,lanes=lanes):
                graph=dict(nodes=[constant(incoming,width=len(incoming))],links=[
                    wire(ref('ConstantPixel'+str(len(incoming))),ref('Length3'),'vec',
                         **({'swizzle':lanes} if lanes else {})),
                    wire(ref('Length3',variable='len'),ref('AlbedoColor',stage='PreLighting'),swizzle='xyz')])
                self.assertEqual(execute([graph]).state['albedo'],(expected,expected,expected,1.))

    def test_luminance_uses_source_rgb_weights(self):
        graph=dict(nodes=[constant((.2,.4,.6),width=3)],links=[
            wire(ref('ConstantPixel3'),ref('Luminance'),'input'),
            wire(ref('Luminance',variable='lum'),ref('AlbedoColor',stage='PreLighting'),swizzle='xyz')])
        for lane in execute([graph]).state['albedo'][:3]:self.assertAlmostEqual(lane,.363)

    def test_normalize3_uses_source_additive_epsilon_near_zero(self):
        for incoming in ((0.,0.,0.),(3e-9,4e-9,0.),(3.,4.,12.)):
            with self.subTest(incoming=incoming):
                graph=dict(nodes=[constant(incoming,width=3)],links=[
                    wire(ref('ConstantPixel3'),ref('Normalize3'),'input'),
                    wire(ref('Normalize3'),ref('AlbedoColor',stage='PreLighting'),swizzle='xyz')])
                length=math.sqrt(sum(v*v for v in incoming))
                for lane,value in zip(execute([graph]).state['albedo'],incoming):
                    self.assertAlmostEqual(lane,value/(length+1e-7))

    def test_noise31_uses_source_hash_and_smooth_trilinear_interpolation(self):
        graph=dict(nodes=[],links=[
            wire(ref('InputVertexPosition',stage='LocalTransform',swizzle='xyz'),ref('Noise31'),'pos'),
            wire(ref('Noise31',variable='noise'),ref('AlbedoColor',stage='Texturing'),swizzle='xyz')])
        cases=[((0.,0.,0.),0.),((1.,0.,0.),.032819662142001604),
               ((-1.,2.,-3.),.6628036186689314),((.25,.5,.75),.571636883498678),
               ((-.25,1.5,-2.75),.5798569751433809)]
        for position,expected in cases:
            with self.subTest(position=position):
                actual=execute([graph],inputs={'vertex_position':(*position,1.)}).state['albedo']
                for lane in actual[:3]:self.assertAlmostEqual(lane,expected,places=10)
                self.assertEqual(actual[3],1.)

    def test_noise31_is_continuous_across_negative_and_positive_cell_boundaries(self):
        program=Program({}, {}, NumericBackend())
        for x in (-2.,-1.,0.,1.,2.):
            left=program.noise31((x-1e-5,.37,-.59))[0]
            right=program.noise31((x+1e-5,.37,-.59))[0]
            self.assertAlmostEqual(left,right,places=8)
            self.assertTrue(0<=left<=1)

    @staticmethod
    def terrain_graph():
        return dict(nodes=[constant((4.,5.),width=2),constant(.5),constant(4.,1),constant(3.,2)],links=[
            wire(ref('ConstantPixel2'),ref('TerrainHeightMapSlopeFade'),'planar_pos'),
            wire(ref('ConstantPixel'),ref('TerrainHeightMapSlopeFade'),'fade_angle'),
            wire(ref('ConstantPixel',1),ref('TerrainHeightMapSlopeFade'),'fade_height'),
            wire(ref('ConstantPixel',2),ref('TerrainHeightMapSlopeFade'),'mip_level'),
            wire(ref('TerrainHeightMapSlopeFade',variable='world_height'),
                 ref('EmissiveColor',stage='PreLighting'),swizzle='x'),
            wire(ref('TerrainHeightMapSlopeFade',variable='fade'),
                 ref('AlbedoColor',stage='PreLighting'),swizzle='w')])

    def test_terrain_height_requires_explicit_source_and_has_named_outputs(self):
        graph=self.terrain_graph()
        with self.assertRaisesRegex(UnsupportedGraph,'explicit terrain source'):
            execute([graph])
        p=Program(dict(graphinstances=[dict(parent='g')]),{'g':graph},
                  NumericBackend(terrain_plane=2.5)).run()
        self.assertEqual(p.state['emissive'],(2.5,0.,0.))
        self.assertEqual(p.state['albedo'],(1.,1.,1.,1.))
        graph['links'][-1]['src']['variable']='unknown'
        with self.assertRaisesRegex(UnsupportedGraph,'Unknown TerrainHeightMapSlopeFade output'):
            Program(dict(graphinstances=[dict(parent='g')]),{'g':graph},
                    NumericBackend(terrain_plane=2.5)).run()

    def test_terrain_fade_preserves_source_slope_and_height_formula(self):
        calls=[]
        class HeightBackend(NumericBackend):
            def terrain_height(self,position,mip):
                calls.append((position,mip))
                return 2*position[0]+3*position[1],(2.,3.)
        graph=self.terrain_graph()
        p=Program(dict(graphinstances=[dict(parent='g')]),{'g':graph},
                  HeightBackend(inputs={'ModelOrigin':(1.,2.,10.)})).run()
        expected=1/(1+math.sqrt(13)/(.5+1e-7))/(1+15/(4+1e-7))
        self.assertAlmostEqual(p.state['albedo'][3],expected)
        self.assertEqual(p.state['emissive'][0],23.)
        self.assertIn(((4.,5.),3.),calls)
        self.assertIn(((1.,2.),3.),calls)
        for bad in (float('nan'),float('inf'),True,'0'):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                NumericBackend(terrain_plane=bad)

    def test_plane_contact_fade_uses_source_angle_distance_and_discard(self):
        graph=dict(nodes=[constant((.2,.4,.6,.8),width=4),constant((0.,0.,-5.),width=3),
                          constant((0.,0.,-1.),1,width=3),dict(type='MaskedContactFade',index=0,
                          parameters=[{}, {},dict(value=1.)])],links=[
            wire(ref('ConstantPixel4'),ref('MaskedContactFade'),'in_albedo'),
            wire(ref('ConstantPixel3'),ref('MaskedContactFade'),'world_pos'),
            wire(ref('ConstantPixel3',1),ref('MaskedContactFade'),'world_normal'),
            wire(ref('MaskedContactFade',variable='out_albedo'),ref('AlbedoColor',stage='PreLighting'))])
        material=dict(graphinstances=[dict(parent='g')])
        def run():return Program(material,{'g':graph},NumericBackend(terrain_plane=0.)).run().state['albedo']
        self.assertEqual(run(),(.2,.4,.6,.4))
        graph['nodes'][2]['parameters'][0]['value']=(0.,math.sqrt(.75),-.5)
        want=.8*min(1.,5/(10*(1-.5**.2)))
        self.assertAlmostEqual(run()[3],want)
        graph['nodes'][1]['parameters'][0]['value']=(0.,0.,1.)
        self.assertEqual(run()[3],0.)
        graph['nodes'][1]['parameters'][0]['value']=(0.,0.,-5.)
        graph['nodes'][3]['parameters'][2]['value']=0.
        self.assertEqual(run()[3],.8)
        graph['nodes'][1]['parameters'][0]['value']=(0.,0.,0.)
        self.assertEqual(run()[3],0.)
        with self.assertRaisesRegex(UnsupportedGraph,'explicit plane depth'):
            execute([graph])

    def test_material_replacement_reads_respect_snapshot_stage(self):
        sample=dict(nodes=[dict(type='SampleTexture',index=0,parameters=[{}])],links=[
            wire(ref('SampleTexture',variable='rgba'),ref('AlbedoColor',stage='Texturing_Init'))])
        replacement=dict(nodes=[constant((.2,.3,.4,.7),width=4)],links=[
            wire(ref('ConstantPixel4'),ref('AlbedoColor',stage='Texturing_Init'),swizzle='xyzw'),
            wire(ref('InputAlbedoColor',stage='Texturing',swizzle='xyz'),
                 ref('EmissiveColor',stage='Texturing'),swizzle='xyz')])
        p=execute([sample,replacement])
        self.assertEqual(p.state['emissive'],(.2,.3,.4))
        self.assertEqual(len(p.elided_writes),1)
        # An input naming a future snapshot falls back to this stage's input,
        # matching socket(), so that use must retain the previous write.
        replacement['links'][1]['dst']['stage']='Texturing_Init'
        with self.assertRaisesRegex(UnsupportedGraph,'no path'):
            execute([sample,replacement])

    def test_material_replacement_never_hides_unknown_or_side_effect_nodes(self):
        replacement=dict(nodes=[constant((.2,.3,.4,.7),width=4)],links=[
            wire(ref('ConstantPixel4'),ref('AlbedoColor',stage='PreLighting'),swizzle='xyzw')])
        unknown=dict(nodes=[dict(type='UnimplementedOperation',index=0)],links=[
            wire(ref('UnimplementedOperation'),ref('AlbedoColor',stage='PreLighting'),swizzle='xyzw')])
        with self.assertRaisesRegex(UnsupportedGraph,'UnimplementedOperation'):
            execute([unknown,replacement])
        side_effect=dict(nodes=[constant((.3,.4,.5,1.),width=4),
            constant((0.,0.,1.),width=3)],links=[
            wire(ref('ConstantPixel4'),ref('MaskedContactFade'),'in_albedo'),
            wire(ref('ConstantPixel3'),ref('MaskedContactFade'),'world_pos'),
            wire(ref('MaskedContactFade',variable='out_albedo'),
                 ref('AlbedoColor',stage='PreLighting'),swizzle='xyzw')])
        with self.assertRaisesRegex(UnsupportedGraph,'explicit plane depth'):
            execute([side_effect,replacement])
        p=Program(dict(graphinstances=[dict(parent='s'),dict(parent='r')]),
                  {'s':side_effect,'r':replacement},NumericBackend(terrain_plane=0.)).run()
        self.assertEqual(p.state['albedo'],(.2,.3,.4,.7))
        self.assertTrue(p.has_fragment_discard)
        self.assertEqual(p.fragment_keep,(0.,))
        self.assertEqual(p.elided_writes,[])

    def test_explicit_plane_depth_uses_signed_distance_along_view_ray(self):
        graph=dict(nodes=[constant((0.,0.,-4.),width=3)],links=[
            wire(ref('ConstantPixel3'),ref('DepthDistance'),'world_pos'),
            wire(ref('DepthDistance',variable='distance'),ref('EmissiveColor',stage='PreLighting'),swizzle='x')])
        material=dict(graphinstances=[dict(parent='g')])
        def run():return Program(material,{'g':graph},NumericBackend(
            inputs={'ViewDirection':(0.,.6,-.8)},terrain_plane=0.)).run()
        p=run();self.assertEqual(p.state['emissive'][0],5.)
        self.assertEqual(p.fragment_keep,(1.,))
        graph['nodes'][0]['parameters'][0]['value']=(0.,0.,4.)
        p=run();self.assertEqual(p.state['emissive'][0],-5.)
        self.assertEqual(p.fragment_keep,(0.,))
        graph['links'][0]['dst']['type']='GetDepthDistance'
        graph['links'][1]['src']['type']='GetDepthDistance'
        p=run();self.assertEqual(p.state['emissive'][0],-5.)
        self.assertFalse(p.has_fragment_discard)
        with self.assertRaisesRegex(UnsupportedGraph,'explicit plane depth'):
            execute([graph])

    def test_fully_replaced_material_output_does_not_require_unused_default_texture(self):
        unused=dict(nodes=[dict(type='SampleTexture',index=0,parameters=[{}])],links=[
            wire(ref('SampleTexture',variable='rgba'),ref('AlbedoColor',stage='Texturing_Init'))])
        replacement=dict(nodes=[constant((.2,.3,.4),width=3),constant(.7,1)],links=[
            wire(ref('ConstantPixel3'),ref('AlbedoColor',stage='Texturing_Init'),swizzle='xyz'),
            wire(ref('ConstantPixel',1),ref('AlbedoColor',stage='Texturing_Init'),swizzle='w')])
        p=execute([unused,replacement])
        self.assertEqual(p.state['albedo'],(.2,.3,.4,.7))
        self.assertNotIn('SampleTexture',p.used_nodes)
        self.assertEqual(len(p.report()['elidedWrites']),1)

    def test_partial_replacement_preserves_missing_texture_failure(self):
        unused=dict(nodes=[dict(type='SampleTexture',index=0,parameters=[{}])],links=[
            wire(ref('SampleTexture',variable='rgba'),ref('AlbedoColor',stage='Texturing_Init'))])
        replacement=dict(nodes=[constant((.2,.3,.4),width=3)],links=[
            wire(ref('ConstantPixel3'),ref('AlbedoColor',stage='Texturing_Init'),swizzle='xyz')])
        with self.assertRaisesRegex(UnsupportedGraph,'no path'):
            execute([unused,replacement])

    def test_replacement_cannot_discard_input_consumed_by_intermediate_instance(self):
        sample=dict(nodes=[dict(type='SampleTexture',index=0,parameters=[{}])],links=[
            wire(ref('SampleTexture',variable='rgba'),ref('AlbedoColor',stage='Texturing_Init'))])
        consumer=dict(links=[wire(ref('InputAlbedoColor',stage='Texturing_Init',swizzle='xyz'),
                                  ref('EmissiveColor',stage='Texturing_Init'),swizzle='xyz')])
        replacement=dict(nodes=[constant((.2,.3,.4,.7),width=4)],links=[
            wire(ref('ConstantPixel4'),ref('AlbedoColor',stage='Texturing_Init'),swizzle='xyzw')])
        with self.assertRaisesRegex(UnsupportedGraph,'no path'):
            execute([sample,consumer,replacement])
        # The earlier-stage snapshot is also live when consumed in a later stage.
        consumer['links'][0]['dst']['stage']='PreLighting'
        with self.assertRaisesRegex(UnsupportedGraph,'no path'):
            execute([sample,consumer,replacement])

    def test_replacement_reading_prior_albedo_keeps_texture_and_tint(self):
        sample=dict(nodes=[dict(type='SampleTexture',index=0,parameters=[dict(path='map')])],links=[
            wire(ref('SampleTexture',variable='rgba'),ref('AlbedoColor',stage='Texturing_Init'))])
        tint=dict(nodes=[constant((2.,3.,4.,.5),width=4)],links=[
            wire(ref('InputAlbedoColor',stage='Texturing_Init'),ref('Multiply4'),'a'),
            wire(ref('ConstantPixel4'),ref('Multiply4'),'b'),
            wire(ref('Multiply4'),ref('AlbedoColor',stage='Texturing_Init'),swizzle='xyzw')])
        p=execute([sample,tint],sampler=lambda *a:(.1,.2,.3,.4))
        for a,b in zip(p.state['albedo'],(.2,.6,1.2,.2)):self.assertAlmostEqual(a,b)
        self.assertIn('SampleTexture',p.used_nodes)
        self.assertEqual(p.report()['elidedWrites'],[])

    def test_swizzles_keep_alpha_blue_and_reordered_lanes(self):
        self.assertEqual(swizzle((.1,.2,.3,.4),'bgra'),(.3,.2,.1,.4))
        self.assertEqual(swizzle((.1,.2,.3,.4),'w'),(.4,))
        with self.assertRaises(UnsupportedGraph):swizzle((1,2),'z')

    def test_destination_components_merge_instead_of_picking_first_wire(self):
        graph=dict(nodes=[constant(2),constant(5,1)],links=[
            wire(ref('ConstantPixel'),ref('Multiply2'),'b',swizzle='x'),
            wire(ref('ConstantPixel',1),ref('Multiply2'),'b',swizzle='y'),
            wire(ref('InputUV',stage='UVSetup'),ref('Multiply2'),'a'),
            wire(ref('Multiply2'),ref('UV',stage='UVSetup'))])
        self.assertEqual(execute([graph],inputs={'uv':(3,7)}).state['uv'],(6,35))

    def test_graph_instance_cache_and_parameter_defaults_have_local_scope(self):
        graph=dict(nodes=[constant((2,3,5),width=3,name='tint')],links=[
            wire(ref('InputAlbedoColor',stage='Texturing'),ref('Multiply3'),'a'),
            wire(ref('ConstantPixel3'),ref('Multiply3'),'b'),
            wire(ref('Multiply3'),ref('AlbedoColor',stage='Texturing'),swizzle='xyz')])
        instances=[dict(parent='g0'),dict(parent='g0',custom_parameters=[dict(name='tint',parameters=[dict(value=[7,11,13])])])]
        p=execute([graph],instances=instances)
        self.assertEqual(p.state['albedo'],(14,33,65,1))

    def test_rgba_multiply_and_texture_output_variables(self):
        graph=dict(nodes=[dict(type='SampleTexture',index=0,parameters=[dict(path='map',srgb=True)])],links=[
            wire(ref('SampleTexture',variable='rgba'),ref('Multiply4'),'a'),
            wire(ref('InputVertexColor',stage='VertexInit'),ref('Multiply4'),'b'),
            wire(ref('Multiply4'),ref('AlbedoColor',stage='Texturing_Init'))])
        p=execute([graph],inputs={'vertex_color':(.5,.25,.1,.2)},sampler=lambda *a:(.8,.6,.4,.3))
        for actual,expected in zip(p.state['albedo'],(.4,.15,.04,.06)):self.assertAlmostEqual(actual,expected)
        graph['links'][-1]=wire(ref('SampleTexture',variable='b'),ref('AlbedoColor',stage='Texturing_Init'),swizzle='w')
        self.assertEqual(execute([graph],sampler=lambda *a:(.8,.6,.4,.3)).state['albedo'],(1,1,1,.4))

    def test_stage_order_precedes_material_list_order(self):
        sample=dict(nodes=[dict(type='SampleTexture',index=0,parameters=[dict(path='map')])],links=[
            wire(ref('InputUV',stage='Texturing_Init'),ref('SampleTexture'),'uv'),
            wire(ref('SampleTexture',variable='rgba'),ref('AlbedoColor',stage='Texturing_Init'))])
        uv=dict(nodes=[constant((4,9),width=2)],links=[wire(ref('ConstantPixel2'),ref('UV',stage='UVSetup'))])
        p=execute([sample,uv],sampler=lambda params,uv,lod:(*uv,.3,.7))
        self.assertEqual(p.state['albedo'],(4,9,.3,.7))

    def test_local_transform_displacement_survives_world_transform(self):
        graph=dict(nodes=[constant(3.)],links=[
            wire(ref('ConstantPixel'),ref('VertexPosition',stage='LocalTransform'),swizzle='x')])
        p=execute([graph],inputs={'vertex_position':(1.,2.,3.,1.),'skinned_position':(11.,22.,33.,1.)})
        self.assertEqual(p.state['vertex_position'],(13.,22.,33.,1.))

    def test_identity_vertex_position_write_does_not_require_local_displacement(self):
        class SkinBackend(NumericBackend):
            def world_position_after_local_transform(self, world_position, displacement):
                raise UnsupportedGraph('Local displacement through skin is unsupported')
        for stage in ('VertexInit','LocalTransform'):
            with self.subTest(stage=stage):
                graph=dict(links=[wire(ref('InputVertexPosition',stage=stage),
                                       ref('VertexPosition',stage=stage))])
                backend=SkinBackend({'vertex_position':(1.,2.,3.,1.),
                                     'skinned_position':(11.,22.,33.,1.)})
                p=Program(dict(graphinstances=[dict(parent='g')]),{'g':graph},backend).run()
                self.assertEqual(p.state['vertex_position'],(11.,22.,33.,1.))
                self.assertFalse(p.pre_world_position_output)

    def test_identity_write_keeps_an_earlier_local_displacement(self):
        displaced=dict(nodes=[constant(3.)],links=[
            wire(ref('ConstantPixel'),ref('VertexPosition',stage='VertexInit'),swizzle='x')])
        identity=dict(links=[wire(ref('InputVertexPosition',stage='LocalTransform'),
                                  ref('VertexPosition',stage='LocalTransform'))])
        p=execute([displaced,identity],inputs={'vertex_position':(1.,2.,3.,1.),
                                             'skinned_position':(11.,22.,33.,1.)})
        self.assertTrue(p.pre_world_position_output)
        self.assertEqual(p.state['vertex_position'],(13.,22.,33.,1.))

    def test_world_varyings_follow_transformed_vertices_into_pixel_stages(self):
        graph=dict(nodes=[constant(-5.),constant((0.,1.,0.),width=3)],links=[
            wire(ref('ConstantPixel'),ref('VertexPosition',stage='WorldTransform'),swizzle='z'),
            wire(ref('ConstantPixel3'),ref('VertexNormal',stage='WorldTransform')),
            wire(ref('InputWorldPos',stage='PreLighting'),ref('EmissiveColor',stage='PreLighting')),
            wire(ref('InputWorldNormal',stage='Texturing_Init'),ref('SpecularColor',stage='Texturing_Init'))])
        p=execute([graph],inputs={'skinned_position':(10.,20.,0.,1.),'world_position':(10.,20.,0.)})
        self.assertEqual(p.state['world_position'],(10.,20.,-5.))
        self.assertEqual(p.state['emissive'],(10.,20.,-5.))
        self.assertEqual(p.state['specular'],(0.,1.,0.))
        p=execute([dict(links=[wire(ref('InputWorldPos',stage='PreLighting'),
                                 ref('EmissiveColor',stage='PreLighting'))])],
                  inputs={'world_position':(1.,2.,3.)})
        self.assertEqual(p.state['emissive'],(1.,2.,3.))

    def test_local_transform_state_is_not_reset_without_world_input(self):
        graph=dict(nodes=[constant(3.)],links=[
            wire(ref('ConstantPixel'),ref('VertexPosition',stage='LocalTransform'),swizzle='x')])
        p=execute([graph],inputs={'vertex_position':(1.,2.,3.,1.)})
        self.assertEqual(p.state['vertex_position'],(3.,2.,3.,1.))

    def test_local_transform_weight_scales_object_translation(self):
        graph=dict(nodes=[constant(0.)],links=[
            wire(ref('ConstantPixel'),ref('VertexPosition',stage='LocalTransform'),swizzle='w')])
        p=execute([graph],inputs={'vertex_position':(1.,2.,3.,1.),'skinned_position':(11.,22.,33.,1.),
                                  'ModelOrigin':(10.,20.,30.)})
        self.assertEqual(p.state['vertex_position'],(1.,2.,3.,0.))

    def test_null_defaultgraph_is_an_empty_material_settings_object(self):
        graph=dict(nodes=[constant(.75)],links=[
            wire(ref('ConstantPixel'),ref('AlbedoColor',stage='Texturing'),swizzle='w')])
        material=dict(defaultgraph=None,graphinstances=[dict(parent='g')])
        p=Program(material,{'g':graph},NumericBackend()).run()
        self.assertEqual(p.state['albedo'][3],.75)

    def test_sink_lane_writes_read_same_immutable_input_snapshot(self):
        graph=dict(nodes=[constant(.2)],links=[
            wire(ref('ConstantPixel'),ref('AlbedoColor',stage='Texturing'),swizzle='w'),
            wire(ref('InputAlbedoColor',stage='Texturing',swizzle='w'),ref('AlbedoColor',stage='Texturing'),swizzle='xyz')])
        p=execute([graph],inputs={'albedo':(1,2,3,.8)})
        self.assertEqual(p.state['albedo'],(.8,.8,.8,.2))

    def test_explicit_empty_override_is_zero_missing_override_uses_graph_default(self):
        graph=dict(nodes=[constant(3,name='gain')],links=[wire(ref('ConstantPixel'),ref('AlbedoColor',stage='Texturing'),swizzle='xyz')])
        self.assertEqual(execute([graph]).state['albedo'],(3,3,3,1))
        self.assertEqual(execute([graph],instances=[dict(parent='g0',custom_parameters=[dict(name='gain',parameters=[{}])])]).state['albedo'],(0,0,0,1))

    def test_unknown_reachable_nodes_and_cycles_fail_instead_of_becoming_white(self):
        graph=dict(nodes=[],links=[wire(ref('Unknown'),ref('AlbedoColor',stage='Texturing'))])
        with self.assertRaisesRegex(UnsupportedGraph,'Unknown'):execute([graph])
        graph['links']=[wire(ref('Multiply'),ref('Multiply'),'a'),wire(ref('Multiply'),ref('AlbedoColor',stage='Texturing'))]
        with self.assertRaisesRegex(UnsupportedGraph,'cycle'):execute([graph])

    def test_unbound_texture_fails_without_inventing_a_white_sample(self):
        for kind in ('SampleTexture','LookUpTexture'):
            graph=dict(nodes=[dict(type=kind,index=0,parameters=[{}])],links=[
                wire(ref(kind,variable='rgba' if kind=='SampleTexture' else 'rgb'),
                     ref('AlbedoColor',stage='Texturing'),swizzle='xyz')])
            with self.subTest(kind=kind),self.assertRaisesRegex(UnsupportedGraph,'no path'):
                execute([graph])

    def test_vector_assignment_preserves_other_lanes(self):
        self.assertEqual(assign((1,2,3,4),(8,9),'xz'),(8,2,9,4))

    def test_fit_range_extrapolates_and_zero_span_uses_divisor_one(self):
        graph=dict(nodes=[dict(type='FitRange',index=0,parameters=[dict(value=x) for x in (0,1,2,4)])],links=[
            wire(ref('InputVertexColor',stage='VertexInit',swizzle='w'),ref('FitRange'),'value'),
            wire(ref('FitRange'),ref('AlbedoColor',stage='Texturing'),swizzle='w')])
        self.assertEqual(execute([graph],inputs={'vertex_color':(1,1,1,2)}).state['albedo'][3],6)
        graph['nodes'][0]['parameters'][1]['value']=0
        self.assertEqual(execute([graph],inputs={'vertex_color':(1,1,1,2)}).state['albedo'][3],6)

    def test_if_keeps_lesser_equal_greater_arms_and_has_no_comparison_epsilon(self):
        graph=dict(nodes=[constant(.5),constant(.17,1),constant(.53,2),constant(.91,3)],links=[
            wire(ref('InputVertexColor',stage='VertexInit',swizzle='w'),ref('If'),'a'),
            wire(ref('ConstantPixel'),ref('If'),'b'),
            wire(ref('ConstantPixel',1),ref('If'),'lesser'),
            wire(ref('ConstantPixel',2),ref('If'),'equals'),
            wire(ref('ConstantPixel',3),ref('If'),'greater'),
            wire(ref('If'),ref('AlbedoColor',stage='Texturing'),swizzle='w')])
        for alpha,expected in ((.2,.17),(.5,.53),(.8,.91),(.5-1e-8,.17),(.5+1e-8,.91)):
            with self.subTest(alpha=alpha):
                result=execute([graph],inputs={'vertex_color':(1.,1.,1.,alpha)})
                self.assertEqual(result.state['albedo'],(1.,1.,1.,expected))

    def test_remap_hue_absent_parameters_keep_neutral_preview_defaults_and_alpha(self):
        graph=dict(nodes=[dict(type='RemapHue',index=0)],links=[
            wire(ref('InputAlbedoColor',stage='Texturing',swizzle='xyz'),ref('RemapHue'),'color_map'),
            wire(ref('RemapHue'),ref('AlbedoColor',stage='Texturing'),swizzle='xyz')])
        color=(2.,-.5,.25,.37)
        result=execute([graph],inputs={'albedo':color}).state['albedo']
        for actual,want in zip(result,color):self.assertAlmostEqual(actual,want,places=14)

    def test_remap_hue_override_retains_source_rotation_constants(self):
        graph=dict(nodes=[dict(type='RemapHue',index=0,parameters=[{},{},{}],custom_parameter='tint')],links=[
            wire(ref('InputAlbedoColor',stage='Texturing',swizzle='xyz'),ref('RemapHue'),'color_map'),
            wire(ref('RemapHue'),ref('AlbedoColor',stage='Texturing'),swizzle='xyz')])
        instance=dict(parent='g0',custom_parameters=[dict(name='tint',parameters=[
            dict(value=120.),dict(value=.5),dict(value=.5)])])
        result=execute([graph],instances=[instance],inputs={'albedo':(1.,0.,0.,.3)})
        # The source uses 3.1425 and .57735, so this is close to green, with
        # small nonzero red/blue and an unclamped negative red component.
        expected=(-.0003496432041092401,.9999991785765663,.00034906538913204166,.3)
        for actual,want in zip(result.state['albedo'],expected):self.assertAlmostEqual(actual,want,places=12)

    def test_remap_hue_input_uses_wires_and_leaves_hdr_values_unclamped(self):
        graph=dict(nodes=[constant(0.),constant(1.,1),constant(.75,2)],links=[
            wire(ref('ConstantPixel'),ref('RemapHueInput'),'hue'),
            wire(ref('ConstantPixel',1),ref('RemapHueInput'),'saturation'),
            wire(ref('ConstantPixel',2),ref('RemapHueInput'),'brightness'),
            wire(ref('InputAlbedoColor',stage='Texturing',swizzle='xyz'),ref('RemapHueInput'),'color_map'),
            wire(ref('RemapHueInput'),ref('AlbedoColor',stage='Texturing'),swizzle='xyz')])
        result=execute([graph],inputs={'albedo':(2.,-1.,.5,.4)})
        for actual,want in zip(result.state['albedo'],(4.432,-1.568,1.432,.4)):
            self.assertAlmostEqual(actual,want)

    def test_remap_hue_zero_saturation_uses_source_luma_weights(self):
        graph=dict(nodes=[dict(type='RemapHue',index=0,parameters=[
            dict(value=0.),dict(value=0.),dict(value=0.)])],links=[
            wire(ref('InputAlbedoColor',stage='Texturing',swizzle='xyz'),ref('RemapHue'),'color_map'),
            wire(ref('RemapHue'),ref('AlbedoColor',stage='Texturing'),swizzle='xyz')])
        result=execute([graph],inputs={'albedo':(2.,-1.,.5,.6)})
        for actual,want in zip(result.state['albedo'],(-.932,-.932,-.932,.6)):
            self.assertAlmostEqual(actual,want)

    def test_muddle_uses_custom_uniforms_and_two_lane_uv_formula(self):
        graph=dict(nodes=[dict(type='Muddle',index=0,parameters=[
            {'value':[2.,-3.]},{'value':4.},{'value':.2}],custom_parameter='MuddleParams')],links=[
            wire(ref('InputUV',stage='UVSetup'),ref('Muddle'),'in_uv'),
            wire(ref('Muddle'),ref('UV',stage='UVSetup'))])
        overrides=[dict(name='MuddleParams',parameters=[
            {'value':[1.5,2.25]},{'value':2.},{'value':.4}])]
        p=execute([graph],instances=[dict(parent='g0',custom_parameters=overrides)],
                  inputs={'uv':(.2,.4),'Time':(.5,)})
        expected=(.2+math.sin(.2*2.+1.5*.5)*(.4/2.),
                  .4+math.cos(.4*2.+2.25*.5)*(.4/2.))
        for actual,want in zip(p.state['uv'],expected):self.assertAlmostEqual(actual,want)

    def test_muddle_input_uses_wired_uniforms_and_zero_frequency_stays_finite(self):
        graph=dict(nodes=[constant((0.,0.),index=0,width=2),constant(0.,index=1),
                          constant(.2,index=2),dict(type='MuddleInput',index=0)],links=[
            wire(ref('InputUV',stage='UVSetup'),ref('MuddleInput'),'in_uv'),
            wire(ref('ConstantPixel2'),ref('MuddleInput'),'uv_scale'),
            wire(ref('ConstantPixel',1),ref('MuddleInput'),'freq'),
            wire(ref('ConstantPixel',2),ref('MuddleInput'),'intensity'),
            wire(ref('MuddleInput'),ref('UV',stage='UVSetup'))])
        p=execute([graph],inputs={'uv':(0.,0.),'Time':(1.,)})
        self.assertAlmostEqual(p.state['uv'][0],0.)
        self.assertAlmostEqual(p.state['uv'][1],2_000_000.)
        self.assertTrue(all(math.isfinite(lane) for lane in p.state['uv']))

    def test_muddle3_uses_custom_parameters_and_three_lane_position_normal(self):
        graph=dict(nodes=[dict(type='Muddle3',index=0,parameters=[
            {'value':.5},{'value':30.},{'value':.1},{'value':.1}],custom_parameter='MuddlePos')],links=[
            wire(ref('InputVertexPosition',stage='LocalTransform',swizzle='xyz'),ref('Muddle3'),'in_pos'),
            wire(ref('InputVertexNormal',stage='LocalTransform'),ref('Muddle3'),'normal'),
            wire(ref('Muddle3'),ref('VertexPosition',stage='LocalTransform'),swizzle='xyz'),
            wire(ref('InputVertexPosition',stage='LocalTransform',swizzle='w'),
                 ref('VertexPosition',stage='LocalTransform'),swizzle='w')])
        overrides=[dict(name='MuddlePos',parameters=[
            {'value':2.},{'value':.5},{'value':.25},{'value':.75}])]
        start=(.2,-.4,.8);normal=(0.,1.,0.);time=.3
        p=execute([graph],instances=[dict(parent='g0',custom_parameters=overrides)],
                  inputs={'vertex_position':(*start,1.),'vertex_normal':normal,'Time':(time,)})
        sine=tuple(math.sin(position*2.+time*.5) for position in start)
        normal_offset=tuple(sum(sine)*lane for lane in normal)
        delta=tuple((a+(b-a)*.75)*.25 for a,b in zip(sine,normal_offset))
        expected=tuple(position+offset for position,offset in zip(start,delta))
        for actual,want in zip(p.state['vertex_position'][:3],expected):self.assertAlmostEqual(actual,want)
        self.assertEqual(p.state['vertex_position'][3],1.)

    def test_lookup_texture_uses_source_alpha_scale_lod_and_rgb_multiplier(self):
        graph=dict(nodes=[dict(type='LookUpTexture',index=0,parameters=[{'srgb':True},{},{},{}],
                               custom_parameter='params')],links=[
            wire(ref('InputAlbedoColor',stage='PreLighting'),ref('LookUpTexture'),'source_albedo'),
            wire(ref('LookUpTexture',variable='rgb'),ref('AlbedoColor',stage='PreLighting'))])
        overrides=[dict(name='params',parameters=[{'path':'lookup.png','srgb':True},{},
                                                   {'value':2.},{'value':1.6}])]
        calls=[]
        def sampler(parameters,uv,lod):
            calls.append((parameters,uv,lod))
            return (.1,.2,.3,.4)
        p=execute([graph],instances=[dict(parent='g0',custom_parameters=overrides)],
                  inputs={'albedo':(.2,.4,.6,.8)},sampler=sampler)
        self.assertEqual(p.state['albedo'],(.2,.4,.6,.4))
        self.assertEqual(calls[0][0]['path'],'lookup.png')
        self.assertAlmostEqual(calls[0][1][0],.975)
        self.assertEqual(calls[0][1][1],0.)
        self.assertEqual(calls[0][2],-.5)
        # The declared output is float4 despite its name. Only an explicit
        # swizzle reduces it; the fragment never assigns its separate a port.
        graph['links'][-1]['src']['swizzle']='rgb'
        p=execute([graph],instances=[dict(parent='g0',custom_parameters=overrides)],
                  inputs={'albedo':(.2,.4,.6,.8)},sampler=sampler)
        self.assertEqual(p.state['albedo'],(.2,.4,.6,.8))
        graph['links'][-1]['src']=ref('LookUpTexture',variable='a')
        with self.assertRaisesRegex(UnsupportedGraph,"LookUpTexture output 'a'"):
            execute([graph],instances=[dict(parent='g0',custom_parameters=overrides)],sampler=sampler)

    def test_muddle_tex_keeps_native_frequency_and_intensity_parameter_order(self):
        graph=dict(nodes=[dict(type='MuddleTex',parameters=[dict(path='flow.png'),{},
            dict(value=2.),dict(value=(0.,0.)),dict(value=.1)])],links=[
            wire(ref('InputUV',stage='UVSetup'),ref('MuddleTex'),'in_uv'),
            wire(ref('MuddleTex',variable='out_uv'),ref('UV',stage='UVSetup'))])
        calls=[]
        def sampler(parameters,uv,lod):
            calls.append(uv)
            return (*uv,0.,1.)
        p=execute([graph],inputs={'uv':(.2,.3)},sampler=sampler)
        self.assertEqual(calls,[(.4,.6)])
        for actual,want in zip(p.state['uv'],(.19,.31)):self.assertAlmostEqual(actual,want)
        graph['nodes'][0]['parameters'][3]['value']=(.1,-.2)
        graph['nodes'].append(constant(.25))
        graph['links'].append(wire(ref('ConstantPixel'),ref('MuddleTex'),'variance'))
        calls.clear()
        p=execute([graph],inputs={'uv':(.2,.3),'Time':(2.,)},sampler=sampler)
        for actual,want in zip(calls[0],(.85,.45)):self.assertAlmostEqual(actual,want)
        for actual,want in zip(p.state['uv'],(.235,.295)):self.assertAlmostEqual(actual,want)

    def test_smooth_curve_stays_finite_at_runtime_high_steepness(self):
        p=Program({}, {}, NumericBackend())
        for center in (0.,.01,.5,.85,.995,1.):
            for steepness in (0.,.95,.995,1.):
                for x in (0.,.01,.5,.85,1.):
                    result,=p.smooth((x,),(center,),(steepness,))
                    self.assertTrue(0<=result<=1,(center,steepness,x,result))
        self.assertAlmostEqual(p.smooth((.5,),(.5,),(.995,))[0],.5)


class VertexFadeStageTests(unittest.TestCase):
    def test_native_vertex_stage_order_and_unanchored_fallback(self):
        self.assertEqual(len(VERTEX_STAGES),17)
        self.assertEqual([VERTEX_STAGES[i] for i in (0,2,6,13,16)],
                         ['VertexInit','LocalTransform','WorldTransform','VertexOutput','VertexOutput_Pass'])
        graph=dict(nodes=[dict(type='ConstantVertex',index=0,parameters=[dict(value=.3)])],
                   links=[wire(ref('ConstantVertex'),ref('OutputVertexFade'),'in_fade')])
        self.assertEqual(output_vertex_fade_stage(graph),'VertexOutput_Pass')
        p=execute([graph])
        self.assertEqual(p.state['vertex_fade'],(.3,))
        self.assertEqual(p.trace,[dict(stage='VertexOutput_Pass',graph='g0',channels=['vertex_fade'])])

    def test_inherits_latest_input_stage_through_all_arithmetic_nodes(self):
        graph=dict(links=[
            wire(ref('InputVertexPosition',stage='VertexInit',swizzle='x'),ref('Add'),'a'),
            wire(ref('InputVertexPosition',stage='LocalTransform',swizzle='x'),ref('Add'),'b'),
            wire(ref('Add'),ref('Multiply'),'a'),
            wire(ref('InputVertexPosition',stage='WorldTransform',swizzle='x'),ref('Multiply'),'b'),
            wire(ref('Multiply'),ref('OutputVertexFade'),'in_fade')])
        self.assertEqual(output_vertex_fade_stage(graph),'WorldTransform')
        p=execute([graph],inputs={'vertex_position':(2.,0.,0.,1.),'skinned_position':(7.,0.,0.,1.)})
        self.assertEqual(p.state['vertex_fade'],(28.,))
        self.assertEqual(p.trace[-1]['stage'],'WorldTransform')

    def test_keeps_same_kind_index_input_snapshots_distinct(self):
        graph=dict(nodes=[dict(type='ConstantFloat',index=0,parameters=[dict(value=7.)])],links=[
            wire(ref('ConstantFloat'),ref('VertexPosition',stage='LocalTransform'),swizzle='x'),
            wire(ref('InputVertexPosition',stage='WorldTransform',swizzle='x'),ref('Subtract'),'a'),
            wire(ref('InputVertexPosition',stage='VertexInit',swizzle='x'),ref('Subtract'),'b'),
            wire(ref('Subtract'),ref('OutputVertexFade'),'in_fade')])
        p=execute([graph],inputs={'vertex_position':(2.,0.,0.,1.)})
        self.assertEqual(output_vertex_fade_stage(graph),'WorldTransform')
        self.assertEqual(p.state['vertex_fade'],(5.,))
        self.assertEqual(p.snapshots[0,'VertexInit']['vertex_position'][0],2.)
        self.assertEqual(p.snapshots[0,'WorldTransform']['vertex_position'][0],7.)

    def test_vertex_init_and_explicit_writer_stage_are_preserved(self):
        graph=dict(links=[wire(ref('InputVertexPosition',stage='VertexInit',swizzle='x'),
                               ref('OutputVertexFade'),'in_fade')])
        self.assertEqual(output_vertex_fade_stage(graph),'VertexInit')
        graph['links'][0]['dst']['stage']='VertexOutput'
        self.assertEqual(output_vertex_fade_stage(graph,graph['links'][0]['dst']),'VertexOutput')
        p=execute([graph],inputs={'vertex_position':(2.,0.,0.,1.),'skinned_position':(7.,0.,0.,1.)})
        self.assertEqual(p.state['vertex_fade'],(2.,))
        self.assertEqual(p.trace[-1]['stage'],'VertexOutput')

    def test_explicit_arithmetic_stage_uses_only_matching_node_identity(self):
        graph=dict(links=[
            wire(ref('InputVertexPosition',stage='LocalTransform',swizzle='x'),
                 ref('Dummy',stage='LocalTransform'),'in_value'),
            wire(ref('InputVertexPosition',stage='WorldTransform',swizzle='x'),
                 ref('Dummy',stage='WorldTransform'),'in_value'),
            wire(ref('Dummy',stage='LocalTransform'),ref('OutputVertexFade'),'in_fade')])
        self.assertEqual(output_vertex_fade_stage(graph),'LocalTransform')
        p=execute([graph],inputs={'vertex_position':(2.,0.,0.,1.),'skinned_position':(7.,0.,0.,1.)})
        self.assertEqual(p.state['vertex_fade'],(2.,))

    def test_resolution_is_graph_local_and_does_not_modify_source(self):
        import copy
        early=dict(links=[wire(ref('InputVertexPosition',stage='VertexInit',swizzle='x'),
                               ref('OutputVertexFade'),'in_fade')])
        late=dict(links=[wire(ref('InputVertexPosition',stage='WorldTransform',swizzle='x'),
                              ref('OutputVertexFade'),'in_fade')])
        original=copy.deepcopy([early,late])
        p=execute([early,late],inputs={'vertex_position':(2.,0.,0.,1.),'skinned_position':(7.,0.,0.,1.)})
        self.assertEqual([r['stage'] for r in p.trace],['VertexInit','WorldTransform'])
        self.assertEqual([early,late],original)

    def test_rejects_unknown_pixel_future_and_cross_stage_arithmetic_dependencies(self):
        cases=[ref('UnknownFormula'),ref('InputWorldPos',stage='PreLighting'),
               ref('ConstantPixel'),ref('InputVertexPosition',stage='UnknownStage')]
        for source in cases:
            with self.subTest(source=source),self.assertRaisesRegex(UnsupportedGraph,'unsupported vertex'):
                output_vertex_fade_stage(dict(links=[wire(source,ref('OutputVertexFade'))]))
        future=dict(links=[wire(ref('InputVertexPosition',stage='WorldTransform'),
                                ref('OutputVertexFade',stage='VertexInit'))])
        with self.assertRaisesRegex(UnsupportedGraph,'future vertex'):
            output_vertex_fade_stage(future,future['links'][0]['dst'])
        cross=dict(links=[wire(ref('One',stage='VertexInit'),ref('Add'),'a'),
                         wire(ref('InputVertexPosition',stage='WorldTransform',swizzle='x'),ref('Add'),'b'),
                         wire(ref('Add'),ref('OutputVertexFade'))])
        with self.assertRaisesRegex(UnsupportedGraph,'cross-stage arithmetic'):
            output_vertex_fade_stage(cross)

    def test_rejects_dependency_cycles(self):
        graph=dict(links=[wire(ref('Add'),ref('Multiply'),'a'),
                          wire(ref('Multiply'),ref('Add'),'a'),
                          wire(ref('Add'),ref('OutputVertexFade'))])
        with self.assertRaisesRegex(UnsupportedGraph,'Graph cycle'):
            output_vertex_fade_stage(graph)

    def test_explicit_arithmetic_cannot_hide_unqualified_pixel_wires(self):
        graph=dict(links=[wire(ref('InputWorldPos'),ref('Dummy'),'in_value'),
                          wire(ref('Dummy',stage='WorldTransform'),ref('OutputVertexFade'))])
        with self.assertRaisesRegex(UnsupportedGraph,'unsupported vertex dependency'):
            output_vertex_fade_stage(graph)
        graph['links'][0]=wire(ref('InputVertexPosition',stage='WorldTransform'),
                                ref('Dummy',stage='WorldTransform'),'in_value')
        graph['links'][1]['src'].pop('stage')
        with self.assertRaisesRegex(UnsupportedGraph,'ambiguous arithmetic stage'):
            output_vertex_fade_stage(graph)

    def test_deferred_surface_backend_leaves_writer_validation_to_live_planner(self):
        class DeferredBackend(NumericBackend):
            vertex_fade_outputs_deferred=True
        graph=dict(links=[wire(ref('UnknownFormula'),ref('OutputVertexFade'))])
        p=Program(dict(graphinstances=[dict(parent='g')]),{'g':graph},DeferredBackend()).run()
        self.assertEqual(p.trace,[])


class AmbientLightingTests(unittest.TestCase):
    @staticmethod
    def graph(parameters=None,stage='Lighting_Calc'):
        node=dict(type='AddAmbientLighting',index=0,custom_parameter='ambient')
        if parameters is not None:node['parameters']=parameters
        return dict(nodes=[node],links=[
            wire(ref('InputAlbedoColor',stage=stage),ref('AddAmbientLighting'),'in_albedo'),
            wire(ref('AddAmbientLighting',variable='out_albedo'),ref('AlbedoColor',stage=stage))])

    def test_ambient_accumulates_diffuse_and_preserves_rgba(self):
        albedo=(.2,.4,.8,.3)
        p=execute([self.graph([dict(value=(.5,.25,2.,9.))])],inputs={'albedo':albedo,'diffuse':(8.,8.,8.)})
        self.assertEqual(p.state['albedo'],albedo)
        self.assertEqual(p.state['diffuse'],(.1,.1,1.6))
        self.assertEqual(p.state['emissive'],(0.,0.,0.))
        self.assertEqual(p.report()['diffuseContributions'],[dict(stage='Lighting_Calc',graph='g0',
                                                               instance=0,nodeIndex=0)])

    def test_ambient_ignores_uniform_alpha_and_albedo_alpha(self):
        for opacity in (0.,.5,1.):
            for ambient_alpha in (-10.,0.,100.):
                with self.subTest(opacity=opacity,ambient_alpha=ambient_alpha):
                    p=execute([self.graph([dict(value=(2.,3.,4.,ambient_alpha))])],
                              inputs={'albedo':(.5,.5,.5,opacity)})
                    self.assertEqual(p.state['diffuse'],(1.,1.5,2.))
                    self.assertEqual(p.state['albedo'][3],opacity)

    def test_ambient_missing_and_empty_parameters_use_native_zero(self):
        for parameters in (None,[],[{}]):
            with self.subTest(parameters=parameters):
                p=execute([self.graph(parameters)],inputs={'albedo':(.2,.3,.4,.5)})
                self.assertEqual(p.state['diffuse'],(0.,0.,0.))
                self.assertEqual(p.state['albedo'],(.2,.3,.4,.5))

    def test_ambient_instance_parameters_preserve_serialized_values(self):
        graph=self.graph([dict(value=(1.,1.,1.,1.))])
        overrides=[dict(name='ambient',parameters=[dict(value=(.1,.25,.75,0.),srgb=True)])]
        p=execute([graph],instances=[dict(parent='g0',custom_parameters=overrides)],
                  inputs={'albedo':(.5,.5,.5,.5)})
        self.assertEqual(p.state['diffuse'],(.05,.125,.375))

    def test_ambient_fanout_executes_side_effect_once(self):
        graph=self.graph([dict(value=(.1,.2,.3,0.))])
        graph['links'].append(wire(ref('AddAmbientLighting',variable='out_albedo',swizzle='xyz'),
                                   ref('EmissiveColor',stage='Lighting_Calc')))
        p=execute([graph],inputs={'albedo':(2.,3.,4.,.5)})
        for actual,want in zip(p.state['diffuse'],(.2,.6,1.2)):self.assertAlmostEqual(actual,want)
        self.assertEqual(p.state['emissive'],(2.,3.,4.))
        self.assertEqual(len(p.diffuse_contributions),1)

    def test_ambient_distinct_nodes_accumulate_using_immutable_inputs(self):
        graph=self.graph([dict(value=(.1,.2,.3,0.))])
        graph['nodes'].append(dict(type='AddAmbientLighting',index=1,parameters=[dict(value=(.4,.3,.2,0.))]))
        graph['links'] += [
            wire(ref('InputAlbedoColor',stage='Lighting_Calc'),ref('AddAmbientLighting',1),'in_albedo'),
            wire(ref('AddAmbientLighting',1,variable='out_albedo'),ref('AlbedoColor',stage='Lighting_Calc'))]
        p=execute([graph],inputs={'albedo':(2.,4.,6.,.5)})
        self.assertEqual(p.state['diffuse'],(1.,2.,3.))
        self.assertEqual(p.state['albedo'],(2.,4.,6.,.5))
        self.assertEqual([c['nodeIndex'] for c in p.diffuse_contributions],[0,1])

    def test_ambient_repeated_graph_instances_accumulate_separately(self):
        graph=self.graph([dict(value=(.5,.5,.5,0.))])
        instances=[dict(parent='g0'),dict(parent='g0',custom_parameters=[
            dict(name='ambient',parameters=[dict(value=(.25,.5,1.,0.))])])]
        p=execute([graph],instances=instances,inputs={'albedo':(2.,4.,6.,.7)})
        self.assertEqual(p.state['diffuse'],(1.5,4.,9.))
        self.assertEqual([c['instance'] for c in p.diffuse_contributions],[0,1])

    def test_ambient_overwritten_albedo_write_retains_diffuse_side_effect(self):
        ambient=self.graph([dict(value=(.25,.5,1.,0.))])
        replace=dict(nodes=[constant((.8,.7,.6,.2),width=4)],links=[
            wire(ref('ConstantPixel4'),ref('AlbedoColor',stage='Lighting_Calc'),swizzle='xyzw')])
        p=execute([ambient,replace],inputs={'albedo':(2.,4.,6.,.7)})
        self.assertEqual(p.state['albedo'],(.8,.7,.6,.2))
        self.assertEqual(p.state['diffuse'],(.5,2.,6.))
        self.assertEqual(p.elided_writes,[])

    def test_ambient_rejects_unproven_stages_and_cross_stage_reads(self):
        for stage in ('VertexInit','PreLighting','PixelOutput_Calc','UnknownStage'):
            with self.subTest(stage=stage),self.assertRaisesRegex(UnsupportedGraph,'requires Lighting_Calc'):
                execute([self.graph([dict(value=(1.,1.,1.,0.))],stage=stage)])
        graph=self.graph([dict(value=(1.,1.,1.,0.))])
        graph['links'][-1]['src']['stage']='Texturing'
        with self.assertRaisesRegex(UnsupportedGraph,'cross-stage'):
            execute([graph])

    def test_ambient_does_not_expose_unimplemented_diffuse_input(self):
        graph=self.graph([dict(value=(1.,1.,1.,0.))])
        graph['links'].append(wire(ref('InputDiffuseColor'),ref('EmissiveColor',stage='Lighting_Calc')))
        with self.assertRaisesRegex(UnsupportedGraph,'InputDiffuseColor'):
            execute([graph])


if __name__=='__main__':unittest.main()
