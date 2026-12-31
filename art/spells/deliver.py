# SPDX-License-Identifier: MIT
"""Make an offline atlas. The archive uses an allowlist, never a directory dump."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

from ledger import HERE, OUT, ROOT, read_score


def gallery(out, works, local=True):
    aliases = defaultdict(list)
    if local and (out/'audit.json').exists():
        for ref in json.loads((out/'audit.json').read_text('utf-8'))['refs']:
            if ref['code']:
                aliases[ref['code']].extend([ref['label'],*ref['gemIds']])
    payload = []
    for w in works:
        code=w['code']
        folder=out/code
        complete=all((folder/name).is_file() and (folder/name).stat().st_size for name in
                     ('ready.json','preview.webm','cover.png',code+'.blend'))
        item={k:w[k] for k in ('code','id','titleZh','titleEn','category','markers','author','license','candidateSkillIds')}
        payload.append(dict(item,ready=complete,aliases=sorted(set(aliases[code])-{''})))
    data=json.dumps(payload,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
    template=(HERE/'gallery.html').read_text('utf-8')
    if template.count('__SCORE_JSON__')!=1:
        raise ValueError('Missing gallery insertion point')
    return template.replace('__SCORE_JSON__',data),sum(w['ready'] for w in payload)


def bundle(out,work):
    code=work['code']
    folder=out/code
    path=folder/(code+'.zip')
    sources=[folder/file for file in (code+'.blend','preview.webm','cover.png','ready.json')]
    if not all(file.is_file() and file.stat().st_size for file in sources):
        return
    license_file=ROOT/'LICENSE'
    meta={k:v for k,v in work.items() if k not in ('blendFile','previewFile','coverFile')}
    meta.update(blendFile=code+'.blend',previewFile='preview.webm',coverFile='cover.png')
    info=json.dumps(meta,ensure_ascii=False,indent=2).encode('utf-8')
    if path.exists() and path.stat().st_mtime_ns >= max(p.stat().st_mtime_ns for p in [*sources,license_file,HERE/'score.tsv',HERE/'ledger.py',HERE/'deliver.py']):
        return
    partial=path.with_suffix('.new.zip')
    with zipfile.ZipFile(partial,'w') as archive:
        for file in [*sources,license_file]:
            archive.write(file,file.name)
        archive.writestr('work.json',info)
    partial.replace(path)


def public_files(out,works):
    yield 'LICENSE',ROOT/'LICENSE'
    for ext in ('*.py','*.tsv','*.md','*.html'):
        for f in sorted(HERE.glob(ext)):
            yield 'art/spells/'+f.name,f
    for w in works:
        code=w['code']
        for key in ('blendFile','coverFile','previewFile'):
            path=Path(w[key])
            yield code+'/'+path.name,out/code/path.name
        yield code+'/ready.json',out/code/'ready.json'
        yield code+'/'+code+'.zip',out/code/(code+'.zip')


def pack(out, works, path):
    html,count=gallery(out,works,False)
    if count!=len(works):
        raise ValueError(f'{count} of {len(works)} ready, will not archive a partial atlas')
    partial=path.with_suffix('.new.zip')
    hashes=[]
    with zipfile.ZipFile(partial,'w',allowZip64=True) as z:
        z.writestr('index.html',html,compress_type=zipfile.ZIP_DEFLATED)
        public=[]
        for w in works:
            item=w.copy()
            for key in ('blendFile','coverFile','previewFile'):
                item[key]=w['code']+'/'+Path(w[key]).name
            public.append(item)
        z.writestr('works.json',json.dumps(dict(works=public),ensure_ascii=False,indent=2),compress_type=zipfile.ZIP_DEFLATED)
        for name,file in public_files(out,works):
            data=file.read_bytes()
            z.writestr(name,data,compress_type=zipfile.ZIP_DEFLATED if file.suffix in ('.json','.md','.html','.py','.tsv') else zipfile.ZIP_STORED)
            hashes.append(hashlib.sha256(data).hexdigest()+'  '+name)
        z.writestr('SHA256SUMS.txt','\n'.join(hashes)+'\n')
    with zipfile.ZipFile(partial) as z:
        bad=z.testzip()
        if bad:
            raise RuntimeError('Archive CRC failure at '+bad)
    partial.replace(path)
    print('Archive bytes',path.stat().st_size)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=OUT)
    parser.add_argument('--zip',type=Path,help='Create a portable archive of every work, source and preview')
    args=parser.parse_args()
    out=args.output.resolve()
    out.mkdir(parents=True,exist_ok=True)
    works=list(read_score())
    for work in works:
        bundle(out,work)
    html,count=gallery(out,works)
    (out/'index.html').write_text(html,encoding='utf-8')
    shutil.copyfile(ROOT/'LICENSE',out/'LICENSE')
    print(f'{count}/{len(works)} ready')
    if args.zip:
        pack(out,works,args.zip)


if __name__=='__main__':
    main()
