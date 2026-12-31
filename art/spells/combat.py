# SPDX-License-Identifier: MIT
"""Projectile, lightning and impact studies."""
from loom import (Mesh, V, O, X, Y, Z, UP, EYE, WHITE, polar, unit, arc, line,
                  orient, steps, clamp, ease, sin, cos, pi, tau, Random)
from elements import (spark, sparks, spool, pool, crest, orb, gather, flame, bolt,
                      flight, impact)

A = V((-3.56,-.87,1.04))
B = V((2.83,.49,.56))


def fireball(s):
    gather(s,A,1,16,1.35)
    spark(s,A,12,.58)
    s.section('02 · Combustion')
    def path(t):
        return A.lerp(B,t**1.24)+Z*.65*sin(pi*t)
    flight(s,path,11,40,.54,tail=16.,jets=21)
    rng = s.rand
    for i in range(5):
        t = 17+i*4
        sparks(s,path((t-11)/29),t,1.02,21,16,s.c,-X*.83,.69,.42)
    s.section('03 · Detonation')
    impact(s,B,38,1.33,'fire',25)
    pool(s,V((B.x,B.y,0)),38,63,2.8)
    flame(s,B-Z*.46,39,62,1.88,.87,X*.34,24)


def chain(s):
    mode = s.mode
    root = V((-4.46,-.6,.95))
    gather(s,root,1,19,1.01)
    s.section('02 · Relays')
    nodes = [root,V((-1.93,.82,1.42)),V((.08,-1.85,.74)),V((1.83,1.21,1.38)),V((4.,-.48,.89))]
    links = [(0,1),(1,2),(2,3),(3,4)]
    if mode=='split':
        nodes[1] = V((-.99,.06,1.17))
        nodes[2] = V((2.91,-2.52,.36))
        nodes[3] = V((2.55,2.08,1.55))
        links = [(0,1),(1,2),(1,3),(1,4)]
    elif mode=='oscillate':
        links += [(4,3),(3,2),(2,1)]
    elif mode=='vaal':
        nodes = [Z*.82]+[polar(i*tau/7,3.48,.91) for i in range(7)]
        links = [(0,1),(0,4),(1,2),(4,5),(2,3),(5,6),(6,7),(7,1),(3,4)]
        spool(s,nodes[0],5,23,2.14)
        bolt(s,root,nodes[0],12,14)
    for j,(a,b) in enumerate(links):
        f = 15+(j*4 if mode=='chain' else j//2*5 if mode=='vaal' else 5*min(j,1) if mode=='split' else j*4)
        p,q = nodes[a],nodes[b]
        bolt(s,p,q,f,23 if j<4 else 16,.064,7)
        spark(s,q,f+2,.81,s.c,13)
        sparks(s,q,f+2,1.26,34,15,s.a,unit(q-p)*.48,.72)
        crest(s,V((q.x,q.y,0)),f+3,1.18,17,style='line',wide=.16)
    impact(s,nodes[links[-1][1]],40,1.,'flash',23)


def glacier(s,p,f,r,life=28,n=27):
    rng = s.rand
    for j in range(3):
        m = Mesh()
        for i in range(n//3):
            a = (i*3+j)*tau/n+rng.uniform(-.14,.14)
            stem = polar(a,rng.uniform(.16,.61)*r,-.04)
            tip = polar(a,rng.uniform(.72,1.04)*r,r*rng.uniform(.16,.58))
            m.shard(stem,tip,rng.uniform(.025,.071)*r,s.c,1.31,.29,6,j*.71)
            m.stroke([stem,stem.lerp(tip,.29)+polar(a+pi/2,.023*r),tip],s.h,.008*r,4.,.2)
            for k in range(3):
                v = tip-stem
                side = polar(a+(-1)**k*1.3,.083*r)+Z*.052*r
                q = stem+v*(.3+.12*k)
                m.shard(q,q+v*.23+side,.028*r,s.h,1.13)
        s.add('Hoarfrost · crystal lattice',m,f+j,f+life+j,p,
              [(f+j,(.14,.14,.02)),(f+j+7,(.86,.86,1.17)),(f+j+11,1.),(f+j+life,(1.12,1.12,.02))])


def nova(s):
    mode = s.mode
    sites = [(O,18,3.26)]
    if mode in ('bolts','rolling'):
        flight(s,lambda t:A.lerp(B,t),5,39,.31,'crystal')
        sites = [(V((x,.12*x,0)),16+8*j,1.85) for j,x in enumerate([-2.1,.31,2.56])]
    elif mode in ('vaal','repeat'):
        sites = [(O,13,2.15)]+[(polar(j*tau/4,2.07),23+j*3,1.72) for j in range(4)]
    elif mode=='deep':
        sites = [(O,24,3.57)]
        crest(s,O,2,3.47,23,s.a,'line',reverse=True)
    gather(s,sites[0][0]+Z*.55,1,sites[0][1]+1,1.54)
    s.section('02 · Expanding wave')
    for p,f,r in sites:
        life = min(31,60-f)
        spark(s,p+Z*.24,f,r*.41)
        pool(s,p,f,62,r*1.4)
        crest(s,p,f,r,life,style='wave',wide=.16)
        crest(s,p+Z*.11,f+5,r*.83,life-2,s.h,'wild',tilt=.051)
        sparks(s,p,f,r*1.2,126,life,s.c,lift=.54,fall=.45)
        if s.spec['ink']=='ice':
            glacier(s,p,f+1,r*.92,life,36 if mode=='deep' else 24)
            if mode=='deep':
                glacier(s,p,f+6,r*.6,life-2,15)
        elif s.spec['ink'] in ('volt','storm'):
            for j in range(9):
                a = tau*j/9
                bolt(s,p+polar(a,r*.71,.35),p+polar(a+tau/9,r*.71,.35),f+6+j%3,life-9,.034,2)
        if mode in ('ring','reverse'):
            crest(s,p+Z*.12,f+12,r,life-5,s.a,'wave',reverse=True)
    s.section('03 · Afterglow')
    sparks(s,sites[-1][0],34,2.7,108,29,s.h,lift=.7,fall=.52)


def missile(s):
    mode = s.mode
    cold = s.spec['ink'] in ('ice','tide')
    dark = s.spec['ink'] in ('void','venom','blood')
    kind = 'dark' if dark else 'crystal' if cold else 'plasma'
    gather(s,A,1,16,1.26)
    s.section('02 · Projectile')
    if mode in ('pierce','wicked','knife','spear','icicle','split','shard'):
        kind = 'needle' if mode not in ('pierce','wicked') else kind
        n = 3 if mode in ('spear','icicle') else 1
        for j in range(n):
            y = Y*(j-1)*.73 if n>1 else O
            stop = V((4.75,.47,.89))+y
            flight(s,lambda u:A.lerp(stop,u**1.33),10+j*5,37+j*5,.32 if n==1 else .215,kind,jets=6)
            spark(s,A.lerp(stop,.74),29+j*5,.71)
            sparks(s,A.lerp(stop,.74),29+j*5,1.24,28,18,s.c,X)
        if mode in ('wicked','pierce'):
            for j in range(3):
                crest(s,A.lerp(stop,.37+.22*j),21+j*5,1.18,21,tilt=1.29)
            if mode=='wicked':
                flight(s,lambda t:B.lerp(A,t)-UP*.7*sin(t*pi),33,55,.19,'dark',s.a,jets=5)
        if mode=='split':
            for j in range(5):
                target = V((4.81,(j-2)*1.21,.54+abs(j-2)*.29))
                flight(s,lambda u:A.lerp(stop,.58).lerp(target,u),27,47,.164,'needle',jets=4)
        if mode=='shard':
            glacier(s,B-Z*.5,30,1.44,26,18)
    elif mode in ('fan','rain','circle','triple','volley','arrows','prismatic','scatter','spiral','counter','twin','swarm','torrent','retaliate','barrage','shotgun'):
        radial = mode in ('circle','spiral','counter','twin')
        if radial:
            spool(s,O+Z,2,18,2.23)
            bolt(s,A,Z,9,9,.044,2)
        n = {'circle':15,'spiral':18,'counter':6,'twin':2,'swarm':11,'triple':3,'prismatic':3,'volley':6,'shotgun':9}.get(mode,7)
        is_blade = s.spec['ink'] in ('steel','bone','ice')
        for j in range(n):
            q = j/(n-1)
            f = 13+int(q*(20 if mode in ('barrage','spiral','volley','torrent') else 5))
            origin = Z*.93 if radial else A+Y*(q-.5)*.31
            theta = j*tau/n*(1.88 if mode=='spiral' else 1)
            aim = polar(theta,3.73,.39) if radial else V((3.11-abs(q-.5)*1.78,(q-.5)*5.03,.61))
            if mode in ('rain','arrows'):
                aim.z = .01
            if mode in ('volley','barrage'):
                aim = V((3.62,1.6*sin(3.7*j),.71+.45*cos(j*2)))
            if mode=='swarm':
                origin += Z*sin(j)*.48+Y*cos(j)*.77
            curve = (q-.5)*2.66 if mode in ('swarm','scatter','retaliate','counter') else .29
            tint = (s.h,s.c,s.a)[j%3] if mode in ('prismatic','triple') else s.c
            flight(s,lambda u:origin.lerp(aim,u)+UP*curve*sin(pi*u),f,f+19,.14 if n>6 else .25,
                   'knife' if is_blade else kind,tint,tail=7,jets=3)
            spark(s,aim,f+18,.43,tint)
            if j%2==0:
                sparks(s,aim,f+18,1.14,19,12,tint,lift=.61)
            if mode=='rain':
                s.add('Blade · embedded',Mesh().shard(Z*.76,O,.102,s.h,2.2),f+18,61,aim,rot=(0,-.44,0))
    else:
        def curve(u):
            drift = (1-(1-u)**2) if mode=='brake' else u
            p = A.lerp(B,drift)
            if mode in ('homing','wisp','coil','leech','spiralshot'):
                p += sin(pi*u)*(UP*cos(u*5.5)+Y*sin(u*7.5))*1.21
            if mode in ('mortar','seed','bone','bomb'):
                p += Z*(8*u*(1-u))
            if mode in ('slow','icebolt'):
                p.z += .32*sin(u*pi)
            return p
        t = 45 if mode in ('slow','icebolt','brake') else 37
        flight(s,curve,10,t,.53 if mode in ('slow','icebolt','heavy','bomb') else .353,kind,tail=12)
        if mode in ('icebolt','slow','homing','coil'):
            for i in range(5):
                p = curve(.14+i*.172)
                crest(s,p,14+i*5,.74+i*.103,15,s.a if i%3==0 else s.c,'line',1.38)
        s.section('03 · Residue')
        impact(s,B,t-2,1.1,'cold' if cold else 'flash' if dark else 'fire',min(63-t+2,24))
        if mode in ('leech','drain','desperate','wisp','homing','siphon'):
            origin,dest = (A,B) if mode=='desperate' else (B,A)
            flight(s,lambda u:origin.lerp(dest,u)+UP*1.16*sin(pi*u),t,t+18,.16,'dark',s.a,9.,6)
            spool(s,dest,t+7,63,1.44,s.a)
        if mode in ('floes','creep','seed','acid','bone'):
            pool(s,B-Z*.56,t-2,63,2.84)
            for j in range(4):
                p = B-Z*.54+polar(j*2.18,.45+j*.34)
                if mode=='bone':
                    glacier(s,p,t+j*2,.71,15,9)
                else:
                    crest(s,p,t+j*2,1.21 if mode!='floes' else 1.77,16,style='wild')


def orbfield(s):
    mode = s.mode
    mobile = mode in ('ball','orbit','roll','eye','final','transient','pull','bounce','repel','wash','hydro','wheel','pursuit','spiral')
    def path(u):
        center = O+Z*1.24
        if mode in ('orbit','spiral'):
            return center+polar(u*tau*1.13,2.35*(1. if mode=='orbit' else u),.41*cos(u*7.))
        if mobile:
            p = A.lerp(B,u)+Z*.51
            if mode in ('bounce','repel','roll'):
                p.z = .21+abs(sin(pi*u*3))*(2.06-u)
            if mode in ('wash','hydro'):
                p = A.lerp(B,ease((u-.26)*2.11))+Z*.69
            return p
        return center
    gather(s,path(0),1,17,1.28)
    s.section('02 · Orbit and pulses')
    dark = mode in ('void','rend','pull','gravity','anomaly','blackhole')
    cold = mode in ('winter','eye','transient','final','hydro','wash','crystal')
    r = .94 if dark or not mobile else .48
    if mobile:
        flight(s,path,10,49,r,'dark' if dark else 'crystal' if cold else 'plasma',tail=9,jets=10)
    else:
        body = orb(Mesh(),r,s.h,s.c,s.d,'dark' if dark else 'crystal' if cold else 'plasma',22)
        s.add('Suspended nucleus',body,8,58,path(0),[(8,.01),(18,1.),(46,1.18),(58,.02)],
              [(8,(0,0,0)),(58,(1.5,1.13,6.28))])
    if dark:
        o = path(.5)
        for j in range(4):
            spool(s,o,4+j*8,30+j*9,3.91-j*.21,s.a if j==1 else s.c,2.09)
            sparks(s,o,5+j*8,4.11,73,26,s.c,lift=.73,fall=.28,inward=True)
        m = Mesh()
        for i in range(36):
            t = i/36
            m.stroke(arc(O,1.25+1.74*t,i*2.4,tau*(1-t*.73),n=56),s.c.lerp(s.d,t),.059*(1-t)+.005,1.61)
        s.add('Lens · accretion disc',m,8,56,o,[(8,.13),(23,1.),(42,1.12),(56,.01)],
              [(8,(.1,.32,0)),(56,(.1,.32,-4.51))],noise=True)
        if mode in ('rend','gravity','anomaly'):
            for k in range(5):
                bolt(s,o+polar(k*1.28,3),o,17+k*5,14,.033,3,s.a)
    elif mode in ('bounce','repel','roll','wheel'):
        for j in range(1,4):
            f = 9+j*13
            p = path(j/3)
            impact(s,p,f,.62+j*.063,'fire' if mode=='roll' else 'flash',15)
            if mode=='repel':
                for k in (-1,1):
                    flight(s,lambda t:p+Y*k*2.11*t+UP*sin(pi*t),f,f+10,.17,'plasma',jets=3)
    elif cold:
        count = 11 if mode in ('eye','transient') else 7
        for j in range(count):
            t = (j+1)/(count+1)
            f = 42+j if mode=='final' else int(12+30*t)
            p = path((f-10)/39)
            a = (j-3)*.42+pi if mode=='final' else j*2.39
            q = p+polar(a,1.8 if mobile else 3.61,-.73)
            if mode in ('wash','hydro'):
                crest(s,p-Z*.71,f,1.72,15,s.c,'wave',tilt=.21*j)
                if mode=='hydro':
                    bolt(s,p,q,f+2,8,.041,2,s.a)
            else:
                flight(s,lambda u:p.lerp(q,u)+UP*sin(u*pi)*.39,f,f+10,.173,'needle',jets=3)
                sparks(s,q,f+8,.84,21,10,s.h)
        if mode=='transient':
            glacier(s,path(.5),19,1.63,22,21)
    else:
        n = 13 if mode in ('squall','intense','static') else 8
        for j in range(n):
            f = int(13+33*j/n)
            p = path((f-10)/39)
            q = p+polar(j*2.4,1.78 if mobile else 3.26,-.63)
            bolt(s,p,q,f,9,.048,3)
            spark(s,q,f+2,.39)
            if 'field' in mode or mode=='intense':
                crest(s,p,f,1.69+.12*j,14,style='line',tilt=j*.71)
            if mode in ('storm','squall') and j%2==0:
                bolt(s,q,q+polar(j*2.4+pi/2,1.6),f+4,9,.033,2)
    s.section('03 · Collapse')
    p = path(1.)
    crest(s,p-Z*.49,45,1.92,18,style='wild',reverse=dark)
    sparks(s,p,44,2.16,97,19,s.h,lift=.73,inward=dark)


def sparknet(s):
    mode = s.mode
    radial = mode in ('radial','vaal','fireworks')
    p = Z*.55 if radial else A-Z*.51
    gather(s,p,1,14,1.36)
    s.section('02 · Skipping sparks')
    n = 17 if mode=='vaal' else 11
    for j in range(n):
        start = 10+j%7
        end = 39+s.rand.randrange(12)
        if mode=='erratic':
            end = 22+s.rand.randrange(29)
        aim = polar(j*tau/n,3.74,.35) if radial else V((s.rand.uniform(1.4,4.55),s.rand.uniform(-2.8,2.8),.48))
        def path(u):
            v = p.lerp(aim,u)
            return v+V((sin(15*u+j)*.44,sin(17*u+3*j)*1.06,abs(sin(u*14))*.53))*sin(pi*u)
        flight(s,path,start,end,.104,'plasma',tail=5,jets=3)
        for i in range(2):
            k = .25+i*.44
            bolt(s,path(k),path(k+.12),int(start+(end-start)*k),7,.027,2)
        sparks(s,aim,end-1,.83,16,13,s.h,lift=.47)
    if mode=='vaal':
        crest(s,p,17,3.77,31,style='wild')
