"""Build a private, searchable index of resource names in local metadata exports."""
from __future__ import annotations

import argparse
import collections
import json
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
import tempfile
import time
import zipfile

ROOT = Path(__file__).resolve().parent
STATE = ROOT / '.local'
DEFAULT_SOURCE = ROOT.parent / 'local exile' / 'data'
DB = STATE / 'catalog.sqlite'
SCHEMA = 6
TYPES = {'ao': '动画对象', 'epk': '效果包', 'pet': '粒子', 'trl': '拖尾', 'fxgraph': '特效图', 'ot': '对象模板', 'act': '动作', 'aoc':'动画配置'}
FAMILIES = {'skill': '技能', 'monster': '怪物与首领', 'projectile': '投射物', 'beam': '光束',
            'buff': '增益与异常', 'ground': '地面', 'hit': '打击', 'mtx': '商城外观',
            'world': '场景', 'item': '物品', 'other': '其他'}
# File extensions are deliberately bounded. This is a reference index, not an asset unpacker.
EXT_PATTERN = '|'.join(sorted(TYPES, key=len, reverse=True))
REF = re.compile(rf'''(?i)\b(metadata[/\\][^"'\x00-\x1f<>|:*?]{{1,360}}?\.(?:{EXT_PATTERN}))(?![\w./\\-])''')
CHECK = re.compile(rb'(?i)metadata[/\\]')
CAMEL = re.compile(r'(?<=[a-z0-9])(?=[A-Z])')
CUT = re.compile(r'[^a-z0-9\u3400-\u9fff]+')
INVALID_PATH = re.compile(r'[\x00-\x1f\x7f<>:"|?*]')

def folded(s):
    return CUT.sub('',s.lower())

def clean(s):
    return re.sub('/+', '/', s.replace('\\','/')).lower().strip('/')


def metadata_path(value):
    path = clean(value.strip())
    if (len(path) > 512 or not path.startswith('metadata/') or INVALID_PATH.search(path)
            or any(not p or p in {'.', '..'} for p in path.split('/'))):
        return ''
    return path


def glossary():
    entries = {}
    for line in (ROOT / 'names.tsv').read_text('utf-8-sig').splitlines():
        if not line or line.startswith('#'):
            continue
        word, *keys = line.split()
        for key in keys:
            entries[folded(key)] = word
    return entries


def read_rows(path):
    if not path.exists():
        return []
    data = json.loads(path.read_bytes())
    return data if isinstance(data, list) else []


def lookup_row(rows, key):
    if type(key) is int and 0 <= key < len(rows) and isinstance(rows[key], dict):
        return rows[key]
    return {}


def strings(data):
    if isinstance(data,str):
        yield data
    elif isinstance(data,(list,dict)):
        for item in (data if isinstance(data,list) else data.values()):
            yield from strings(item)


def group(path, sources):
    if 'microtransaction' in path or '/mtx/' in path or any(t.startswith('Microtransaction') for t in sources): return 'mtx'
    if 'MiscBeams' in sources or 'beam' in path: return 'beam'
    if 'Projectiles' in sources or any(s in path for s in ('/projectile','/prj_','_projectile','_proj.')): return 'projectile'
    if 'GroundEffects' in sources or 'ground_effect' in path: return 'ground'
    if 'BuffVisuals' in sources or any(s in path for s in ('statusailments','/aura','/buff','/curse','/debuff')): return 'buff'
    if any(s in path for s in ('weapon_hit','/impacts/','/on_hit','/hit_','/blood/','elemental_damages')) or 'MeleeTrails' in sources or 'DamageParticleEffects' in sources: return 'hit'
    if any(s in path for s in ('/monster','/boss','/unique_boss','/atziri/','/shaper/','/elder/','/sirus/','/maven/','/exarch/','/eater_of_worlds/')): return 'monster'
    if any(s in path for s in ('/environment','/weather','/terrain','/mapdevice','/quest','/cinematic','/hideout')): return 'world'
    if '/item' in path or 'ItemVisualEffect' in sources or 'DropEffects' in sources: return 'item'
    if '/spells/' in path or '/skills/' in path or '/melee/' in path: return 'skill'
    return 'other'


