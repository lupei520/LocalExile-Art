"""Package already cleaned public works as portable, independent offline galleries."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import gallery


def player(entries, root):
    gallery.ROOT = root
    items = []
    for work in entries:
        normalized = gallery.normalize(work, 24)
        if not normalized or not normalized[1]['blend']:
            raise ValueError('Incomplete work: '+work['id'])
        item, paths = normalized
        item['media'] = {key: path.relative_to(root).as_posix() for key, path in paths.items()}
        items.append(item)
    priorities = {'ART-'+key: i for i, key in enumerate(gallery.PRIORITY)}
    items.sort(key=lambda w: priorities.get(w['id'], 100))
    web = ROOT/'web'
    page = (web/'gallery.html').read_text('utf-8')
    css = (web/'gallery.css').read_text('utf-8')
    js = (web/'gallery.js').read_text('utf-8')
    payload = json.dumps({'catalog': False, 'items': items}, ensure_ascii=False,
                         separators=(',', ':')).replace('<', chr(92)+'u003c')
    page = page.replace('href="/"', 'href="./index.html"').replace('/sigil.svg', 'sigil.svg')
    page = page.replace('<link rel="stylesheet" href="/gallery.css">', '<style>'+css+'</style>')
    page = page.replace('<script type="module" src="/gallery.js"></script>',
                        '<script id="offline" type="application/json">'+payload+'</script>' +
                        '<script type="module">'+js+'</script>')
    if 'id="offline"' not in page or '/gallery.css' in page:
        raise ValueError('Check HTML template')
    return page.encode('utf-8')


def pack(root, manifest, dest):
    works = json.loads(manifest.read_text('utf-8'))['works']
    group = manifest.parent.name if manifest.parent != root/'public/art' else '00-Studies'
    filename = 'Exile-VFX-'+group+'.zip'
    target = dest/filename
    files = {manifest.relative_to(root).as_posix(): manifest.read_bytes(),
             'index.html': player(works, root), 'sigil.svg': (ROOT/'web/sigil.svg').read_bytes(),
             'LICENSE': (ROOT/'LICENSE').read_bytes()}
    files['README.txt'] = ('LocalExile-Art · '+group+' · '+str(len(works))+' 件 Blender 原创动画'+chr(10)+
        '完整解压后双击 index.html。工程、封面和视频位于 public/art。使用 Blender 5.2.3 打开工程，F12 渲染。'+chr(10)+
        '要合并浏览多个包，请将各包的 public 文件夹合并到项目根目录，运行 python -X utf8 gallery.py --open。'+chr(10)+
        'LocalExile-Art contributors · AI 使用 Blender 制作 · MIT · 技能对应关系待人工验收。'+chr(10)+
        'https://github.com/lupei520/LocalExile-Art'+chr(10)).encode('utf-8-sig')
    hashes = []
    with zipfile.ZipFile(target.with_suffix('.part'), 'w') as z:
        def add(name, data):
            hashes.append(hashlib.sha256(data).hexdigest()+'  '+name)
            z.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED if name in files else zipfile.ZIP_STORED)
        for name, data in files.items():
            add(name, data)
        for w in works:
            for key, ext in [('blendFile','.blend'),('previewFile','.webm'),('coverFile','.png')]:
                path = manifest.parent/(w['id']+ext)
                if path.relative_to(root).as_posix() != w[key] or not path.resolve().is_relative_to(root):
                    raise ValueError('Unexpected path for '+w['id'])
                add(w[key], path.read_bytes())
        z.writestr('SHA256SUMS.txt', chr(10).join(hashes)+chr(10))
    with zipfile.ZipFile(target.with_suffix('.part')) as z:
        if z.testzip() or len(z.namelist()) != len(set(z.namelist())):
            raise ValueError('Archive failed verification: '+filename)
    target.with_suffix('.part').replace(target)
    print(filename, len(works), target.stat().st_size, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='Clean media staging root')
    parser.add_argument('dest', type=Path, help='ZIP output directory')
    args = parser.parse_args()
    args.dest.mkdir(parents=True, exist_ok=True)
    root = args.root.resolve()
    art = root/'public/art'
    for manifest in [art/'works.json', *sorted((art/'spells').glob('*/works.json'))]:
        pack(root, manifest, args.dest)
