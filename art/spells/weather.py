# SPDX-License-Identifier: MIT
"""Falling bodies, cloud-to-ground discharges, and sculpted air and terrain."""
from loom import (X, Y, Z, O, UP, EYE, Mesh, V, arc, line, unit, polar, steps,
                  clamp, ease, orient, Random, sin, cos, pi, tau, sqrt)
from elements import (crest, bolt, flame, spark, sparks, spool, pool, impact,
                      orb, gather, flight)


def strike(s):
    mode = s.mode
    count = {'single':1, 'sky':1, 'judgement':1, 'storm':3,'vaal':7,'ring':7,
             'conduit':5, 'heavens':6, 'call':3,'cross':4,'thunder':2}.get(mode,4)
    pset = [polar(j*tau/count,2.56 if count>1 else 0) for j in range(count)]
    if mode in ('call','storm','chain','row'):
        pset = [V(((j-(count-1)/2)*2.42,.66*sin(j*4),0)) for j in range(count)]
    if mode in ('conduit','heavens','storm','vaal'):
        pset = [p*s.rand.uniform(.48,1.24) for p in pset]
    for j,p in enumerate(pset):
        f = 25+int(j*16/count) if mode not in ('conduit','ring','sky','cross') else 27+j%2
        size = 1.4 if count<3 else .91
        m = Mesh()
        for k in range(6):
            a = k*tau/6
            m.stroke(arc(O,size,a,.78,n=17),s.c,.027,3.)
            m.shard(polar(a,size),polar(a,size*.58),.071,s.h,3.)
        m.wash(O,size*1.25,s.d,.52,X,Y)
        s.add('Target · clockwork seal',m,1+j*2,f+6,p,[(1+j*2,.12),(12+j,1.),(f,.68),(f+6,1.1)],[(1,1.6),(f,-.36)])
        spool(s,p+Z*.19,5+j*2,f+2,size*1.26)
    s.section('02 · Return strokes')
    for j,p in enumerate(pset):
        f = 25+int(j*16/count) if mode not in ('conduit','ring','sky','cross') else 27+j%2
        r = 1.43 if count<3 else .86
        top = p+Z*5.7+X*(.64+sin(4*j))
        if mode in ('judgement','sky','pillar'):
            flight(s,lambda u:top.lerp(p,u*u),f-12,f+1,.36,'needle',tail=10)
            m = Mesh().stroke(line(O,Z*5.8),s.h,.42,5,.16)
            s.add('Shaft of light',m,f,f+16,p,[(f,.12),(f+2,1.),(f+16,(.01,.01,1.))])
        else:
            bolt(s,top,p,f-5,16,.077*r,7,noise=.095)
            bolt(s,top+X*.81,p,f+1,11,.03*r,4,s.a,.18)
        spark(s,p+Z*.1,f-2,r)
        crest(s,p,f,r*1.71,19,style='wild')
        sparks(s,p,f,r*1.8,59,21,s.c,lift=1.16)
        pool(s,p,f-1,62,2.18*r)
        if mode in ('conduit','chain','vaal'):
            bolt(s,p+Z*.21,pset[j-1]+Z*.24,f+2,10,.031,3,s.a)


