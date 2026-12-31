# SPDX-License-Identifier: MIT
"""Invocation, totems, triggers and brands. The summons are abstract talismans."""
from loom import (V, O, X, Y, Z, UP, EYE, Mesh, polar, arc, line, steps, unit,
                  orient, clamp, sin, cos, pi, tau)
from elements import (bolt, flight, orb, spark, sparks, flame, gather, spool, pool, impact, crest)
from sigils import seal, glyph, emblem, corona


def effigy(s,shape,n):
    m = Mesh()
    m.shard(-Z*.67,Z*.59,.44,s.d,2.1,.69,6)
    m.wash(O,.89,s.c,.48)
    m.star(-Y*.43+Z*.14,.32,s.h,3.9,4,.2)
    if shape in ('blade','bow','sword','staff','axe','relic'):
        m = Mesh()
        if shape=='bow':
            m.stroke([X*(t-.5)*2+Z*(sin(t*pi)*.71-.26) for t in steps(27)],s.h,.067,2.91)
            m.stroke(line(-X-Z*.26,X-Z*.26),s.a,.015,2.97,.11)
            m.shard(-Z*.54,Z*.86,.066,s.c,2.46)
        elif shape=='relic':
            m.shard(-Z*.64,Z*.64,.43,s.c,2.34,.5,8)
            for i in range(3):
                m.stroke(arc(O,.67+i*.13,ax=polar(i*1.14),ay=Z,n=52),s.h,.024,3.61,0)
        else:
            m.shard(-Z*.54,Z*1.32,.184,s.c,2.53,.31,4)
            m.shard(-Z*1.15,-Z*.27,.093,s.a,2.97)
            m.shard(-X*.48-Z*.38,X*.48-Z*.38,.105,s.h,3.33,.5)
            if shape in ('axe','staff'):
                m.stroke(arc(Z*.54,.64,0,pi,X,Z),s.h,.17,2.9)
        return m
    if shape in ('wing','ghost','bird','insect','skull','spider','tail','wolf','snake','cat','bear','crab','beast'):
        for k in (-1,1):
            m.shard(X*.21*k-Y*.32+Z*.36,X*.52*k-Y*.11+Z*.97,.132,s.h,1.7)
            m.shard(X*.05*k-Y*.42+Z*.25,X*.23*k-Y*.43+Z*.32,.049,s.a,6.)
            for j in range(n):
                t = j/n
                q = X*k*(1.25-.54*t)+Z*(1.21-1.88*t)
                if shape in ('spider','crab','insect'):
                    q = X*k*(.85+t*.29)+Y*(t-.5)*1.88-Z*.46
                    joint = q*.61+Z*.77
                    m.shard(joint,q,.064,s.h,1.71)
                    q = joint
                elif shape in ('wolf','cat','beast','bear'):
                    q = X*k*(.32+.52*t)+Z*(.42-.91*t)
                elif shape in ('skull','snake','tail'):
                    q = X*k*(.11+t*.49)+Z*(.46-t*1.51)
                m.shard(Z*.16,q,.114,s.c if j%2 else s.h,1.96,.48)
    else:
        m.shard(Z*.46,Z*1.13,.298,s.h,1.35,.6,5)
        for k in (-1,1):
            arm = X*k*.49+Z*.39
            m.shard(arm,arm+X*k*.37-Z*.73,.241 if shape=='golem' else .123,s.c,2.53)
            m.shard(arm-X*.31*k,arm+X*k*.42+Z*.08,.234,s.h,1.48,.46)
            m.shard(X*k*.14-Z*.32,X*k*.31-Z*.89,.131,s.c,1.83,.73)
        for j in range(n):
            a = j*tau/n
            m.shard(polar(a,.4,.24),polar(a,.83,.72+.34*sin(a*3.)),.122,s.c,1.76)
        if shape in ('mage','soldier','guard','archer','reaper','statue'):
            m.shard(X*.86-Z*.78,X*.86+Z*1.41,.065,s.a,2.63)
            if shape in ('reaper','archer'):
                m.stroke(arc(X*.68+Z*.55,.76,.22,pi,X,Z),s.h,.108,2.79)
    return m


