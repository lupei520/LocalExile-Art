"""Verify continuous PET births, loop poses, envelopes and sparse visibility keys."""
from pathlib import Path
import argparse
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def build(folder):
    import bpy
    from vfxbridge.effect_blender import import_armature,cycle_keys
    from vfxbridge.effect_particle_bake import bake
    from vfxbridge.effect_shader import compile_material
    from vfxbridge.particle_sources import parse_pet
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene;scene.render.fps=4;scene.frame_start=0;scene.frame_end=12
    animation=dict(bones=[dict(name='root',parent=-1,matrix=[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1])],
        clips=[dict(name='loop',frames=4,fps=4,playback='l',tracks=[dict(bone=0,
            streams=[[],[],[[0,0,0,0],[2,2,0,0],[4,0,0,0]],[],[],[]])])])
    rig=import_armature(scene,animation,4)
    source=rig.animation_data.action
    loop=source.copy();loop.name='runtime loop'
    rig.animation_data.action=loop;rig.animation_data.action_slot=loop.slots[0];cycle_keys(rig)
    emitter,=parse_pet('1\n{\nPointEmitter\n"Art/authored.mat"\nis_infinite 1\nemitter_duration 1\n'
        'particle_duration 0.3\nparticles_per_second 4 4 4 4 4 4 4\nscale 1 1 1 1 1 1 1\n'
        'opacity 1 1 1 1 1 1 1\ncolour ffffffff ffffffff\n}\n')
    emitter.update(event=dict(path='Metadata/authored.pet',time=0.,bones=['root']),event_index=0)
    graph=dict(lighting_disabled=True,links=[dict(src=dict(type='InputVertexColor',stage='VertexInit',variable='output'),
        dst=dict(type='AlbedoColor',stage='Texturing',variable='input'))])
    payload=dict(clip='loop',emitters=[emitter],meshes={},errors=[],materials={'Art/authored.mat':dict(
        document=dict(graphinstances=[dict(parent='g')]),graphs={'g':graph},textures={})})
    report=bake(scene,payload,animation,folder,0,12,loop_pose=True)
    assert report['counts']['12']>0
    material=bpy.data.materials.new('Envelope check')
    compile_material(material,dict(graphinstances=[dict(parent='g')]),{'g':graph},{},fps=4,
        envelopes={'weight':dict(bone='root',keys=[(0,1),(2,.5),(4,1)],fps=4)},loop_envelopes=True)
    bpy.ops.mesh.primitive_plane_add(size=1,location=(0,0,-1))
    bpy.context.object.data.materials.append(material)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'window.blend'),compress=True)


def curves(action):
    return [fc for layer in action.layers for strip in layer.strips for bag in strip.channelbags for fc in bag.fcurves]


def verify(folder):
    import bpy
    scene=bpy.context.scene
    rig,=[o for o in scene.objects if o.type=='ARMATURE']
    assert not any(fc.modifiers for fc in curves(bpy.data.actions['loop']))
    assert all(any(m.type=='CYCLES' for m in fc.modifiers) for fc in curves(bpy.data.actions['runtime loop']))
    particle,=[o for o in scene.objects if o.get('poe_generated_effect') and '(0, 0, 5)' in o.name]
    positions=[]
    for frame in (1,5,9):
        scene.frame_set(frame);bpy.context.view_layer.update()
        positions.append(list(rig.pose.bones['root'].matrix.translation))
    assert all(abs(p[1]-1.)<1e-6 for p in positions),positions
    visibility=[]
    for frame in (0,4,5,6,7,12):
        scene.frame_set(frame);bpy.context.view_layer.update()
        visible=max(particle.scale)>0
        visibility.append(dict(frame=frame,visible=visible,position=list(particle.location)))
        assert visible==(frame in (5,6)),visibility
        if visible:assert abs(particle.location.y-1.)<1e-6,visibility
    keys=[fc for fc in curves(particle.animation_data.action) if fc.data_path=='scale']
    assert max(len(fc.keyframe_points) for fc in keys)<=5
    material=bpy.data.materials['Envelope check']
    group=next(n.node_tree for n in material.node_tree.nodes if n.type=='GROUP')
    value=next(n for n in group.nodes if n.type=='VALUE' and n.label.startswith('AST envelope'))
    envelopes=[]
    for frame in (1,5,9):
        scene.frame_set(frame);bpy.context.view_layer.update();envelopes.append(value.outputs[0].default_value)
    assert all(abs(v-.75)<1e-6 for v in envelopes),envelopes
    result=dict(ok=True,reopened=True,sourceActionPreserved=True,loopPositions=positions,
                visibility=visibility,envelopes=envelopes,maxScaleKeys=max(len(fc.keyframe_points) for fc in keys))
    (folder/'verification.json').write_text(json.dumps(result,indent=2),'utf-8')


def main():
    if '--' in sys.argv:
        operation,path=sys.argv[sys.argv.index('--')+1:]
        (build if operation=='build' else verify)(Path(path));return
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args();folder=args.out.resolve();folder.mkdir(parents=True,exist_ok=False)
    from vfxbridge.common import blender
    script=Path(__file__).resolve()
    blender(script,['build',folder],folder/'build.log')
    blender(script,['verify',folder],folder/'reopen.log',folder/'window.blend')
    print((folder/'verification.json').read_text('utf-8'))


if __name__=='__main__':main()
