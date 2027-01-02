"""Run a Blender -> native -> Blender -> native material regression on original swatches."""
from pathlib import Path
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]


def author(folder, double):
    import bpy

    obj = next(o for o in bpy.context.scene.objects if o.type == 'MESH')
    obj.data.materials.clear()
    for name in ('Film', 'Cutout', 'Solid'):
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        mat.use_backface_culling = not double or name == 'Solid'
        obj.data.materials.append(mat)
        tree = mat.node_tree
        bsdf = next(n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED')

        def texture(file):
            node = tree.nodes.new('ShaderNodeTexImage')
            node.image = bpy.data.images.load(str(folder/file), check_existing=True)
            node.image.pack()
            return node

        tex = texture('rgb.png' if name == 'Solid' else 'rgba.png')
        tree.links.new(tex.outputs['Color'], bsdf.inputs['Base Color'])
        if name == 'Film':
            tree.links.new(tex.outputs['Alpha'], bsdf.inputs['Alpha'])
        elif name == 'Cutout':
            test = tree.nodes.new('ShaderNodeMath')
            test.operation = 'GREATER_THAN'
            test.inputs[1].default_value = .27
            tree.links.new(tex.outputs['Alpha'], test.inputs[0])
            tree.links.new(test.outputs[0], bsdf.inputs['Alpha'])
        else:
            tree.links.new(texture('glow.png').outputs['Color'], bsdf.inputs['Emission Color'])
            bsdf.inputs['Emission Strength'].default_value = 3.25
    for face in obj.data.polygons:
        face.material_index = face.index % 3
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'source.blend'))


def check(condition, label):
    if not condition:
        raise AssertionError(label)


def edit_packed(folder):
    """Exercise real studio edits after copying just the blend and its recipe."""
    import bpy
    film = next(m for m in bpy.data.materials if m.name.casefold() == 'film')
    check(not any(n.type == 'MATH' for n in film.node_tree.nodes), 'Film contains a leftover clip mask')
    mat = next(m for m in bpy.data.materials if m.name.casefold() == 'solid')
    shader = next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    tex = shader.inputs['Emission Color'].links[0].from_node
    check(tex.image.packed_file, 'Recovered emission is not packed')
    tex.image = bpy.data.images.load(str(folder/'new.png'))
    tex.image.pack()
    shader.inputs['Emission Strength'].default_value = 7.875
    cutout = next(m for m in bpy.data.materials if m.name.casefold() == 'cutout')
    test = next(n for n in cutout.node_tree.nodes if n.type == 'MATH' and n.operation == 'LESS_THAN')
    test.inputs[1].default_value = .63
    bpy.ops.wm.save_as_mainfile(filepath=str(folder/'Paint.blend'))