def summon(s):
    shape,action,count = s.mode.split('-')
    n = int(count)
    gather(s,Z*.33,1,16,1.23)
    pset = [O] if n==1 else [X*(j-(n-1)/2)*2.27+Y*((-1)**j)*.81 for j in range(n)]
    if n>4 or action in ('ring','legion','sweep'):
        pset = [polar(j*tau/n,2.68) for j in range(n)]
    s.section('02 · Manifestation')
    for j,p in enumerate(pset):
        r = 1.33 if n==1 else .92 if n<5 else .69
        f = 7+j*2
        if action in ('fall','meteor','slam','crash'):
            crest(s,p,f,1.62*r,18,style='line',reverse=True)
        else:
            seal(s,p,f,57,r*1.23,'gem' if shape in ('relic','golem') else 'gate',5+j%3,detail=n<4)
        sparks(s,p,f,r*1.91,42,20,s.c,lift=1.11,fall=.16,inward=action not in ('rise','honor'))
        q = p+Z*(1.17*r)
        start = p-Z*.4
        if action in ('fall','meteor','crash'):
            start = q+Z*3.11
        if action in ('rush','chase','throw','pounce'):
            start -= X*2.21
            q -= X*.78
        d = V((1.98,.54,-.51)) if n==1 else polar(j*2.4,1.51,-.44)
        mid = q+Z*.29
        if action in ('rush','chase','pounce','throw','dive','dash'):
            mid = q+d
        elif action in ('slam','fall','meteor','crash','shatter'):
            mid = p+Z*.42
        elif action in ('ring','legion','sweep','orbit','swarm'):
            mid = q+polar(j*tau/n+pi/2,1.13)
        if action=='mirror':
            mid = q-X*p.x*1.61
        t = 30+min(j*2,10)
        moves = [(f,start),(f+11,q),(t-4,q+Z*.31),(t+3,mid),(t+10,mid+Z*.21),(61,mid+Z*.97)]
        if action=='meteor':
            moves = [(f,start),(t-6,start-Z*.12),(t,p+Z*.51),(t+6,q),(61,q+Z*.47)]
        spin = 5.73 if action in ('sweep','orbit','ring','legion','spin','shatter','slash') else .88
        m = effigy(s,shape,4+(j%3))
        s.add('Manifest · '+shape,m,f,62,moves,[(f,.01),(f+10,r),(t+7,r*.91),(54,r),(62,.02)],
              [(f,(0,-.41,-1.2)),(f+12,(0,0,0)),(t+6,(0,.31,spin)),(62,(0,-.17,spin+.48))])
        if action in ('archer','shoot','mage','bolt','barrage','smiting','sling','spray','hunt'):
            dest = q+d+X*.73
            if action in ('bolt','smiting'):
                bolt(s,q,dest,t,15,.067,5)
            else:
                flight(s,lambda u:q.lerp(dest,u)+UP*.48*sin(u*pi),t-3,t+10,.203,
                       'needle' if action in ('archer','shoot','hunt') else 'plasma',jets=4)
            spark(s,dest,t+8,.7)
        elif action in ('fall','meteor','crash','slam','shatter','flare','explode','consume','pounce'):
            impact(s,mid,t,.95*r,'fire' if action in ('meteor','flare','explode') else 'blade',21)
        elif action in ('ring','sweep','slash','legion','spin','reap','axe'):
            m = Mesh()
            for k in range(8):
                m.stroke(arc(O,.84+.077*k,k*.13,3.92,ay=Y+.21*Z,n=52),s.h if k%3==0 else s.c,.084 if k%2 else .023,2.43)
            s.add('Sweep · guardian',m,t-5,t+16,mid-Z*.33,[(t-5,.13),(t+2,r),(t+16,r*1.16)],[(t-5,-2.),(t+16,2.16)])
        elif action in ('guard','shield','heal','aura','safeguard','spirit','ascend','summon','mirror','ward'):
            corona(s,p,17+j*2,60,r*1.37,'scale',5,'edge' if action in ('guard','shield','ward') else 'climb')
        else:
            crest(s,mid-Z*.68,t,1.41*r,19,s.a,'wild')
        if action in ('horde','enrage','swarm','clone','chain','spirit','ascend'):
            bolt(s,mid,Z*2.83,t,14,.038,2,s.a)
    s.section('03 · Recall')
    sparks(s,Z*.43,37,3.12,116,26,s.h,lift=.86,inward=action in ('consume','mirror','recall'))


