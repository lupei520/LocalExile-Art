"""Run python -B tests/smoke_motion.py on the local self-test and published VFX.

Each invocation keeps its logs, fresh imports and numeric results under
.local/bridge-lab/motion-exam. The source bundles and builds are read-only.
"""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = 'b2p-manifest.json'
sys.path.insert(0, str(ROOT))
from vfxbridge.common import LOCAL
LAB = LOCAL / 'bridge-lab'
from vfxbridge.compare_scene import compare, read, require


def main():
    from vfxbridge.common import BLENDER, STATE, inside, run, works

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work', action='append',
                        help='Published work to include alongside the self-test (default both)')
    args = parser.parse_args()
    if args.work and set(args.work) - works().keys():
        parser.error('请指定现有作品编号')
    sources = {'probe': LAB / 'bundle'}
    for work in args.work or ['ART-VFX-003', 'ART-VFX-005']:
        base = STATE / 'builds' / work
        sources[work] = inside(base, read(base / 'current.json')['build']) / 'native.zip'

    parent = LAB / 'motion-exam'
    parent.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(dir=parent))
    print('Motion test output', root, flush=True)
    for label, source in sources.items():
        folder = root / label
        folder.mkdir()
        env = dict(TEMP=str(folder), TMP=str(folder), TMPDIR=str(folder))
        print(label, source, flush=True)
        if source.is_dir():
            manifest = read(source / MANIFEST)
            require({'static', 'rigged', 'effect'} <= {a['kind'] for a in manifest['assets']},
                    'Expected the complete B2P self-test bundle')
        else:
            with zipfile.ZipFile(source) as archive:
                manifest = json.loads(archive.read(MANIFEST))
            require(any(a['kind'] == 'effect' and a['animations'] for a in manifest['assets']),
                    f'No animated effect in {source}')
        (folder / MANIFEST).write_text(json.dumps(manifest), 'utf-8')
        for op, src, dest in [('import', source, 'first'),
                              ('export', folder / 'first/recipe.json', 'export'),
                              ('import', folder / 'export/native.zip', 'second')]:
            run([sys.executable, '-B', '-X', 'utf8', ROOT / 'vfxbridge' / '__main__.py', op, '--input', src,
                 '--out', folder / dest], folder / (dest + '.log'), env=env, timeout=5400)
        run([BLENDER, '-b', '--factory-startup', '--disable-autoexec', '--python-exit-code', '1',
             '-P', Path(__file__).resolve(), '--', folder], folder / 'motion.log', env=env)
        for asset in read(folder / 'motion.json'):
            print(asset['name'], asset['samples'], 'samples, maximum absolute errors',
                  asset['errors'], flush=True)


def inspect_imports(folder):
    source = read(folder / MANIFEST)['assets']
    exported = {a['name']: a for a in read(folder / 'export' / MANIFEST)['assets']}
    require({a['name'] for a in source} == exported.keys(), 'Asset list changed')
    results = []
    for spec in source:
        other = exported[spec['name']]
        for key in ('kind', 'fps', 'animations'):
            require(spec[key] == other[key], f'{spec["name"]} changed {key} during export')
        blend = spec['name'] + '.blend'
        results.append(compare(folder/'first'/blend, folder/'second'/blend, spec, require_movement=True))
    (folder / 'motion.json').write_text(json.dumps(results, indent=2, allow_nan=False), 'utf-8')


if __name__ == '__main__':
    if 'bpy' in sys.modules and '--' in sys.argv:
        inspect_imports(Path(sys.argv[sys.argv.index('--') + 1]))
    else:
        main()
