"""Author a two-layer clockwork effect, then exercise the public bridge CLI."""
from __future__ import annotations

import argparse
import json
from math import cos, sin, tau
import os
from pathlib import Path
import subprocess
import sys

FPS = 24
LAST = 3 * FPS
PALETTE = {
    # Linear RGB and emission strength. The solids need no external textures.
    'Ink': ((0.006, 0.022, 0.085), 1),
    'Blue': ((0.012, 0.12, 0.54), 1.2),
    'Lagoon': ((0.012, 0.47, 0.73), 1.8),
    'Ice': ((0.16, 0.90, 1.00), 4),
    'Amber': ((0.80, 0.13, 0.015), 1),
    'Gold': ((1.00, 0.36, 0.025), 2.3),
    'Pearl': ((1.00, 0.80, 0.32), 6),
}


def polar(angle, radius, height):
    return radius * cos(angle), radius * sin(angle), height


class Sculpture:
    """Build a single mesh per layer. Use flat facets to carry the colours."""

    def __init__(self):
        self.points = []
        self.faces = []
        self.colours = []

    def face(self, colour, *indices):
        self.faces.append(indices)
        self.colours.append(colour)

    def arc(self, start, span, radius, width, z, colour):
        steps = max(1, round(span * 26))
        for i in range(steps + 1):
            angle = start + span * i / steps
            n = len(self.points)
            for side, lift in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
                self.points.append(polar(angle, radius + side * width / 2, z + lift * 0.013))
            if i == 0:
                self.face('Ink', n, n + 1, n + 2, n + 3)
                continue
            for side in range(4):
                a, b = n + side, n + (side + 1) % 4
                self.face(colour if side == 0 else 'Blue', a - 4, a, b, b - 4)
        self.face('Ink', n + 3, n + 2, n + 1, n)

    def jewel(self, angle, radius, z, size, height, colours):
        x, y, _ = polar(angle, radius, z)
        tip = len(self.points)
        self.points.extend([(x, y, z + height), (x, y, z - height)])
        for i in range(6):
            dx, dy, _ = polar(angle + tau * i / 6, size, 0)
            self.points.append((x + dx, y + dy, z))
        for i in range(6):
            a, b = tip + 2 + i, tip + 2 + (i + 1) % 6
            self.face(colours[i % len(colours)], tip, a, b)
            self.face(colours[(i + 1) % len(colours)], tip + 1, b, a)


def dial(shape):
    for i in range(12):
        a = i * tau / 12
        shape.arc(a + 0.012, 0.50, 2.32, 0.23, 0, 'Ink')
        shape.arc(a + 0.022, 0.48, 2.46, 0.022, 0, 'Lagoon')
        shape.arc(a + 0.025, 0.47, 2.17, 0.018, 0, 'Gold')
        shape.arc(a + 0.053, 0.40, 1.16, 0.032, 0.04, 'Blue')
        for j in range(1, 6):
            shape.arc(a + j * tau / 72 - 0.006, 0.012, 2.32, 0.09, 0.04, 'Lagoon')
        shape.jewel(a, 2.32, 0.07, 0.12 if i % 3 else 0.22, 0.20, ('Gold', 'Pearl', 'Amber'))
        if i % 3 == 0:
            shape.arc(a - 0.124, 0.248, 2.62, 0.027, 0, 'Gold')
            shape.jewel(a, 2.74, 0.025, 0.06, 0.14, ('Pearl', 'Amber'))
        shape.jewel(a, 1.16, 0.04, 0.04, 0.09, ('Ice',))


def heart(shape):
    tones = ('Lagoon', 'Ice', 'Blue', 'Lagoon', 'Blue', 'Ice')
    shape.jewel(0, 0, 0.78, 0.58, 1.15, tones)
    shape.jewel(0, 0, 2.10, 0.07, 0.10, ('Pearl', 'Gold'))
    for i in range(6):
        a = i * tau / 6
        shape.jewel(a, 0.84, 0.70, 0.14, 0.44, ('Gold', 'Pearl', 'Amber'))
        # Sweep a tapered wake of ice crystals behind each moving point.
        for j in range(12):
            size = 0.092 - j * 0.0065
            shape.jewel(a - j * 0.067, 1.88 - j * 0.044, 0.24 + j * 0.027,
                        size, 1.9 * size, ('Ice', 'Lagoon') if j < 6 else ('Blue', 'Lagoon'))


def material(name):
    import bpy

    colour, strength = PALETTE[name]
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*colour, 1)
    if mat.node_tree is None:
        mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.clear()
    light = tree.nodes.new('ShaderNodeEmission')
    light.inputs['Color'].default_value = (*colour, 1)
    light.inputs['Strength'].default_value = strength
    output = tree.nodes.new('ShaderNodeOutputMaterial')
    output.location.x = 260
    tree.links.new(light.outputs[0], output.inputs['Surface'])
    return mat


