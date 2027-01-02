"""Build an offline shelf from three verified local output trees. Distributes nothing."""
from collections import Counter
from html import escape
from pathlib import Path
import argparse
import json
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from converter.vfxbridge.common import digest, dump, inside, load, works
from converter.vfxbridge.bundles import validate_files, portable_manifest


def inventory(folder, uid, title, audit, render, project):
    base = inside(folder/'all',uid)
    preview = inside(folder/'previews',uid)
    source = load(base/'first/report.json')
    built = validate_files(base/'rebuilt')
    stats = load(base/'report.json')
    paths = [(preview/'preview.blend',render['sha256']), (preview/'cover.png',render['cover']['sha256']),
             (folder/'projects'/uid/'project.zip',project['sha256']), (Path(source['archive']),audit['zipSha256'])]
    if (not stats['ok'] or not audit['ok'] or not source['ok'] or project['layers'] != audit['assets']
            or any(audit[k] != v for k,v in stats['summary'].items()) or any(digest(p) != h for p,h in paths)):
        raise ValueError(f'检查后文件发生变化 {uid}')
    with ZipFile(paths[-1][0]) as z:
        before = json.loads(z.read('b2p-manifest.json'))
    a,b = [{item['path']:item['sha256'] for item in doc['files']} for doc in (before,built)]
    if a.keys() != b.keys():
        raise ValueError(f'原生路径变化 {uid}')
    changed = Counter(''.join(Path(p).suffixes) for p in a if a[p] != b[p])
    with ZipFile(base/'rebuilt/native.zip') as z:
        if (json.loads(z.read('b2p-manifest.json')) != portable_manifest(built)
                or sorted(z.namelist()) != sorted(['b2p-manifest.json']+['payload/'+k for k in b])):
            raise ValueError(f'重建 ZIP 清单不符 {uid}')
        import hashlib
        for name, sha in b.items():
            if hashlib.sha256(z.read('payload/'+name)).hexdigest() != sha:
                raise ValueError(f'ZIP 内容变化 {uid} {name}')
    return dict(id=uid,title=title, layers=audit['assets'], samples=audit['samples'],frame=render['cover']['frame'],
                triangles=audit['corners']//3, vertices=audit['vertices'][0], projectBytes=project['bytes'],
                nativeBytes=(base/'rebuilt/native.zip').stat().st_size, files=len(a), changes=dict(changed),
                world=audit['maxMotionErrors']['world'],normal=audit['maxCornerErrors']['normal'])


def tile(row):
    uid = row['id']
    name = escape(row['title'])
    group = 'vfx' if uid.startswith('ART-VFX-') else 'spell'
    return f'''<article data-group="{group}" data-uid="{uid}" data-layers="{row['layers']}">
<button class="shot" aria-label="放大 {name}"><img loading="lazy" alt="{name} 的同步预览" src="previews/{uid}/cover.png"><span>第 {row['frame']} 帧</span></button>
<section><div class="key">{uid} <b>{row['layers']} 层</b></div><h2>{name}</h2>
<p>{row['triangles']:,} 三角面　·　{row['samples']:,} 次采样</p>
<div class="downloads"><a href="projects/{uid}/project.zip" download="{uid}-project.zip">编辑工程 <small>{row['projectBytes']/1048576:.1f} MB</small></a>
<a href="all/{uid}/rebuilt/native.zip" download="{uid}-native.zip">重建原生包</a></div>
<details><summary>逐层对照和文件位置</summary><p>世界坐标最大误差 {row['world']:.3g}<br>法线向量差 {row['normal']:.3g}<br>原生文件 {row['files']:,} 份，字节变化 {sum(row['changes'].values()):,} 份</p>
<a href="all/{uid}/对照报告.md">对照报告</a>　<a href="all/{uid}/report.json">数据</a>　<a href="previews/{uid}/">预览目录</a>　<a href="all/{uid}/first/">分层目录</a></details></section></article>'''


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path,help='包含 all、previews、projects 的本地批次目录')
    p.add_argument('--name',default='成果总览')
    args = p.parse_args()
    folder=args.folder.resolve(strict=True)
    audit=load(folder/'all/audit.json')
    previews=load(folder/'previews/previews.json')
    projects=load(folder/'projects/projects.json')
    entries=works()
    items=audit['works']
    if (not items or items.keys()!=previews['works'].keys() or items.keys()!=projects['works'].keys()
            or items.keys()!=load(folder/'all/sources.json').keys() or items.keys()-entries.keys()
            or previews['errors'] or projects['errors'] or audit['summary']['failed']):
        p.error('往返、同步预览和编辑工程包尚未全部完成')
    html, data = [inside(folder,args.name+ext) for ext in ('.html','.json')]
    if html.exists() or data.exists():
        raise FileExistsError(args.name)
    rows=[inventory(folder,uid,entries[uid]['titleZh'],items[uid],previews['works'][uid],projects['works'][uid])
          for uid in sorted(items,key=lambda x: (not x.startswith('ART-VFX-'),x))]
    totals = audit['summary']
    changes = sum((Counter(item['changes']) for item in rows),Counter())
    stats = dict(totals, files=sum(item['files'] for item in rows), changes=dict(changes))
    template=(ROOT/'web/roundtrips.html').read_text('utf8')
    page=(template.replace('<!--ART-->',chr(10).join(map(tile,rows))).replace('<!--COUNT-->',str(len(rows)))
          .replace('<!--LAYERS-->',str(stats['assets'])).replace('<!--SAMPLES-->',f"{stats['samples']:,}")
          .replace('<!--VERTICES-->',f"{stats['vertices'][0]:,}").replace('<!--FILES-->',f"{stats['files']:,}")
          .replace('<!--CHANGES-->',f"{sum(changes.values()):,}").replace('<!--REPORT-->',escape(data.name)))
    dump(data,dict(summary=stats,works=rows))
    with html.open('x',encoding='utf-8') as stream:
        stream.write(page)
    print(html,len(rows),stats['files'],dict(changes))


if __name__=='__main__':
    main()