def rain(s):
    mode = s.mode
    n = {'meteor':1,'torrent':19,'salvo':9,'skyfall':7,'deluge':17,'boulder':5,
         'impale':17,'blades':21,'volleys':23,'shower':13,'single':1,'pelting':23,
         'barrage':13,'carpet':16,'line':8,'rally':24,'red':12,'side':15,'wave':9}.get(mode,12)
    ice = s.spec['ink'] in ('ice','tide')
    blades = mode in ('blades','volleys','impale','rally','spines','steel')
    spool(s,O,1,22,2.44,s.c,.49)
    pool(s,O,1,59,4.4)
    s.section('02 · Descent')
    for j in range(n):
        u = j/max(1,n-1)
        dist = sqrt(u)*(3.21 if not blades else 2.64)
        p = polar(2.4*j,dist)
        big = j==0 and mode in ('meteor','storm','single','boulder','red','skyfall')
        r = 1.06 if big else s.rand.uniform(.14,.31)
        f = 14+int(u*28)
        if n==1:
            f = 27
        if blades or mode in ('line','carpet','side','wave'):
            f = 16+j//4*5
            p = X*(j//4*1.23-2.75)+Y*((j%4-1.5)*(.64+.94*u))
            if mode=='side':
                p = V((p.y,p.x,0))
            elif mode=='line':
                p = X*(u-.5)*6.8
                f = 15+int(u*28)
            elif mode=='rally':
                p = polar(j*tau/8+j//8*.27,1.18+j//8*.88)
        if mode=='salvo':
            p = X*2.1+p*.69
        start = p+V((-1.48 if not blades else -.62,.36,4.28 if not big else 5.32))
        if mode=='salvo':
            start = V((-3.26,.01,.63))
        if big:
            gather(s,start,1,f-4,.94)
        if blades:
            m = Mesh().shard(O,Z*1.35,.135,s.c,2.7,.83,4)
            m.shard(X*.32+Z*1.1,-X*.32+Z*1.1,.058,s.a,2.1,.5)
            m.stroke(line(O,Z*2.66),s.h,.038,4.2)
            s.add('Blade · falling crossguard',m,f-10,min(63,f+(20 if mode=='impale' else 13)),
                  [(f-10,start),(f-4,p+Z*2.77-X*.46),(f,p-Z*.14)],rot=(0,-.22,0))
        else:
            def path(t):
                return start.lerp(p,t*t)+UP*(sin(pi*t)*2.16 if mode=='salvo' else 0)
            flight(s,path,f-(15 if n==1 else 11),f+1,r,'crystal' if ice else 'plasma',jets=12 if big else 3,tail=7)
        if big:
            impact(s,p,f,1.46,'cold' if ice else 'fire',29)
        else:
            spark(s,p,f-1,.55 if not blades else .43,s.c,9)
            sparks(s,p,f,1.14,21,16,s.h,lift=.88)
            if j%2==0:
                crest(s,p,f,1.24,17,style='line')
        if mode in ('impale','storm','red','deluge') and j%3==0:
            flame(s,p,f,min(62,f+20),1.01,.39,count=7)


def front(s):
    mode = s.mode
    ice = s.spec['ink'] in ('ice','tide')
    wall = mode in ('wall','block','advance','burn','fork','moving','cage','prison','fence','barrier','curtain')
    ring = mode in ('prison','cage','crown','erupt','flood')
    origin = O if wall or ring else V((-3.7,0,.28))
    gather(s,origin+Z*.36,1,15,1.47)
    n = 16 if ring else 13 if wall else 9
    s.section('02 · Fault line')
    for j in range(n):
        u = j/(n-1)
        p = polar(u*tau,2.21) if ring else V(((u-.5)*7.,.54*sin(u*pi),0))
        f = 12+int((abs(u-.5)*22 if wall else u*27))
        if mode=='advance':
            f = 10+j*2
        h = (1.7+.81*sin(u*pi)) if wall else .72+u*1.34
        if mode=='fissure':
            p += Y*(.81 if j%2 else -.81)
        if mode in ('cage','prison'):
            h = 2.64
        end = min(63,f+(39 if wall else 20))
        if mode in ('burn','fork','moving','curtain'):
            loc = p if mode!='moving' else [(f,p-Y*1.7),(end,p+Y*1.94)]
            flame(s,loc,f,end,h*1.35,.61,X*.26,12)
        else:
            m = Mesh()
            rng = s.rand
            for i in range(6 if not ring else 3):
                foot = polar(rng.random()*tau,.37*rng.random())
                tip = foot+Z*h*(1 if i==0 else rng.uniform(.33,.97))+polar(rng.random()*tau,.51)
                if mode in ('cage','prison'):
                    tip -= p*.43
                m.shard(foot,tip,.39 if i==0 else .214,s.c if i%3 else s.h,1.35,.57,6)
                m.stroke([foot,foot.lerp(tip,.57)+X*.18,tip],s.h,.024,2.6,.1)
            m.wash(Z*.27,1.07,s.d,.47)
            s.add('Spires · shear plane',m,f,end,p,[(f,(.81,.55,.01)),(f+5,1.08),(f+8,1.),(end-6,.92),(end,(.48,.66,.01))],
                  [(f,(0,-.47,0)),(f+7,(0,.07,0)),(end,(0,.29,0))])
        if j%2==0:
            sparks(s,p,f,1.21,32,18,s.c,X*.27,.98)
            pool(s,p,f,end,1.58)
            if not wall:
                crest(s,p,f,.91+u*.88,18,style='wild')
    if mode in ('fork','barrier','fence','block'):
        bolt(s,V((-3.,-2.,.62)),Z,24,12)
        for j in (-1,1):
            flight(s,lambda t:Z*.93+t*(X*j*2.7+Y*2.2),30,49,.2,'plasma',s.a)
    if not wall:
        impact(s,p,39,1.12,'cold' if ice else 'blade',24)


def cyclone(s):
    mode = s.mode
    n = 3 if mode in ('trio','prismatic') else 1
    moving = mode in ('travel','prismatic','gale','projection','roam','sand')
    funnel = mode not in ('vortex','projection','maelstrom','grow','pool')
    for j in range(n):
        r = 1.14 if n>1 else 2.31 if funnel else 3.12
        pos = polar(j*tau/n,2.1) if n>1 else O
        path = [(3,pos-X*1.91),(24,pos-X*.53+Y*.62),(53,pos+X*1.74)] if moving else pos
        c = (s.c,s.a,s.h)[j]
        spool(s,pos-X*1.91 if moving else pos,1,16,r,c)
        s.section('02 · Helical currents')
        for band in range(3):
            m = Mesh()
            rng = s.rand
            for i in range(16):
                offset,phase = rng.uniform(.01,.68),rng.uniform(0,tau)
                def make(u):
                    z = offset+u*.43
                    radius = r*((.083+.93*z*z) if funnel else z)
                    height = (3.14 if n==1 else 2.3)*z if funnel else .24+.21*sin(z*pi)+.15*band
                    return polar(phase+u*(4.12+band*.84),radius,height)+X*(z*z*.53)
                m.stroke([make(t) for t in steps(54)],c if i%4 else s.h,r*(.086 if band==1 else .016),.58 if band else 1.86)
            for i in range(97):
                z = rng.random()
                a = rng.random()*tau
                v = polar(a,r*(.28+z*z) if funnel else r*z,3.2*z if funnel else .55+z*.24)
                m.dust(v,polar(a+pi/2,.08,.015),.013,c*3.82)
            s.add('Wind shear · layer '+str(band),m,5+band,63,path,
                  [(5,.04),(23 if mode!='grow' else 39,.92),(48,1.),(63,(1.17,1.17,.03))],
                  [(5,j),(63,j+8+band*3.14)],noise=band==1)
        for k in range(3):
            crest(s,pos+(X*(k-1)*1.68 if moving else O),9+k*14,r*.94,23,c,'wild')
    if mode in ('projection','travel','gale'):
        flight(s,lambda t:V((-3+6*t,.42,.74)),4,36,.32,'crystal')
    if mode=='maelstrom':
        sparks(s,Z,11,3.86,145,41,s.a,inward=True)


def channel(s):
    mode = s.mode
    a = V((-3.62,0,1.))
    b = V((3.46,0,.85))
    if mode in ('sweep','fan','branch','tendrils','escalate','eccentric','breath','widen','waves'):
        a = V((-3.08,0,1.))
    charge = 28 if mode in ('divine','piercing','holy','focus','charge','cannon','bomb') else 14
    gather(s,a,1,charge+1,1.43)
    if charge>20:
        for i in range(3):
            crest(s,a,2+i*4,1.77,18,s.c,'line',1.28,True)
            if mode!='piercing':
                bolt(s,a+polar(i*2.4,1.89,.74),a,4+5*i,13,.041,3)
    s.section('02 · Channel')
    fire = s.spec['ink'] in ('ember','sun') and mode not in ('divine','piercing','holy','cannon','judgement')
    n = {'split':3,'fan':5,'tendrils':7,'escalate':8,'eccentric':6,'branch':1,'holy':3,'dual':2,'storm':4,'barrage':6,'sweep':3,'reflect':3,'cross':2,'forked':3}.get(mode,1)
    if mode in ('tendrils','escalate','eccentric','arcs'):
        for i in range(4):
            for j in range(n):
                end = a+polar((j/(n-1)-.5)*2.01,(3.42+i*.69 if mode=='escalate' else 4.92),.49*sin(i+j))
                if mode=='eccentric' and i==3:
                    end += X*1.84
                bolt(s,a,end,12+i*9+j%2,11,.102 if i==3 else .051,5)
                if j%2==0:
                    spark(s,end,14+i*9,.5,s.c)
            crest(s,a,12+i*9,1.49,13,style='line')
        return
    for j in range(n):
        start = a.copy()
        q = b+Y*(j-(n-1)*.5)*min(1.93,5.6/max(n-1,1))
        f = charge
        if mode=='sweep':
            f += 9*j
        if mode=='barrage':
            f += 5*j
        if mode=='reflect':
            mirrors = [a,V((.11,2.51,1.1)),V((-.24,-2.13,.7)),b]
            start,q = mirrors[j:j+2]
            f += 4*j
        elif mode=='cross':
            start += Y*(1-2*j)*1.81
        if mode=='dual':
            start += Y*(j-.5)*1.18
        v = q-start
        x,y = orient(v)
        scale = .81 if n>1 else 1.75 if mode in ('piercing','focus','overheat') else 1.
        def ribbons(k):
            m = Mesh()
            for i in range(13):
                def at(u):
                    theta = i*2.4+u*(7.12+i*.39)-k*.43
                    amp = .052+.032*i
                    if mode in ('breath','widen','waves','vent'):
                        amp *= u*(2.14 if mode=='vent' else 4.33)
                    if mode in ('focus','piercing'):
                        amp *= 1.21-u
                    return start+v*u+amp*(x*cos(theta)+y*sin(theta))*(.85+.18*sin(k*.31+u*4))
                m.stroke([at(u) for u in steps(42)],s.c if i%4 else s.h,
                         scale*(.112 if i%3 else .037),1.75 if i%3 else 3.1,.44)
            m.stroke(line(start,q,22),s.h,scale*.091,7.8,.27)
            m.stroke(line(start,q,22),s.c,scale*.67,.66,.31)
            return m
        end = min(58,f+(15 if mode in ('sweep','barrage') else 35))
        s.morph('Column · helical filaments',ribbons,f,end,4,noise=fire,
                fade=[(f+2,.84),(f+5,.61),(end-6,1.)])
        spark(s,q,f+2,.87*scale,s.c)
        sparks(s,q,f+3,1.34,62,18,s.c,unit(v)*.21)
        pool(s,V((q.x,q.y,.02)),f,end,1.79)
        if mode in ('branch','crackle','split'):
            for i in range(6):
                p = start.lerp(q,.27+.088*i)
                bolt(s,p,p+X*1.83+Y*((-1)**i)*(1.42 if mode=='crackle' else 2.42),f+i*2,19,.055,5)
        if fire:
            flame(s,q-Z*.75,f+1,60,1.68,.48,X*.94)
    if mode in ('overheat','vent','bomb','holy','divine','widen','immolate'):
        impact(s,b,40,1.34,'fire' if fire else 'flash',24)
    else:
        crest(s,b,36,1.38,22,style='line',tilt=1.31)


def wave(s):
    mode = s.mode
    root = V((-3.69,0,.69))
    gather(s,root,1,17,1.42)
    s.section('02 · Travelling wave')
    n = 1 if mode in ('pulse','surge','long','fire') else 4 if mode in ('screech','tide','echo') else 2
    for j in range(n):
        f = 9+j*6
        dest = V((3.29,0,.53))
        if mode in ('cone','screech','echo'):
            dest -= X*.76
        sweep = 1.19 if mode=='pulse' else 2.01 if mode in ('cone','tide','screech','echo') else 1.63
        m = Mesh()
        rng = s.rand
        for i in range(36):
            a = rng.uniform(-.46,-.03)*sweep
            b = rng.uniform(.03,.49)*sweep
            span = 2.91+rng.uniform(-.54,.14)
            height = rng.uniform(-.28,.29)
            pts = [V((cos(a+(b-a)*t)*span-2.9,sin(a+(b-a)*t)*span,height+.18*cos(t*9+i))) for t in steps(42)]
            m.stroke(pts,s.c if i%3 else s.h,rng.uniform(.013,.123),rng.uniform(.41,2.31))
        for i in range(58):
            a = (i/57-.5)*sweep
            p = polar(a,2.97)-X*2.9
            m.shard(p-X*rng.uniform(.32,1.38),p+X*.22,.06,s.h if i%4==0 else s.c,1.53,.82)
        travel = [(f,root),(f+27,dest)]
        if mode=='return':
            travel = [(f,root),(f+18,dest),(f+37,root)]
        s.add('Wave · concave lip',m,f,f+37,travel,
              [(f,.17),(f+17,.94),(f+37,1.34)],noise=mode not in ('screech','echo','pulse'))
        for i in range(4):
            p = root.lerp(dest,(i+1)/4)
            sparks(s,p,f+5+i*6,1.22,23,10,s.c,X*.48,.6)
    if mode in ('purify','reveal','combust','fire','ripple','tide'):
        impact(s,dest,35,1.24,'fire' if mode in ('combust','fire') else 'flash',23)
        pool(s,dest-Z*.5,31,63,2.81,s.c)
        if mode=='reveal':
            crest(s,dest,42,2.73,20,s.a,'wild')
    if mode=='combust':
        for i in range(5):
            flame(s,dest+polar(2.4*i,1.33,-.41),35+i,63,1.47,.56)


def blast(s):
    mode = s.mode
    frost = s.spec['ink']=='ice'
    hot = s.spec['ink'] in ('sun','ember','blood')
    n = {'cascade':5,'chain':5,'vaal':6,'series':4,'blossom':7,'seethe':5,'cluster':3,
         'spread':5,'infection':5,'transfer':4,'hexes':3,'delayed':2,'mine':4,'triple':3,'cells':6}.get(mode,1)
    focal = {'fast':20,'delay':40,'contract':34,'forthcoming':39,'unstable':22,'fuse':33,'staged':32,'charge':33,'converge':35}.get(mode,27)
    if mode in ('cross','nuke','triangle','maze','square','corridor','cells'):
        n = {'triangle':3,'cross':4,'square':4,'nuke':8,'maze':7,'cells':6}.get(mode,6)
    s.section('01 · Tracing')
    for j in range(n):
        f = focal+(int(j*17/n) if n>1 else 0)
        r = 1.63 if n==1 else .86
        p = polar(j*2.4,sqrt(j/n)*3.) if n>1 else O
        if mode in ('chain','series','cascade','transfer','mine','corridor'):
            p = V(((j/(n-1)-.5)*6.4,(-1)**j*.57,0))
        elif mode in ('cross','nuke','square','triangle','maze','cells'):
            p = polar(j*tau/n+pi/4,2.34)
        if mode in ('infection','transfer','spread','cells') and j:
            bolt(s,last+Z*.22,p+Z*.52,f-7,13,.036,3)
        last = p
        start = 2+j*2
        spool(s,p+Z*.12,start,f+2,r*1.66,s.c,1.57,mode in ('charge','fast','staged','series'))
        if mode in ('charge','contract','fast','delay','fuse','staged','converge','vaal','unstable','forthcoming','blast','frost','crystal'):
            for k in range(3):
                crest(s,p,start+k*3,r*(1.36+.27*k),f-start-k*3,s.c if k<2 else s.a,'line',reverse=mode in ('contract','converge','fuse'))
        if mode in ('maze','triangle','cross','nuke','square','corridor','cells'):
            other = polar((j+1)*tau/n+pi/4,2.34)
            m = Mesh().stroke(line(p,other if mode not in ('cross','nuke','corridor') else -p),s.c,.079,3.4,.04)
            s.add('Warning · line of force',m,start,f+3)
        if frost or mode in ('fuse','orb','seethe','seed','unstable','forthcoming'):
            body = orb(Mesh(),r*.59,s.h,s.c,s.d,'crystal' if frost else 'plasma',71+j)
            s.add('Timed nucleus',body,start,f+4,p+Z*.82,[(start,.04),(f-6,1.),(f,.71),(f+4,.08)],[(start,0),(f,4.26)])
        if mode in ('corpse','scavenge','chain','sacrifice','bones','consume','offering','seethe','confine','devour','reliquary'):
            m = Mesh()
            for i in range(11):
                a = polar(i*2.39,.81,.06)
                m.shard(a,a*.32+Z*(.37+.22*cos(i)),.13,s.h,1.14,.8)
            s.add('Remains · bone splinters',m,start,f+3,p,[(start,.51),(f-5,1.),(f+2,.01)])
            sparks(s,p,start,1.66,39,f-start,s.a,lift=1.04,inward=True)
        if mode in ('blossom','seethe','confine','volatile'):
            q = p+polar(j+1,1.76,.71) if mode!='confine' else Z*1.63
            flight(s,lambda u:p.lerp(q,u)+UP*.72*sin(u*pi),f-15,f+1,.31,'plasma',jets=5)
            p = q
        kind = 'cold' if frost else 'fire' if hot else 'blade' if s.spec['ink'] in ('bone','steel','sand') else 'flash'
        impact(s,p+Z*.16,f,r,kind,min(64-f,28))
        pool(s,p,f-3,63,r*2.29)
        if mode in ('snap','infection','spread','ground','blight','blood','pool','acid','curse','vile','staged','stain'):
            m = Mesh().wash(O,2*r,s.c,.65,X,Y,48)
            for i in range(9):
                v = polar(i*2.4,r*1.46)
                m.wash(v,r*.82,s.d,.56,X,Y)
            s.add('Residual field',m,f,64,p,[(f,.06),(f+7,1.),(63,1.19)],noise=True)
        if mode in ('scavenge','consume','converge','devour'):
            spool(s,p,f+3,61,r*1.61,s.a,1.97)
    if mode in ('charge','contract','fast','staged','fuse','vaal','chain','mine','hex','converge','blossom','clap'):
        crest(s,O,focal+3,3.56,25,s.a,'wild',tilt=.08)


def geyser(s):
    mode = s.mode
    cold = s.spec['ink'] not in ('ember','sun','blood')
    p = O
    gather(s,Z*.26,1,16,1.72)
    impact(s,p,12,1.12,'cold' if cold else 'fire',22)
    s.section('02 · Eruption')
    n = 3 if mode in ('many','fountain','upheaval') else 1
    for j in range(n):
        p = X*(j-(n-1)/2)*2.48
        flame(s,p,12+j*3,60,3.33,.85,polar(j*2.4,.45),21)
        pool(s,p,9,62,1.96)
        for k in range(9 if n==1 else 4):
            f = 15+k*(3 if n==1 else 6)+j
            q = p+polar(k*2.4+j,1.6 if n>1 else 2.97,.21)
            flight(s,lambda t:p.lerp(q,t)+Z*(9.2+2.51*sin(k))*t*(1-t),f,f+13,.18,'crystal' if cold else 'plasma',jets=4)
            spark(s,q,f+12,.47)
            if mode in ('corpse','exhume','many','upheaval'):
                crest(s,q,f+10,.94,13,style='wild')
        if mode in ('exhume','upheaval'):
            for k in range(4):
                sparks(s,p,16+k*7,2.81,32,16,s.a,inward=True)