def relevant(path, table=''):
    ext=path.rsplit('.',1)[-1]
    if not path.startswith('metadata/') or ext not in TYPES: return False
    return (any(v in path for v in ('/effects/','/particles/','/fx/','/vfx/','/effect/')) or ext in ('epk','pet','trl','fxgraph')
            or (ext=='ao' and table in {'MiscAnimated','MiscBeams','Projectiles','GroundEffects','BuffVisuals','DropEffects','ChestEffects','DamageEffectVariations','Footprints','Melee','GeometryChannel'}))


def source_path(given=None):
    if given: return Path(given).resolve()
    if os.environ.get('EXILE_DATA'): return Path(os.environ['EXILE_DATA']).resolve()
    cfg = STATE/'source.txt'
    return Path(cfg.read_text('utf-8').strip()) if cfg.exists() else DEFAULT_SOURCE


def fingerprint(src, path_list):
    archive=src/'game-files.zip'
    paths=[p.stat() for p in (archive,ROOT/'names.tsv',path_list,*sorted((src/'tables').glob('*.json'))) if p.is_file()]
    return [str(src),SCHEMA,len(paths),sum(p.st_size for p in paths),max((p.st_mtime_ns for p in paths),default=0)]


def decode_metadata(raw):
    if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        return raw.decode('utf-16', errors='replace')
    # Some exported descriptors have no BOM. In both byte orders, a path's
    # ASCII letters reveal the encoding even if surrounding text is non-ASCII.
    lowered = raw.lower()
    for encoding in ('utf-16-le','utf-16-be'):
        offset = lowered.find('metadata'.encode(encoding))
        if offset >= 0 and offset % 2 == 0:
            return raw.decode(encoding, errors='replace')
    return raw.decode('utf-8-sig', errors='replace')