def device(s):
    shape,action,n = s.mode.split('-')
    n = int(n)
    totem = shape in ('totem','beacon','spire','idol','shrine')
    p = Z*(.12 if not totem else 0.)
    origin = V((-3.71,-.8,.81))
    if totem:
        spool(s,p,1,17,1.73)
    else:
        flight(s,lambda u:origin.lerp(p,u)+Z*2.*sin(pi*u),1,14,.177,'crystal',jets=4)
    seal(s,p,7 if totem else 12,57,1.47 if totem else 1.08,'sun' if totem else 'fang',n,detail=False)
    core = Mesh()
    if totem:
        core.shard(O,Z*3.11,.47,s.d,2.38,.77,6)
        for k in range(n):
            v = polar(k*tau/n,.47)
            core.shard(v*.46,v+Z*2.53,.169,s.c,1.67,.53)
            core.shard(v*.67+Z*1.36,v*1.97+Z*2.62,.14,s.h,1.32)
        core.wash(Z*2.01,1.03,s.c,1.06)
        glyph(core,'sun' if action in ('heal','sacred') else 'eye',Z*1.68-Y*.43,.26,s.h,s.a,X,Z)
    else:
        for j in range(n):
            v = polar(j*tau/n,.71)
            core.shard(v*.28,v+Z*(.21 if shape=='mine' else .66),.164,s.c,2.14,.64)
        orb(core,.311,s.h,s.c,s.d,'crystal')
    s.add('Mechanism · '+shape,core,6 if totem else 11,60 if totem else 44,p,
          [(6,.01),(17,1.),(23,.81),(27,1.14),(42,.92),(58,.01)],[(7,0),(58,1.61 if totem else 5.9)])
    spark(s,Z*(2.31 if totem else .42),18,.76,s.c)
    pool(s,O,11,60,2.61)
    s.section('02 · Activation')
    top = Z*(2.21 if totem else .39)
    if action in ('pulse','decoy','heal','authority','vaalheal','taunt','pull','convert','bond','detonate','protect','fountain'):
        for j in range(4):
            f = 17+j*7
            center = X*1.71 if action=='authority' else O
            crest(s,center,f,2.77+j*.42,22,s.c if j%2 else s.a,'wave',reverse=action in ('pull','decoy','taunt'))
            if action in ('heal','vaalheal','fountain','pull'):
                sparks(s,top,f,2.17,58,21,s.c,lift=1.,fall=.11,inward=action=='pull')
            if action in ('bond','detonate','convert','protect'):
                v = polar(j*pi/2,3.49,1.19)
                bolt(s,top,v,f,19,.045,2,noise=.021)
                emblem(s,v,f,min(f+22,62),'gem',.41)
        if action in ('detonate','vaalheal'):
            impact(s,Z*.61,37,1.71,'fire' if action=='detonate' else 'flash',24)
        if action=='protect':
            corona(s,O,15,60,2.6,'scale',7,'edge')
    elif action in ('flame','stable','sacred','ire','rotate','laser'):
        count = 1 if totem and action!='laser' else n
        for i in range(count):
            m = Mesh()
            a = i*tau/count
            for j in range(17):
                v = polar(a+.16*sin(j),3.66+.43*cos(j),-1.41 if totem else .74*sin(j*2))
                path = [v*u+Z*(.23*sin(9*u+j)+u*u*.46) for u in steps(21)]
                m.stroke(path,s.h if j%4==0 else s.c,.129 if j%2==0 else .039,1.75)
            rot = 0. if action=='stable' else .44 if action=='sacred' else 2.11 if action=='ire' else 4.91
            s.add('Jet · '+action,m,19,56,top,[(19,.04),(25,.94),(47,1.11),(56,.15)],[(19,-.52),(56,rot)],noise=action!='laser')
        if totem:
            seal(s,O,16,62,2.43,'sun',7)
    elif action in ('jaws','skewer','cage','spike'):
        for j in range(n):
            v = polar(j*tau/n,1.41)
            m = Mesh().shard(v,v*.12+Z*(3.46 if action=='skewer' else 1.98),.271,s.h,1.92,.34)
            s.add('Clasp · spring tooth',m,17,57,O,[(17,(1.32,1.32,.02)),(25,(1.3,1.3,.12)),(29,1.),(53,1.),(57,.01)])
        impact(s,Z*.28,24,1.13,'blade',22)
    elif action in ('fire','blast','firepack','shrapnel','large','cluster','smoke','bomb','shock','freeze','vortex'):
        r = 1.96 if action=='large' else 1.46
        hot = s.spec['ink']=='ember'
        impact(s,top,22,r,'fire' if hot else 'blade' if action=='shrapnel' else 'flash',31)
        if action in ('smoke','freeze','vortex','fire'):
            for i in range(5):
                flame(s,polar(i*2.42,1.26),24+i,62,1.87,.97,count=9)
        if action in ('cluster','firepack','shrapnel','shock','bomb'):
            for j in range(n):
                impact(s,polar(j*tau/n,2.41),29+2*j,.68,'fire' if hot else 'blade',17)
        if action=='smoke':
            spool(s,origin,28,48,1.72,reverse=True)
            bolt(s,origin,top,29,9,.041,2)
    else:
        for i in range(n):
            f = 21+int(i*16/n)
            a = (i/(n-1)-.5)*1.81 if action in ('fan','aim','sweep') else i*tau/n
            q = polar(a,3.34,.39)
            if action in ('beam','pain','siphon','zap','spire','overload','spark'):
                start = q+Z*3.81 if action in ('zap','spire','overload') else top
                bolt(s,start,q,f,14,.112 if action=='overload' else .061,4)
                if action in ('beam','siphon','pain'):
                    flight(s,lambda t:q.lerp(top,t),f,f+14,.114,'dark',s.a,jets=3)
                spark(s,q,f+4,.66)
            elif action in ('quake','swell','hollow','ice'):
                if action in ('quake','swell'):
                    for j in range(3):
                        crest(s,q*(j+1)/3,f+j*3,1.+(.32*j if action=='swell' else 0),16,style='wild')
                impact(s,q*.79,f,.7,'cold' if action in ('hollow','ice') else 'blade',18)
            else:
                flight(s,lambda t:top.lerp(q,t)+Z*sin(t*pi)*(1.82 if action in ('magma','sabotage') else .24),
                       f,f+12,.165,'needle' if s.spec['ink']=='ice' else 'plasma',jets=4)
                spark(s,q,f+11,.47)
                if action in ('sabotage','burst','charged','thunder','chain'):
                    crest(s,q,f+11,1.08,14,s.a,'wild')
        if action not in ('hollow','siphon','beam'):
            crest(s,O,21,2.94,26,style='wild')


