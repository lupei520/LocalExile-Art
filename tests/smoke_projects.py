"""Pack successful synchronous roundtrips and reopen every extracted preview after relocation."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import sys
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from converter.vfxbridge.common import blender, digest, dump, inside, load, run, works
from converter.vfxbridge.bundles import resource_path


def check_blender(folder):
    import bpy
    job = load(folder/'preview/report.json')
    scene = bpy.context.scene
    recipe = (Path(bpy.data.filepath).parent / scene['poe_assembly']).resolve()
    expected = {inside(folder, a['source']) for a in load(recipe)['assets']}
    actual = {Path(bpy.path.abspath(lib.filepath)).resolve() for lib in bpy.data.libraries if not lib.is_missing}
    if (recipe != folder/'recipe.json' or actual != expected or len(actual) != len(job['layers'])
            or any(im.library and not im.packed_file for im in bpy.data.images)):
        raise ValueError('移动后引用或内嵌贴图错误')
    tris = sum(len(obj.data.loop_triangles) for obj in scene.objects if obj.type == 'MESH')
    if tris != job['scene']['triangles'] or [scene.frame_start,scene.frame_end] != job['scene']['frames']:
        raise ValueError('解压后预览计数不同')
    print('Moved project OK', tris, len(expected), flush=True)


def build(uid, src, out):
    dest = out/uid
    run([sys.executable,'-B','-X','utf8',ROOT/'bridge.py','pack-project','--input',src/uid/'first','--out',dest],
        out/(uid+'.log'), timeout=5400)
    report = load(dest/'report.json')
    archive = dest/'project.zip'
    if not report['ok'] or report['sha256'] != digest(archive):
        raise ValueError('压缩包核对失败')
    with tempfile.TemporaryDirectory(prefix='移动工程 ',dir=out) as tmp:
        folder = Path(tmp)
        with ZipFile(archive) as z:
            for name in z.namelist():
                inside(folder,resource_path(name)).parent.mkdir(exist_ok=True,parents=True)
                inside(folder,name).write_bytes(z.read(name))
        files = load(folder/'project.json')['files']
        if files != report['files'] or any(digest(inside(folder,k)) != h for k,h in files.items()):
            raise ValueError('解压后摘要不符')
        blender(Path(__file__).resolve(), [folder], dest/'reopen.log',folder/'preview/preview.blend')
    return {k:report[k] for k in ('sha256','bytes','layers')}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args()
    src, out = args.input.resolve(strict=True),args.out.resolve()
    ids = sorted(k for k,v in load(src/'audit.json')['works'].items() if v['ok'])
    if not ids or set(ids) - works().keys():
        p.error('请选择往返检查批次')
    out.mkdir(parents=True,exist_ok=False)
    rows,errors = {},{}
    with ThreadPoolExecutor(max_workers=2) as workers:
        jobs = {workers.submit(build,uid,src,out): uid for uid in ids}
        for item in as_completed(jobs):
            uid = jobs[item]
            try:
                rows[uid] = item.result()
            except Exception as exc:
                errors[uid] = str(exc)
            print(uid, 'FAIL' if uid in errors else 'OK', flush=True)
            dump(out/'projects.json',dict(works=rows,errors=errors))
    print(len(rows),'reopened,',len(errors),'failed')
    return int(bool(errors))


if __name__ == '__main__':
    if 'bpy' in sys.modules and '--' in sys.argv:
        check_blender(Path(sys.argv[-1]).resolve())
    else:
        sys.exit(main())