def layer(folder, name, draw, speed, lift):
    import bpy

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = name
    scene.render.fps = FPS
    scene.frame_start, scene.frame_end = 0, LAST
    shape = Sculpture()
    draw(shape)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(shape.points, [], shape.faces)
    mesh.update()
    colours = list(dict.fromkeys(shape.colours))
    for colour in colours:
        mesh.materials.append(material(colour))
    for face, colour in zip(mesh.polygons, shape.colours, strict=True):
        face.material_index = colours.index(colour)
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)

    # A bone pointing along +Y has local Z parallel to world Z.
    rig = bpy.data.objects.new('DialRig', bpy.data.armatures.new('Axis'))
    scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    axis = rig.data.edit_bones.new('Pivot')
    axis.head, axis.tail = (0, 0, 0), (0, 1, 0)
    bpy.ops.object.mode_set(mode='OBJECT')
    obj.parent = rig
    obj.modifiers.new('Skin', 'ARMATURE').object = rig
    obj.vertex_groups.new(name='Pivot').add(list(range(len(mesh.vertices))), 1, 'REPLACE')
    bone = rig.pose.bones['Pivot']
    bone.rotation_mode = 'XYZ'
    for frame in range(LAST + 1):
        phase = tau * frame / LAST
        bone.rotation_euler.z = speed * phase
        bone.location.z = lift * sin(2 * phase)
        bone.keyframe_insert(data_path='rotation_euler', index=2, frame=frame)
        bone.keyframe_insert(data_path='location', index=2, frame=frame)
    action = rig.animation_data.action
    action.name = 'orbit'
    action['poe_playback'] = 'loop'
    scene.frame_set(0)
    source = folder / (name + '.blend')
    bpy.ops.wm.save_as_mainfile(filepath=str(source), compress=True)
    return dict(name=name, source=source.name, kind='effect', materialMode='auto', fps=FPS,
                armature=rig.name, actions=[action.name], artBase=f'Art/Models/Mods/tidedial/{name}',
                animations={action.name: dict(playback='loop', events=[])})


def author(folder):
    import bpy

    if not bpy.app.background:
        raise RuntimeError('Run the example in a separate background Blender process.')
    folder.mkdir()
    layers = [layer(folder, 'TideDial', dial, -1, 0), layer(folder, 'TideHeart', heart, 1, 0.16)]
    recipe = dict(schemaVersion=2, name='Tide Dial', mod='tidedial', assets=layers)
    (folder / 'recipe.json').write_text(json.dumps(recipe, indent=2) + '\n', encoding='utf-8')


def main(argv=None):
    parser = argparse.ArgumentParser(description='生成潮汐星盘双层动画、同步预览及便携编辑包。')
    parser.add_argument('--out', type=Path, required=True, help='新目录，保留工程、预览和编辑包')
    parser.add_argument('--native', action='store_true', help='同时导出并复检原生包，需 B2P 和 AssetPipeline')
    args = parser.parse_args(argv)
    out = args.out.expanduser().resolve()
    if out.exists():
        parser.error(f'请换用新目录，已有输出会保留 {out}')

    root = Path(__file__).resolve().parents[1]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    from vfxbridge.diagnostics import REQUIREMENTS, require
    from vfxbridge.settings import BLENDER, child_environment

    # Validate the selected path before starting Blender or reserving the output.
    require(*REQUIREMENTS['assemble'], *REQUIREMENTS['pack-project'])
    if args.native:
        require(*REQUIREMENTS['export'], *REQUIREMENTS['verify'])
    env = {**os.environ, **child_environment(), 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONUTF8': '1'}

    def bridge(operation, *options):
        command = [sys.executable, '-B', '-X', 'utf8', '-m', 'vfxbridge', operation, *options]
        subprocess.run(command, cwd=root, env=env, check=True)

    out.mkdir(parents=True)
    source = out / 'source'
    subprocess.run([BLENDER, '--background', '--factory-startup', '--disable-autoexec',
                    '--python-exit-code', '1', '--python', Path(__file__).resolve(),
                    '--', '--author', source], env=env, check=True)
    bridge('assemble', '--input', source, '--out', out / 'preview')
    bridge('pack-project', '--input', source, '--out', out / 'project')
    bridge('inspect', '--input', out / 'project/project.zip')
    if args.native:
        bridge('export', '--input', source / 'recipe.json', '--out', out / 'bundle')
        bridge('verify', '--input', out / 'bundle/native.zip')
    print('打开同步预览，按空格播放', out / 'preview/preview.blend')
    print('迁移时请完整解压', out / 'project/project.zip')


if __name__ == '__main__':
    try:
        if sys.argv[-3:-1] == ['--', '--author']:
            author(Path(sys.argv[-1]))
        else:
            main()
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f'示例生成失败，退出码 {exc.returncode}。请检查上方的日志。') from None
    except (OSError, ValueError) as exc:
        raise SystemExit(f'示例生成失败。{exc}') from None
