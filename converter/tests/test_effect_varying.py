import copy
import unittest

from vfxbridge.effect_graph import NumericBackend,Program,UnsupportedGraph
from vfxbridge.effect_varying import static_vertex_fade,restore_static_vertex_fade


def ref(kind,index=0,**kw):return dict(type=kind,index=index,variable='output',**kw)
def link(source,target,variable='input',**kw):return dict(src=source,dst=dict(type=target,index=0,variable=variable,**kw))
def material(*names):return dict(graphinstances=[dict(parent=n) for n in names])
def constant(value,kind='ConstantVertex',index=0,**kw):return dict(type=kind,index=index,parameters=[dict(value=value)],**kw)
def square_graph():
    return dict(nodes=[constant(2.,index=1)],links=[
        link(ref('InputVertexPosition',stage='VertexInit',swizzle='y'),'Power','base'),
        link(ref('ConstantVertex',1),'Power','exp'),
        link(ref('Power'),'OutputVertexFade','in_fade')])


def position_fade_graph(lane='y'):
    return dict(nodes=[],links=[link(ref('InputVertexPosition',stage='VertexInit',swizzle=lane),'OutputVertexFade')])


class StaticVertexFadeTests(unittest.TestCase):
    def test_nonlinear_expression_is_evaluated_at_bind_vertices(self):
        plan=static_vertex_fade(material('square'),{'square':square_graph()})
        self.assertEqual(plan.evaluate((0.,0.,0.)),0.)
        self.assertEqual(plan.evaluate((0.,1.,0.)),1.)
        self.assertEqual((plan.evaluate((0.,0.,0.))+plan.evaluate((0.,1.,0.)))/2,.5)
        self.assertEqual(plan.evaluate((0.,.5,0.)),.25)
        self.assertEqual(restore_static_vertex_fade(plan.payload()),plan)

    def test_vertex_position_snapshots_preserve_graph_instance_order(self):
        move=dict(nodes=[constant((0.,2.,0.,0.),'ConstantVertex4')],links=[
            link(ref('InputVertexPosition',stage='VertexInit'),'Add4','a'),
            link(ref('ConstantVertex4'),'Add4','b'),
            link(ref('Add4'),'VertexPosition',stage='VertexInit')])
        graphs={'move':move,'square':square_graph()}
        doc=material('move','square')
        plan=static_vertex_fade(doc,graphs)
        self.assertEqual(plan.evaluate((0.,3.,0.)),25.)
        self.assertEqual(plan.evaluate((0.,3.,0.)),Program(doc,graphs,NumericBackend({'vertex_position':(0.,3.,0.,1.)})).run(stages=('VertexInit',)).state['vertex_fade'][0])
        # Writes in the same instance see the immutable input snapshot.
        combined=dict(nodes=move['nodes']+square_graph()['nodes'],links=move['links']+square_graph()['links'])
        self.assertEqual(static_vertex_fade(material('both'),{'both':combined}).evaluate((0.,3.,0.)),9.)

    def test_dead_prior_fade_and_unread_position_are_not_frozen_or_rejected(self):
        dynamic=dict(nodes=[],links=[link(ref('Time'),'OutputVertexFade','in_fade'),link(ref('CameraPos'),'VertexPosition',stage='VertexInit',swizzle='xyz')])
        fixed=dict(nodes=[constant(.3)],links=[link(ref('ConstantVertex'),'OutputVertexFade','in_fade')])
        plan=static_vertex_fade(material('dynamic','fixed'),{'dynamic':dynamic,'fixed':fixed})
        self.assertEqual(plan.evaluate((0.,8.,0.)),.3)
        self.assertEqual(len(plan.graphs),1)

    def test_live_dynamic_and_unknown_semantics_are_explicit_errors(self):
        for kind in ('Time','StartTime','SampleTexture','Muddle','InputWorldPos','InputVertexNormal','InputVertexColor','ModelTransform','FromVertexFade','UnknownFormula'):
            graph=dict(nodes=[],links=[link(ref(kind),'OutputVertexFade','in_fade')])
            with self.subTest(kind=kind),self.assertRaisesRegex(UnsupportedGraph,'dependency'):
                static_vertex_fade(material('g'),{'g':graph})

    def test_dynamic_position_is_rejected_only_when_needed_by_fade(self):
        move=dict(nodes=[],links=[link(ref('Time'),'VertexPosition',stage='VertexInit',swizzle='y')])
        with self.assertRaisesRegex(UnsupportedGraph,'Time'):
            static_vertex_fade(material('move','square'),{'move':move,'square':square_graph()})

    def test_wrong_stage_is_rejected(self):
        graph=square_graph();graph['links'][-1]['dst']['stage']='WorldTransform'
        with self.assertRaisesRegex(UnsupportedGraph,'only in VertexInit'):
            static_vertex_fade(material('g'),{'g':graph})
        graph=square_graph();graph['links'][0]['src']['stage']='WorldTransform'
        with self.assertRaisesRegex(UnsupportedGraph,'cannot read'):
            static_vertex_fade(material('g'),{'g':graph})

    def test_custom_parameters_and_payload_integrity_define_attribute_identity(self):
        graph=square_graph();graph['nodes'][0]['custom_parameter']='Exponent'
        a=material('g');b=copy.deepcopy(a)
        a['graphinstances'][0]['custom_parameters']=[dict(name='Exponent',parameters=[dict(value=2.)])]
        b['graphinstances'][0]['custom_parameters']=[dict(name='Exponent',parameters=[dict(value=3.)])]
        first=static_vertex_fade(a,{'g':graph});second=static_vertex_fade(b,{'g':graph})
        self.assertNotEqual(first.attribute_name,second.attribute_name)
        self.assertEqual(first.evaluate((0.,.5,0.)),.25)
        self.assertEqual(second.evaluate((0.,.5,0.)),.125)
        bad=first.payload();bad['fingerprint']='0'*64
        with self.assertRaisesRegex(UnsupportedGraph,'fingerprint'):
            restore_static_vertex_fade(bad)

    def test_no_output_retains_native_zero_and_nonfinite_data_is_rejected(self):
        self.assertIsNone(static_vertex_fade(material('g'),{'g':dict(nodes=[],links=[])}))
        graph=dict(nodes=[constant(float('nan'))],links=[link(ref('ConstantVertex'),'OutputVertexFade','in_fade')])
        with self.assertRaisesRegex(UnsupportedGraph,'finite'):
            static_vertex_fade(material('g'),{'g':graph})
        plan=static_vertex_fade(material('g'),{'g':square_graph()})
        with self.assertRaisesRegex(UnsupportedGraph,'finite'):
            plan.evaluate((0.,float('inf'),0.))

    def test_same_instance_prior_dynamic_fade_is_fully_overwritten(self):
        graph=dict(nodes=[constant(.3)],links=[link(ref('Time'),'OutputVertexFade'),link(ref('ConstantVertex'),'OutputVertexFade')])
        plan=static_vertex_fade(material('g'),{'g':graph})
        self.assertEqual(plan.evaluate((0,.7,0)),.3)
        self.assertNotIn('Time',str(plan.payload()))

    def test_same_lane_explicit_swizzle_overwrite(self):
        graph=dict(nodes=[constant(.3)],links=[link(ref('Time'),'OutputVertexFade',swizzle='x'),link(ref('ConstantVertex'),'OutputVertexFade',swizzle='x')])
        self.assertEqual(static_vertex_fade(material('g'),{'g':graph}).evaluate((0,.7,0)),.3)

    def test_scalar_position_broadcast_fully_overwrites_previous_instance(self):
        dynamic=dict(nodes=[],links=[link(ref('Time'),'VertexPosition',stage='VertexInit')])
        fixed=dict(nodes=[constant(.2)],links=[link(ref('ConstantVertex'),'VertexPosition',stage='VertexInit')])
        plan=static_vertex_fade(material('dynamic','fixed','read'),{'dynamic':dynamic,'fixed':fixed,'read':position_fade_graph()})
        self.assertEqual(plan.evaluate((0,.7,0)),.2)
        self.assertNotIn('Time',str(plan.payload()))

    def test_scalar_math_position_broadcast_is_also_complete(self):
        dynamic=dict(nodes=[],links=[link(ref('Time'),'VertexPosition',stage='VertexInit')])
        fixed=dict(nodes=[constant(.2),dict(type='AddConst',parameters=[dict(value=.1)])],links=[
            dict(src=ref('ConstantVertex'),dst=dict(type='AddConst',variable='a')),
            link(ref('AddConst'),'VertexPosition',stage='VertexInit')])
        plan=static_vertex_fade(material('dynamic','fixed','read'),{'dynamic':dynamic,'fixed':fixed,'read':position_fade_graph()})
        self.assertAlmostEqual(plan.evaluate((0,.7,0)),.3)

    def test_same_instance_position_lane_overwrite(self):
        move=dict(nodes=[constant(.2)],links=[link(ref('Time'),'VertexPosition',stage='VertexInit',swizzle='x'),
            link(ref('ConstantVertex'),'VertexPosition',stage='VertexInit',swizzle='x')])
        self.assertEqual(static_vertex_fade(material('move','read'),{'move':move,'read':position_fade_graph('x')}).evaluate((.8,.7,0)),.2)

    def test_same_instance_input_snapshot_is_preserved_after_scalar_write(self):
        graph=dict(nodes=[constant(.2)],links=[link(ref('ConstantVertex'),'VertexPosition',stage='VertexInit'),
            link(ref('InputVertexPosition',stage='VertexInit',swizzle='y'),'OutputVertexFade')])
        self.assertEqual(static_vertex_fade(material('g'),{'g':graph}).evaluate((0,.7,0)),.7)

    def test_partial_overwrite_does_not_hide_live_dynamic_lane(self):
        graph=dict(nodes=[constant([.2,.3],'ConstantVertex2')],links=[
            link(ref('Time'),'VertexPosition',stage='VertexInit',swizzle='xyz'),
            link(ref('ConstantVertex2'),'VertexPosition',stage='VertexInit',swizzle='xy')])
        with self.assertRaisesRegex(UnsupportedGraph,'Time'):
            static_vertex_fade(material('move','read'),{'move':graph,'read':position_fade_graph('z')})

    def test_unwritten_w_is_not_frozen(self):
        dynamic=dict(nodes=[],links=[link(ref('Time'),'VertexPosition',stage='VertexInit')])
        xyz=dict(nodes=[constant([.2,.3,.4],'ConstantVertex3')],links=[link(ref('ConstantVertex3'),'VertexPosition',stage='VertexInit',swizzle='xyz')])
        with self.assertRaisesRegex(UnsupportedGraph,'Time'):
            static_vertex_fade(material('dynamic','xyz','read'),{'dynamic':dynamic,'xyz':xyz,'read':position_fade_graph('w')})

    def test_live_final_dynamic_fade_still_rejects(self):
        graph=dict(nodes=[constant(.3)],links=[link(ref('ConstantVertex'),'OutputVertexFade'),link(ref('Time'),'OutputVertexFade')])
        with self.assertRaisesRegex(UnsupportedGraph,'Time'):
            static_vertex_fade(material('g'),{'g':graph})


if __name__=='__main__':unittest.main()
