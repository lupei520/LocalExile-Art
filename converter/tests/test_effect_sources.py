import json
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from vfxbridge.effect_sources import collect,render_passes
from vfxbridge.particle_sources import parse_pet,events,curve
from vfxbridge.particle_runtime import atlas_dimensions,births,sample,preview_end


class EffectSourceTests(unittest.TestCase):
    def test_main_append_material_is_read_without_reading_other_ao_events(self):
        text='AnimatedRender { RenderPasses = '+"'"+json.dumps(dict(passes=[dict(type='Append',is_main=True,filename='Metadata/pass.mat')]))+"' }"
        self.assertEqual(render_passes(text),['Metadata/pass.mat'])
        with self.assertRaises(ValueError):render_passes(text.replace('Append','Replace'))

    @unittest.skipUnless(find_spec('PIL'), 'texture portability needs Pillow')
    def test_graph_dependencies_and_rgba_texture_are_portable(self):
        from PIL import Image
        with TemporaryDirectory() as temp:
            root=Path(temp).resolve();folder=root/'result';folder.mkdir()
            (root/'Art').mkdir();(root/'Metadata').mkdir()
            Image.new('RGBA',(2,2),(30,60,90,123)).save(root/'Art/map.png')
            graph=dict(nodes=[dict(type='SampleTexture',index=0,parameters=[dict(path='Art/map.png')])])
            (root/'Metadata/sample.fxgraph').write_text(json.dumps(graph),'utf-16')
            material=dict(defaultgraph=None,graphinstances=[dict(parent='Metadata/sample.fxgraph')])
            payload=collect(root,material,folder)
            self.assertEqual(set(payload['graphs']),{'metadata/sample.fxgraph'})
            with Image.open(folder/payload['textures']['art/map.png']) as image:self.assertEqual(image.getpixel((0,0)),(30,60,90,123))
            self.assertEqual(set(payload['inputs']),{'Metadata/sample.fxgraph','Art/map.png'})

    def emitter(self,**fields):
        fields=dict(particle_duration='1',emitter_duration='1',particles_per_second='10 10 10 10 10 10 10',scale='1 1 1 1 1 1 1',opacity='1 1 1 1 1 1 1',**fields)
        text='1\n{\nPointEmitter\n"Art/test.mat"\n'+'\n'.join(k+' '+v for k,v in fields.items())+'\n}\n'
        emitter,=parse_pet(text)
        emitter.update(event=dict(time=0.,bones=['root']),event_index=0)
        return emitter

    def test_version_one_color_is_argb_and_alpha_is_applied_once(self):
        emitter=self.emitter(colour='80402010 80402010')
        self.assertEqual(curve(emitter,'colour')[0][1],(64/255,32/255,16/255,128/255))
        identity=((1,0,0,0),(0,1,0,0),(0,0,1,0),(0,0,0,1))
        p=sample(emitter,.2,lambda t:{'root':identity})[0]
        self.assertAlmostEqual(p['color'][3],128/255)

    def test_birth_clock_crosses_initial_zero_rate(self):
        emitter=self.emitter()
        emitter['fields']['particles_per_second']=['0','0','12','12','12','12','12']
        result=births(emitter,1.)
        self.assertGreater(len(result),4)
        self.assertGreater(result[0],1/6)
        self.assertEqual(result,sorted(result))

    def test_unlocked_particles_keep_birth_pose_when_anchor_moves(self):
        emitter=self.emitter()
        def poses(t):return {'root':((1,0,0,100*t),(0,1,0,0),(0,0,1,0),(0,0,0,1))}
        a=sample(emitter,.2,poses)[0];b=sample(emitter,.4,poses)[0]
        self.assertEqual(a['key'],b['key']);self.assertEqual(a['location'],b['location'])

    def test_particle_atlas_keeps_explicit_rectangular_dimensions(self):
        emitter=self.emitter(number_of_frames='3',number_of_frames_y='2')
        self.assertEqual(atlas_dimensions(emitter),(3,2))
        identity=((1,0,0,0),(0,1,0,0),(0,0,1,0),(0,0,0,1))
        for index in range(6):
            particle=sample(emitter,(index+.25)/6,lambda t:{'root':identity})[0]
            self.assertEqual(particle['atlas'],(3,2))
            self.assertEqual(particle['frame_index'],index)

    def test_explicit_preview_window_continues_only_infinite_loop_emitters(self):
        e=self.emitter(is_infinite='1')
        self.assertEqual(preview_end(13.,60,'loop',[e]),780)
        self.assertIsNone(preview_end(None,60,'once',[]))
        for seconds in (0,-1,float('nan'),float('inf'),61,.001,True):
            with self.subTest(seconds=seconds),self.assertRaises(ValueError):
                preview_end(seconds,60,'loop',[e])
        for playback,emitters in [('once',[e]),('loop',[]),('loop',[self.emitter()]),
                                  ('loop',[e,self.emitter()])]:
            with self.subTest(playback=playback,emitters=emitters),self.assertRaises(ValueError):
                preview_end(3,60,playback,emitters)

    def test_infinite_birth_clock_continues_across_several_source_clip_periods(self):
        e=self.emitter(is_infinite='1')
        clock=births(e,3.)
        self.assertEqual(len(clock),31)
        self.assertAlmostEqual(clock[-1],3.)
        self.assertEqual(len(set(round(t,8) for t in clock)),len(clock))

    def test_precomputed_birth_clock_preserves_particle_identity_and_variance(self):
        e=self.emitter(is_infinite='1',particle_duration_variance='.2',scale_variance='.3')
        identity=((1,0,0,0),(0,1,0,0),(0,0,1,0),(0,0,0,1))
        clock=births(e,5.)
        for time in (.225,1.225,3.225,4.825):
            direct=sample(e,time,lambda t:{'root':identity})
            cached=sample(e,time,lambda t:{'root':identity},birth_clock=clock)
            self.assertEqual([p['key'] for p in direct],[p['key'] for p in cached])
            for a,b in zip(direct,cached):
                for key in ('birth','scale','stretch','rotation','frame_index','color','flip','location'):
                    self.assertEqual(a[key],b[key],key)

    def test_particle_atlas_looping_and_once_use_both_dimensions(self):
        emitter=self.emitter(number_of_frames='3',number_of_frames_y='2',anim_speed='2')
        identity=((1,0,0,0),(0,1,0,0),(0,0,1,0),(0,0,0,1))
        self.assertEqual(sample(emitter,.75,lambda t:{'root':identity})[0]['frame_index'],3)
        emitter['fields']['anim_play_once']=['1']
        self.assertEqual(sample(emitter,.75,lambda t:{'root':identity})[0]['frame_index'],5)

    def test_particle_atlas_missing_y_retains_square_compatibility(self):
        self.assertEqual(atlas_dimensions(self.emitter(number_of_frames='4')),(4,4))
        self.assertEqual(atlas_dimensions(self.emitter()),(1,1))

    def test_particle_atlas_rejects_nonfinite_fractional_and_nonpositive_sizes(self):
        for key in ('number_of_frames','number_of_frames_y'):
            for count in ('0','-2','1.5','nan','inf'):
                with self.subTest(key=key,count=count),self.assertRaisesRegex(ValueError,'atlas dimension'):
                    atlas_dimensions(self.emitter(**{key:count}))

    def test_ao_clip_scope_and_repeated_events_are_preserved(self):
        animations=[dict(name='hit',events=[dict(filename='Metadata/a.pet',time=t,bone_group='ends') for t in (0,.25)]),dict(name='idle',events=[dict(filename='Metadata/b.pet',time=0)])]
        text='BoneGroups { bone_group = "ends false a b" } ParticleEffects { animations = '+"'"+json.dumps(animations)+"' } SoundEvents { anything = 'ignored' }"
        self.assertEqual(events(text,'hit'),[dict(path='Metadata/a.pet',time=t,bones=['a','b']) for t in (0,.25)])

    def test_v3_explicit_time_and_step_interpolation_remain_in_source(self):
        text='version 3\n1\n{\nPointEmitter\n"Art/test.mat"\nscale 1 2 0 1 "Step" 1 3 "Linear"\n}\n'
        emitter,=parse_pet(text)
        self.assertEqual(curve(emitter,'scale'),[(0.,(1.,),'Step'),(1.,(3.,),'Linear')])

    def test_v2_uses_timestamped_curves_and_rgba_floats(self):
        text='version 2\n1\n{\nPointEmitter\n"Art/test.mat"\ncolour 4 2 0 1 0.5 0.25 0.8 "Linear" 1 0 0 0 0 "Linear"\n}\n'
        emitter,=parse_pet(text)
        self.assertEqual(curve(emitter,'colour')[0],(0.,(1.,.5,.25,.8),'Linear'))

    def test_runtime_assembly_recipe_cannot_silently_export_as_mesh_only(self):
        from vfxbridge.exporter import safe_recipe
        with self.assertRaisesRegex(ValueError,'PET'):
            safe_recipe(dict(assets=[dict(name='Preview',runtimePreview=True)]))


if __name__=='__main__':unittest.main()