def brand(s):
    sign,mode = s.mode.split('-')
    a,b = V((-2.69,0,1.41)),V((1.14,0,1.49))
    gather(s,a,1,13,1.19)
    flight(s,lambda t:a.lerp(b,t)+UP*.44*sin(pi*t),7,19,.24,'crystal',jets=5)
    seal(s,b-Z*1.48,11,60,1.84,sign,6,detail=False)
    path = [(11,a),(19,b),(55,b+Z*.18),(62,b+Z*.81)]
    if mode=='jump':
        path = [(11,a),(19,b),(27,b),(33,a),(39,a),(45,b)]
    if mode=='recall':
        path = [(11,a),(19,b),(33,b),(42,a)]
    emblem(s,path,11,62,sign,.62)
    s.section('02 · Activation')
    for i in range(4):
        f = 19+i*8
        p = a if (mode=='jump' and i==2) or (mode=='recall' and i==3) else b
        q = p+polar(i*2.39,2.22,-1.34)
        if mode in ('storm','jump','chain','charge','trigger'):
            bolt(s,p,q,f,13,.081,4)
            spark(s,q,f+2,.61)
            if mode=='chain':
                bolt(s,q,q-X*1.66,f+3,11,.042,2,s.a)
        elif mode in ('meteor','recall','volatile'):
            if mode!='volatile' or i==1:
                flight(s,lambda t:p+Z*(3.68-5.11*t*t),f-5,f+5,.56 if mode=='volatile' else .28,'plasma',jets=6)
                impact(s,p-Z*1.42,f+4,1.61 if mode=='volatile' else .81,'fire',16)
        else:
            crest(s,p-Z*1.23,f,1.31+i*.51,18,s.c,'wave',reverse=mode=='winter')
            sparks(s,p,f,1.84,39,18,s.a,inward=mode!='pulse')
    if mode in ('charge','burst','pulse','winter','trigger'):
        impact(s,b-Z,39,1.47,'cold' if mode=='winter' else 'flash',23)