def main():
    import argparse
    import io
    import json
    import shutil
    from PIL import Image
    sys.path.insert(0, str(ROOT))
    from vfxbridge.common import LOCAL
    from vfxbridge.common import B2P, blender, digest, load, run
    sys.path.insert(0, str(B2P))
    from b2p_verify import read_glb_json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--double', action='store_true', help='Also request back faces on transparent materials')
    parser.add_argument('--kind', choices=('static', 'auto-rig'), default='static')
    parser.add_argument('--edit', action='store_true', help='Also edit the recovered materials and re-export')
    args = parser.parse_args()
    base = LOCAL/'bridge-lab/material-check'
    base.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=base))
    print('Material test', folder, flush=True)
    for name in ('rgb', 'rgba'):
        image = Image.new('RGBA', (8, 8))
        image.putdata([(43+10*x, 74+5*y, 141+7*(x+y), 36*x if name == 'rgba' else 255)
                       for y in range(8) for x in range(8)])
        image.save(folder/(name+'.png'))
    Image.new('RGBA', (8, 8), (255, 172, 64, 255)).save(folder/'glow.png')
    script = Path(__file__).resolve()
    blender(script, [folder, int(args.double)], folder/'author.log')
    source = folder/'source.blend'
    before = digest(source)
    for op, path, dest, opts in [('export', source, 'first', ['--kind', args.kind, '--name', 'Paint']),
                                 ('import', folder/'first/native.zip', 'edit', []),
                                 ('export', folder/'edit/recipe.json', 'back', [])]:
        run([sys.executable, '-B', '-X', 'utf8', ROOT/'vfxbridge/__main__.py', op, '--input', path,
             '--out', folder/dest, *opts], folder/(dest+'.log'))
    check(before == digest(source), 'Blender source was modified')
    first, back = (load(folder/stage/'b2p-manifest.json') for stage in ('first', 'back'))
    check(first['ok'] and back['ok'], 'Native verification failed')
    for manifest in (first, back):
        counts = manifest['assets'][0]['verification']['roundtrip_counts']
        # Only Film (BLEND) is expanded by the native writer. Its four back
        # faces must survive a second conversion without growing again.
        check(counts['tris'] == (16 if args.double else 12), counts)
    for stage in ('first', 'back'):
        glb = read_glb_json(folder/stage/'work/Paint/Paint.glb')
        groups = {}
        for mesh in glb['meshes']:
            for prim in mesh['primitives']:
                mat = glb['materials'][prim['material']]
                groups[mat['name'].casefold()] = (mat.get('alphaMode', 'OPAQUE'), mat.get('doubleSided', False),
                                                  glb['accessors'][prim['indices']]['count']//3)
        sided = stage == 'first' and args.double
        expected_film_count = 8 if args.double and stage == 'back' else 4
        check(groups == {'film': ('BLEND', sided, expected_film_count), 'cutout': ('MASK', sided, 4),
                         'solid': ('OPAQUE', False, 4)}, f'{stage} changed material modes or winding {groups}')
    expected = {f['path']: f['sha256'] for f in first['files'] if f['path'].endswith(('.mat', '.dds', '.dds.header'))}
    rebuilt = {f['path']: f['sha256'] for f in back['files'] if f['path'].endswith(('.mat', '.dds', '.dds.header'))}
    check(sum(p.endswith('.mat') for p in expected) == 3, 'Expected 3 original materials')
    errors = [p for p in sorted(expected.keys() | rebuilt.keys()) if expected.get(p) != rebuilt.get(p)]
    check(not errors, f'Material and texture bytes changed {errors}')
    report = load(folder/'edit/report.json')['assets'][0]
    mats = {m['name'].casefold(): m for m in report['materials']}
    check(mats['film']['alphaMode'] == 'BLEND', 'Lost continuous transparency')
    check(mats['cutout']['alphaMode'] == 'MASK' and abs(mats['cutout']['alphaCutoff']-.27) < 1e-6,
          'Lost alpha threshold')
    for key, src in [('AlbedoTransparency_TEX', 'rgb.png'), ('Emissive_TEX', 'glow.png')]:
        m = mats['solid']
        png = folder/'edit/work/Paint'/m[key+'_png']
        with Image.open(folder/src) as a, Image.open(png) as b:
            check(a.convert('RGBA').tobytes() == b.convert('RGBA').tobytes(), f'Changed editable {key} pixels')
        check(m[key]+'.header' in report['inputs'], f'Untracked colour input {key}')
    print('Matched', len(expected), 'native materials, DDS and headers. Alpha blend, cutoff and RGB preserved.')
    if args.edit:
        copy = folder/'copy'
        copy.mkdir()
        shutil.copyfile(folder/'edit/recipe.json', copy/'recipe.json')
        shutil.copyfile(folder/'edit/Paint.blend', copy/'original.blend')
        color = (27, 183, 249, 255)
        Image.new('RGBA', (8, 8), color).save(copy/'new.png')
        blender(script, [copy, 'edit'], copy/'edit.log', blend=copy/'original.blend')
        run([sys.executable, '-B', '-X', 'utf8', ROOT/'vfxbridge/__main__.py', 'export', '--input', copy/'recipe.json',
             '--out', folder/'modified'], folder/'modified.log')
        payload = folder/'modified/payload'
        cutout = json.loads(next(payload.rglob('*_cutout.mat')).read_text('utf-16-le'))
        check(cutout['defaultgraph']['alpha_cutoff'] == .63, 'Edited cutoff missing')
        solid = json.loads(next(payload.rglob('*_solid.mat')).read_text('utf-16-le'))
        params = {p['name']: p['parameters'][0] for group in solid['graphinstances']
                  for p in group.get('custom_parameters', [])}
        check(params['EmissiveFactor']['value'] == [7.875]*3, 'Edited HDR missing')
        header = payload/(params['Emissive_TEX']['path']+'.header')
        with Image.open(io.BytesIO(header.read_bytes()[28:])) as image:
            check(image.convert('RGBA').tobytes() == bytes(color)*64, 'Edited pixels missing')
        print('Re-exported artist edits from a standalone copy. Threshold, emission and HDR matched.')


if __name__ == '__main__':
    if 'bpy' in sys.modules and '--' in sys.argv:
        if sys.argv[-1] == 'edit':
            edit_packed(Path(sys.argv[-2]))
        else:
            author(Path(sys.argv[-2]), bool(int(sys.argv[-1])))
    else:
        main()