def build(source, target=DB, path_list=None):
    src=Path(source).resolve(); tables=src/'tables'; archive=src/'game-files.zip'
    target=Path(target).resolve()
    previous={}
    if target.is_file():
        old=None
        try:
            old=sqlite3.connect(target)
            if old.execute('PRAGMA user_version').fetchone()[0] == SCHEMA:
                previous={row[0]:row[1] for row in old.execute('SELECT path,title FROM effects')}
        except sqlite3.DatabaseError:
            # A damaged or older index is not a reliable comparison baseline.
            previous={}
        finally:
            if old is not None: old.close()
    if path_list is not None and not Path(path_list).is_file():
        raise FileNotFoundError(f'路径清单不存在：{path_list}')
    path_list=Path(path_list).resolve() if path_list is not None else target.parent/'client-paths.txt'
    files=sorted(tables.glob('*.json'))
    if not (archive.is_file() or files or path_list.is_file()):
        raise FileNotFoundError('需要 game-files.zip、tables/*.json 或客户端路径清单')
    stamp=fingerprint(src,path_list)
    started=time.monotonic()
    resources={}
    links=set()
    def add(path, source, alias=None, ref=None):
        if path not in resources:
            resources[path]=(set(),set(),set())
        sources,names,refs=resources[path]
        sources.add(source)
        if alias: names.add(alias)
        if ref: refs.add(ref)
    animated=read_rows(tables/'MiscAnimated.json')
    ground=read_rows(tables/'GroundEffectTypes.json')
    active=read_rows(tables/'ActiveSkills.json')
    skill_names={}
    for row in active:
        if not isinstance(row,dict):continue
        label=row.get('DisplayedName','')
        if isinstance(label,str) and label:
            for field in (label,row.get('Id','')):
                if isinstance(field,str) and field: skill_names.setdefault(folded(field),label)
    vocab=glossary()
    for f in files:
        raw=f.read_bytes()
        if not CHECK.search(raw) and not raw.startswith((b'\xff\xfe', b'\xfe\xff')) and f.stem not in ('MiscBeams','MiscObjects'):continue
        data=json.loads(raw)
        if not isinstance(data,list):continue
        for index,row in enumerate(data):
            if not isinstance(row,dict):continue
            alias=row.get('Id') or row.get('Name') or ''
            if not isinstance(alias,str):alias=''
            alias=alias.replace('\\','/').rsplit('/',1)[-1]
            if f.stem=='GroundEffects':
                name=lookup_row(ground,row.get('GroundEffectTypesKey')).get('Id')
                if isinstance(name,str) and name:alias=name
            extra=[]
            if f.stem=='MiscBeams':
                extra.append(lookup_row(animated,row.get('MiscAnimated')).get('AOFile',''))
            if f.stem=='MiscObjects':
                value=row.get('EffectVirtualPath')
                name=metadata_path(value) if isinstance(value,str) else ''
                if name.startswith('metadata/effects/'):
                    extra.append(name if name.endswith('.ot') else name+'.ot')
            for s in strings([row,extra]):
                for match in REF.finditer(s):
                    path=metadata_path(match[1])
                    if relevant(path,f.stem):add(path,f.stem,alias,f'{f.stem}[{index}]')
    print(f'Tables: {len(files)} • {len(resources)} unique paths',flush=True)
    scan=collections.Counter()
    if archive.is_file():
        with zipfile.ZipFile(archive) as z:
            members = [(name, member) for member in z.infolist()
                       if not member.is_dir() and (name := metadata_path(member.filename))]
            for name, _ in members:
                if relevant(name):
                    add(name,'game-files.zip');scan['named']+=1
            for name, member in members:
                if not name.endswith(('.ao','.ot','.amd','.et','.ecf')): continue
                scan['checked']+=1
                content=decode_metadata(z.read(member))
                for match in REF.finditer(content):
                    path=metadata_path(match[1])
                    if path!=name and (path in resources or relevant(path)):
                        add(path,'references')
                        links.add((name,path))
    if path_list.is_file():
        with path_list.open(encoding='utf-8-sig') as stream:
            for line in stream:
                path=metadata_path(line)
                if path in resources or relevant(path): add(path,'client')
    if archive.is_file():
        for name, _ in members:
            if name in resources: add(name,'game-files.zip')
    if not resources: raise ValueError('未找到特效路径，保留原有目录')
    print(f'Index: {len(resources)} paths, {len(links)} references',flush=True)
    target.parent.mkdir(exist_ok=True,parents=True)
    fd,tmp_name=tempfile.mkstemp(dir=target.parent,prefix=target.name+'.',suffix='.tmp')
    os.close(fd)
    tmp=Path(tmp_name)
    con=None
    try:
        con=sqlite3.connect(tmp)
        con.execute(f'PRAGMA user_version={SCHEMA}')
        con.executescript('''
        PRAGMA journal_mode=OFF;
        CREATE TABLE effects(path TEXT PRIMARY KEY, title TEXT, alias TEXT, family TEXT, ext TEXT, sources TEXT, refs TEXT, keywords TEXT, names TEXT, weight INTEGER);
        CREATE TABLE links(owner TEXT, target TEXT, PRIMARY KEY(owner, target)) WITHOUT ROWID;
        CREATE TABLE changes(kind TEXT NOT NULL, path TEXT NOT NULL, title TEXT NOT NULL, PRIMARY KEY(kind,path)) WITHOUT ROWID;
        CREATE TABLE config(data TEXT);
        ''')
        priorities=['fireball','ice_nova','arc','cyclone','frostbolt','lightning_arrow','flamedash','vortex','molten_strike','righteous_fire','freezing_pulse','flicker_strike']
        def records():
            for path,(sources,names,refs) in sorted(resources.items()):
                ext=path.rsplit('.',1)[-1]; parts=path.rsplit('.',1)[0].split('/')
                family=group(path,sources)
                aliases=sorted(names,key=lambda v:(len(v),v))
                terms=[folded(a) for a in aliases]+[folded(t) for t in reversed(parts[2:])]
                cn=list(dict.fromkeys(vocab[s] for s in terms if s in vocab))
                en=list(dict.fromkeys(skill_names[s] for s in terms if s in skill_names and len(s)>2))
                label=(aliases or en or [parts[-1]])[0]
                label=' '.join(CAMEL.sub(' ',label).replace('_',' ').split())
                if label.islower(): label=label.title()
                if cn:
                    label=cn[0]+' · '+label
                name_terms=[label,*cn,*en,*aliases,parts[-1]]
                # Keep field boundaries: unrelated adjacent tags should not form a hit.
                keywords=' '.join(filter(None,map(folded,[path,*path.split('/'),*name_terms,*sorted(sources),FAMILIES[family],TYPES[ext]])))
                search_names=' '+' '.join(dict.fromkeys(filter(None,map(folded,name_terms))))+' '
                priority=next((i for i,key in enumerate(priorities) if key in parts[2:]),80)
                rank=(0 if ext=='ao' else 400)+(0 if aliases else 200)+(100 if family=='mtx' else 0)+priority+(0 if any(folded(a) in vocab for a in aliases) else 85)
                yield (path,label,json.dumps(aliases,ensure_ascii=False),family,ext,json.dumps(sorted(sources)),json.dumps(sorted(refs)),keywords,search_names,rank)
        con.executemany('INSERT INTO effects VALUES(?,?,?,?,?,?,?,?,?,?)',records())
        con.executemany('INSERT INTO links VALUES(?,?)',sorted(links))
        has_baseline=target.is_file() and bool(previous)
        added=sorted(resources.keys()-previous.keys()) if has_baseline else []
        removed=sorted(previous.keys()-resources.keys()) if has_baseline else []
        if has_baseline:
            current_titles=dict(con.execute('SELECT path,title FROM effects'))
            con.executemany('INSERT INTO changes VALUES(?,?,?)',
                            [('added',path,current_titles[path]) for path in added]
                            + [('removed',path,previous[path] or Path(path).stem) for path in removed])
        con.executescript('''CREATE INDEX reverse_links ON links(target,owner); CREATE INDEX by_rank ON effects(weight,path);
        CREATE INDEX by_family ON effects(family,ext); CREATE INDEX by_type ON effects(ext); CREATE INDEX changes_by_kind ON changes(kind,path);''')
        summary={'stamp':stamp,'total':len(resources),'sourceTables':len(files),'links':len(links),'checked':scan['checked'],'names':scan['named'],
                 'client':sum('client' in v[0] for v in resources.values()),'hasList':path_list.is_file(),
                 'hasBaseline':has_baseline,'changeAdded':len(added),'changeRemoved':len(removed),
                 'types':dict(con.execute('SELECT ext,count(*) FROM effects GROUP BY ext')),
                 'families':dict(con.execute('SELECT family,count(*) FROM effects GROUP BY family')),
                 'built':time.strftime('%Y-%m-%d %H:%M:%S'),'hasArchive':archive.exists()}
        con.execute('INSERT INTO config VALUES(?)',(json.dumps(summary),))
        con.commit()
        con.close()
        con=None
        os.replace(tmp,target)
    finally:
        if con is not None: con.close()
        tmp.unlink(missing_ok=True)
    if target==DB: (STATE/'source.txt').write_text(str(src),'utf-8')
    print(f'Ready in {time.monotonic()-started:.1f}s',summary['types'],flush=True)
    return summary


def connect(path=DB):
    return sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)


def stats(path=DB):
    if not path.exists(): return {}
    db=connect(path)
    try: return json.loads(db.execute('SELECT data FROM config').fetchone()[0])
    finally: db.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description='从 LocalExile 导出的 data 目录或客户端路径清单建立本地特效索引')
    parser.add_argument('source',nargs='?',type=Path)
    parser.add_argument('--db',type=Path,default=DB,help='索引 SQLite 路径，默认 .local/catalog.sqlite')
    parser.add_argument('--path-list',type=Path,help='显式指定客户端路径清单，默认取索引旁的 client-paths.txt')
    args=parser.parse_args()
    try:
        build(source_path(args.source),args.db,args.path_list)
    except (OSError,ValueError,sqlite3.Error,zipfile.BadZipFile) as exc:
        parser.exit(1,f'建库失败：{exc}\n')
