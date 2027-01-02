import copy
import json
from pathlib import Path
import tempfile
import unittest

from vfxbridge.effect_graph import NumericBackend,Program,UnsupportedGraph
from vfxbridge.effect_vertex_plan import geometry_vertex_fade,restore_geometry_vertex_fade
from vfxbridge.effect_varying import static_vertex_fade


def ref(kind,index=0,**extra):return dict(type=kind,index=index,variable='output',**extra)
def wire(source,target,variable='input',**extra):
    return dict(src=source,dst=dict(type=target,index=0,variable=variable,**extra))
def constant(value,kind='ConstantVertex',index=0,**extra):
    return dict(type=kind,index=index,parameters=[dict(value=value)],**extra)
def doc(*names):return dict(graphinstances=[dict(parent=name) for name in names])
def fade(source):return dict(nodes=[],links=[wire(source,'OutputVertexFade')])


class GeometryVertexPlanTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.texture=Path(self.temp.name)/'texture.bin';self.texture.write_bytes(b'prepared texture v1')
        self.textures={'texture.dds':str(self.texture)}

    def sample_graph(self):
        return dict(nodes=[dict(type='SampleTextureLod',index=0,parameters=[dict(path='texture.dds')])],links=[
            wire(ref('InputVertexUV',stage='WorldTransform'),'SampleTextureLod','uv'),
            wire(ref('SampleTextureLod',swizzle='r'),'OutputVertexFade')])

    def plan(self,graph,**kwargs):
        return geometry_vertex_fade(doc('g'),{'g':graph},self.textures,consumed=True,**kwargs)

    def evaluate(self,plan,**inputs):
        defaults=dict(vertex_uv=(.2,.4),uv=(.2,.4),vertex_color=(.3,.4,.5,.6),
                      vertex_position=(1.,2.,3.,1.),skinned_position=(10.,20.,30.,1.),Time=(.7,))
        defaults.update(inputs)
        backend=NumericBackend(defaults,sampler=lambda parameters,uv,lod:(uv[0],uv[1],0.,1.))
        return Program(plan.document,plan.graphs,backend).run(stages=plan.stages).state['vertex_fade'][0]

    def test_unconsumed_unknown_is_lazy_and_no_writer_is_native_zero(self):
        self.assertIsNone(geometry_vertex_fade(doc('missing'),{},consumed=False))
        self.assertIsNone(self.plan(dict(nodes=[],links=[wire(ref('UnknownFormula'),'AlbedoColor')])) )

    def test_pure_static_proof_preserves_source_and_existing_bake(self):
        graph=fade(ref('ConstantVertex'));graph['nodes']=[constant(.3)]
        original=copy.deepcopy(graph);plan=self.plan(graph)
        self.assertTrue(plan.is_static);self.assertEqual(graph,original)
        self.assertEqual(static_vertex_fade(doc('g'),{'g':graph}).evaluate((1.,2.,3.)),.3)
        self.assertEqual(restore_geometry_vertex_fade(json.loads(json.dumps(plan.payload()))),plan)

    def test_static_dead_dynamic_writes_remain_elided(self):
        graph=dict(nodes=[constant(.4)],links=[wire(ref('Time'),'OutputVertexFade'),
                    wire(ref('CameraPos'),'VertexPosition',stage='VertexInit'),
                    wire(ref('ConstantVertex'),'OutputVertexFade')])
        plan=self.plan(graph)
        self.assertTrue(plan.is_static);self.assertNotIn('CameraPos',str(plan.payload()))
        self.assertNotIn('Time',str(plan.graphs))

    def test_final_live_time_uses_dynamic_clock_without_freezing(self):
        plan=self.plan(fade(ref('Time')))
        self.assertFalse(plan.is_static);self.assertTrue(plan.requirements['time'])
        self.assertEqual(self.evaluate(plan,Time=(2.3,)),2.3)
        self.assertEqual(self.evaluate(plan,Time=(4.7,)),4.7)

    def test_dead_unknown_fade_and_unread_position_do_not_block_live_time(self):
        graph=dict(nodes=[],links=[wire(ref('UnknownFormula'),'OutputVertexFade'),
                    wire(ref('Time'),'OutputVertexFade'),
                    wire(ref('UnknownGeometry'),'VertexPosition',stage='LocalTransform')])
        plan=self.plan(graph)
        self.assertEqual(self.evaluate(plan),.7)
        self.assertNotIn('Unknown',str(plan.payload()))
        self.assertNotIn('bind_position',plan.requirements)

    def test_initial_world_position_is_transformed_rigid_bind_data(self):
        plan=self.plan(fade(ref('InputVertexPosition',stage='WorldTransform',swizzle='x')))
        self.assertFalse(plan.is_static);self.assertTrue(plan.requirements['model_transform'])
        self.assertTrue(plan.requirements['bind_position']);self.assertEqual(self.evaluate(plan),10.)

    def test_same_instance_uv_writes_read_immutable_input_snapshot(self):
        move=dict(nodes=[constant((1.,2.),'ConstantVertex2')],links=[
            wire(ref('InputVertexUV',stage='WorldTransform'),'Add2','a'),
            wire(ref('ConstantVertex2'),'Add2','b'),
            wire(ref('Add2'),'VertexUV',stage='WorldTransform')])
        sample=self.sample_graph()
        separate=geometry_vertex_fade(doc('move','sample'),{'move':move,'sample':sample},self.textures,consumed=True)
        combined=self.plan(dict(nodes=move['nodes']+sample['nodes'],links=move['links']+sample['links']))
        self.assertAlmostEqual(self.evaluate(separate),1.2)
        self.assertAlmostEqual(self.evaluate(combined),.2)
        self.assertEqual(len(separate.graphs),2);self.assertEqual(len(combined.graphs),1)

    def test_explicit_input_snapshots_with_same_type_and_index_stay_distinct(self):
        seed=dict(nodes=[constant((2.,)*4,'ConstantVertex4')],links=[
            wire(ref('ConstantVertex4'),'VertexColor',stage='VertexInit')])
        both=dict(nodes=[constant((7.,)*4,'ConstantVertex4')],links=[
            wire(ref('ConstantVertex4'),'VertexColor',stage='LocalTransform'),
            wire(ref('InputVertexColor',stage='WorldTransform',swizzle='x'),'Subtract','a'),
            wire(ref('InputVertexColor',stage='LocalTransform',swizzle='x'),'Subtract','b'),
            wire(ref('Subtract'),'OutputVertexFade')])
        plan=geometry_vertex_fade(doc('seed','both'),{'seed':seed,'both':both},consumed=True,particle=True)
        self.assertEqual(self.evaluate(plan),5.)

    def test_distinct_lanes_of_one_input_snapshot_keep_both_prior_writers(self):
        seed=dict(nodes=[constant(2.),constant(3.,index=1)],links=[
            wire(ref('ConstantVertex'),'VertexColor',stage='VertexInit',swizzle='x'),
            wire(ref('ConstantVertex',1),'VertexColor',stage='VertexInit',swizzle='y')])
        read=dict(nodes=[],links=[
            wire(ref('InputVertexColor',stage='WorldTransform',swizzle='x'),'Add','a'),
            wire(ref('InputVertexColor',stage='WorldTransform',swizzle='y'),'Add','b'),
            wire(ref('Add'),'OutputVertexFade')])
        plan=geometry_vertex_fade(doc('seed','read'),{'seed':seed,'read':read},consumed=True)
        self.assertEqual(self.evaluate(plan),5.)
        self.assertNotIn('particle_color',plan.requirements)

    def test_particle_color_has_explicit_source_gate(self):
        graph=fade(ref('InputVertexColor',stage='WorldTransform',swizzle='a'))
        with self.assertRaisesRegex(UnsupportedGraph,'particle color'):self.plan(graph)
        plan=self.plan(graph,particle=True)
        self.assertTrue(plan.requirements['particle_color']);self.assertEqual(self.evaluate(plan),.6)

    def test_unknown_pixel_random_depth_and_normal_dependencies_reject(self):
        for kind in ('UnknownFormula','ConstantPixel','CameraPos','RandomSeed','InputWorldPos',
                     'InputVertexNormal','DepthDistance','SampleTexture'):
            with self.subTest(kind=kind),self.assertRaises(UnsupportedGraph):self.plan(fade(ref(kind)))

    def test_future_input_and_cross_stage_arithmetic_reject(self):
        future=fade(ref('InputVertexPosition',stage='VertexOutput_Pass'))
        future['links'][0]['dst']['stage']='WorldTransform'
        with self.assertRaisesRegex(UnsupportedGraph,'future'):self.plan(future)
        graph=fade(ref('Add',stage='LocalTransform'))
        graph['links'][0]['dst']['stage']='WorldTransform'
        with self.assertRaisesRegex(UnsupportedGraph,'cross-stage'):self.plan(graph)

    def test_skin_atlas_and_envelopes_reject_only_dynamic_plans(self):
        for options in (dict(skinned=True),dict(envelopes=True),dict(atlas=(4,4))):
            with self.subTest(options=options),self.assertRaises(UnsupportedGraph):self.plan(fade(ref('Time')),**options)
        graph=fade(ref('ConstantVertex'));graph['nodes']=[constant(.2)]
        self.assertTrue(self.plan(graph,skinned=True,envelopes=True,atlas=(4,4)).is_static)

    def test_explicit_and_native_default_lod_zero_are_recorded(self):
        graph=self.sample_graph();plan=self.plan(graph)
        self.assertEqual(plan.texture_samples[0]['lod'],0)
        self.assertEqual(plan.texture_samples[0]['lodSource'],'native-unconnected-zero')
        graph['links'].append(wire(ref('Zero'),'SampleTextureLod','lod'))
        plan=self.plan(graph)
        self.assertEqual(plan.texture_samples[0]['lodSource'],'constant-expression')
        self.assertAlmostEqual(self.evaluate(plan),.2)

    def test_dynamic_or_nonzero_lod_reject_and_no_implicit_sample_fallback(self):
        for kind,value in (('Time',None),('ConstantVertex',.5)):
            graph=self.sample_graph()
            if value is not None:graph['nodes'].append(constant(value))
            graph['links'].append(wire(ref(kind),'SampleTextureLod','lod'))
            with self.subTest(kind=kind),self.assertRaisesRegex(UnsupportedGraph,'LOD 0'):self.plan(graph)

    def test_missing_texture_data_rejects_without_a_default(self):
        graph=self.sample_graph();graph['nodes'][0]['parameters']=[{}]
        with self.assertRaisesRegex(UnsupportedGraph,'no path'):self.plan(graph)
        self.texture.unlink()
        with self.assertRaisesRegex(UnsupportedGraph,'Missing texture'):self.plan(self.sample_graph())

    def test_source_texture_digest_and_custom_parameters_define_identity(self):
        first=self.plan(self.sample_graph())
        self.texture.write_bytes(b'prepared texture v2')
        second=self.plan(self.sample_graph())
        self.assertNotEqual(first.attribute_name,second.attribute_name)
        graph=fade(ref('MultiplyConst'));graph['nodes']=[constant(.2,'MultiplyConst',custom_parameter='gain')]
        graph['links'].append(wire(ref('Time'),'MultiplyConst','a'))
        material=doc('g');material['graphinstances'][0]['custom_parameters']=[dict(name='gain',parameters=[dict(value=.2)])]
        a=geometry_vertex_fade(material,{'g':graph},consumed=True)
        material['graphinstances'][0]['custom_parameters'][0]['parameters'][0]['value']=.3
        b=geometry_vertex_fade(material,{'g':graph},consumed=True)
        self.assertNotEqual(a.fingerprint,b.fingerprint);self.assertAlmostEqual(self.evaluate(a),.14)

    def test_restore_rejects_tampered_expression_and_contract(self):
        plan=self.plan(self.sample_graph());payload=plan.payload();payload['fingerprint']='0'*64
        with self.assertRaisesRegex(UnsupportedGraph,'fingerprint'):restore_geometry_vertex_fade(payload)
        payload=plan.payload();payload['contract']='future-v2'
        with self.assertRaisesRegex(UnsupportedGraph,'contract'):restore_geometry_vertex_fade(payload)

    def test_nonfinite_parameters_and_terrain_configuration_reject(self):
        graph=fade(ref('ConstantVertex'));graph['nodes']=[constant(float('nan'))]
        with self.assertRaisesRegex(UnsupportedGraph,'finite'):self.plan(graph)
        with self.assertRaisesRegex(UnsupportedGraph,'finite'):self.plan(fade(ref('Time')),terrain_plane=float('inf'))


if __name__=='__main__':unittest.main()
