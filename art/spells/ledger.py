# SPDX-License-Identifier: MIT
"""The score is hand-authored. Blender does not require the game or its data."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import zlib

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / '.local' / 'spells'
VERSION = '1.0.0'
MOTIONS = {}


def register(module, names, category, markers):
    for name in names.split():
        MOTIONS[name] = module, category, [(int(t),s) for t,s in (m.split('/') for m in markers.split())]


register('combat','fireball','投射物','1/聚能 11/飞行 38/引爆 54/余烬')
register('combat','chain','连锁','1/聚能 15/首击 19/跳跃传导 40/末端放电 54/消散')
register('combat','nova','新星','1/蓄势 13/外扩 23/次生波 44/结晶消退')
register('combat','missile','投射物','1/聚能 10/发射 27/穿行与触发 47/残迹')
register('combat','orbfield','法球','1/凝聚 10/球体成形 15/脉冲 45/坍缩')
register('combat','sparknet','投射物','1/聚能 10/分散 23/跳跃 40/熄灭')
register('weather','strike','落雷','1/标记 18/引雷 25/落击 44/地表余电')
register('weather','rain','降落','1/预兆 8/自上而下 14/多点命中 43/散落')
register('weather','front','地形','1/蓄势 12/破土 26/延伸 46/崩解')
register('weather','cyclone','旋涡','1/卷起 9/旋转 27/剪切 48/卷散')
register('weather','channel','光束','1/收束 14/引导 28/放射 49/断流')
register('weather','wave','波前','1/收束 9/推出 26/越过目标 46/尾迹')
register('weather','blast','爆破','1/标记目标 12/累积 20/触发窗口 42/消退')
register('weather','geyser','喷发','1/引发 12/破土 16/抛射 40/落点')
register('sigils','aura','光环','1/点亮 4/铺展 10/环绕与持续 51/解除')
register('sigils','guard','护盾','1/蓄势 8/合拢 30/拦截 45/卸能')
register('sigils','curse','诅咒','1/定位 9/落印 22/束缚 49/解离')
register('sigils','bond','连接','1/双端定位 10/连结 13/能量传导 51/断开')
register('conjure','summon','召唤','1/引灵 7/显形 26/响应 51/归隐')
register('conjure','device','陷阱与图腾','1/部署 12/启动 19/触发 45/退场')
register('conjure','brand','烙印','1/施放 7/迁移 19/附着激活 45/消散')
register('ritual','portal','传送门','1/聚合 6/开启 21/维持 52/闭合')
register('ritual','travel','位移','1/定位 10/离开 14/位移 24/抵达与余迹')
register('ritual','blade','刀光','1/聚合 7/锻形 20/切入 47/散锋')
register('ritual','tendril','触须','1/施放 9/延伸 19/接触 41/断流')
register('ritual','offering','奉献','1/画阵 3/显形 9/转化 30/余波')
register('ritual','banner','战旗','1/插旗 6/展开 19/飘动 54/收旗')
register('ritual','runes','符阵','1/刻印 17/传导 34/释放 49/消退')
# More motion families below.


def read_score(path=HERE/'score.tsv'):
    seen, mapped = set(), set()
    for line in path.read_text('utf-8-sig').splitlines():
        if not line or line.startswith('#'):
            continue
        code, zh, en, motion, ink, gesture, cover, targets = line.split('\t')
        targets = targets.split(',')
        if not re.fullmatch('[gx][0-9]{4}',code) or code in seen:
            raise ValueError(f'Duplicate or invalid work ID {code}')
        if mapped.intersection(targets) or len(set(targets)) != len(targets) or not all(targets):
            raise ValueError(f'Duplicate or invalid binding at {code}')
        if not (1 < int(cover) < 64):
            raise ValueError(f'Invalid cover frame at {code}')
        seen.add(code)
        mapped.update(targets)
        module, category, marks = MOTIONS[motion]
        work = dict(id='ART-SP-'+code.upper(),code=code,titleZh=zh,titleEn=en,
                    generator=module+'.'+motion,motion=motion,gesture=gesture,ink=ink,
                    seed=zlib.crc32(('localexile-art/v1/'+code).encode()) & 0x7fffffff,
                    category=category,frames=[1,64],coverFrame=int(cover),loop=False,
                    stages=[v for _,v in marks],markers=marks,version=VERSION,
                    author='LocalExile-Art contributors · Codex 辅助创作',license='MIT',
                    relatedEffectIds=[],candidateSkillIds=targets,status='待验收',
                    sourceFile=f'art/spells/{module}.py')
        for key,filename in [('blendFile',code+'.blend'),('previewFile','preview.webm'),('coverFile','cover.png')]:
            work[key] = f'.local/spells/{code}/{filename}'
        yield work


def audit(tables,works):
    def table(name):
        return json.loads((tables/(name+'.json')).read_text('utf-8-sig'))
    types,skills,gems,effects,grants,tags = map(table,('ActiveSkillType','ActiveSkills','SkillGems','GemEffects','GrantedEffects','GemTags'))
    spell = next(i for i,r in enumerate(types) if r['Id']=='Spell')
    tag = next(i for i,r in enumerate(tags) if r['Id']=='spell')
    active = {i:a for i,a in enumerate(skills) if spell in a['ActiveSkillTypes']}
    lookup = {key:w['code'] for w in works for key in w['candidateSkillIds']}
    aliases, unresolved = {}, []
    for gem in gems:
        if gem['IsSupport']:
            continue
        for j in gem['GemVariants']:
            e = effects[j]
            g = e['GrantedEffect']
            idx = None if g is None else grants[g]['ActiveSkill']
            if idx in active:
                aliases.setdefault(idx,set()).add(e['Id'])
            elif tag in e['GemTags']:
                unresolved.append(e['Id'])
    references = []
    for i,a in active.items():
        key, title = a['Id'],a['DisplayedName'].strip()
        code = lookup.get(key)
        if key.startswith('empty_action_spell'):
            state = '空动作'
        elif title.startswith(('[' ,'...')) or 'playtest' in key:
            state = '测试或占位'
        elif not title:
            state = '未命名'
        elif i in aliases:
            state = '宝石'
        else:
            state = '其他命名'
        references.append(dict(skill=key,code=code,label=title,group=state,gemIds=sorted(aliases.get(i,()))))
    return dict(rows=len(active),gemRows=len(aliases),variants=sum(map(len,aliases.values())),
                groups=dict(Counter(r['group'] for r in references)),
                missing=[r['skill'] for r in references if not r['code'] and r['group']!='空动作'],
                orphaned=sorted(set(lookup)-{r['skill'] for r in references}),unresolved=unresolved,
                refs=references)


def write(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n','utf-8')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--tables',type=Path,help='Optional local lookup. Only the private report contains game table aliases.')
    ap.add_argument('--output',type=Path,default=OUT)
    args = ap.parse_args()
    works = list(read_score())
    write(args.output/'works.json',dict(schemaVersion=1,toolchain=dict(blender='5.2.3 LTS',renderEngine='BLENDER_EEVEE',fps=24,resolution=[1280,720],externalAssets=False,audio=False),preview=dict(width=1280,height=720,fps=24,codec='VP9',audio=False),works=works))
    print('Works:',len(works),'Candidate links:',sum(len(x['candidateSkillIds']) for x in works))
    if args.tables:
        report = audit(args.tables,works)
        write(args.output/'audit.json',report)
        print({k:(len(v) if isinstance(v,list) else v) for k,v in report.items() if k!='refs'})
        if any(report[k] for k in ('missing','unresolved','orphaned')):
            raise SystemExit(1)


if __name__=='__main__':
    main()
