# SPDX-License-Identifier: MIT
"""Original glyph vocabulary, wards, banners and sympathetic magic."""
from loom import (X, Y, Z, O, UP, EYE, Mesh, V, arc, line, polar, steps,
                  clamp, ease, orient, unit, sin, cos, pi, tau)
from elements import (crest, bolt, flame, spark, sparks, spool, pool, impact,
                      orb, gather, flight)

# Drawn with a nine-point drafting grid. Spaces lift the pen.
SIGNS = {
    'wind':'14753 2586 359','heart':'17931 7359 258','crown':'71937 75859 246',
    'lotus':'18591 75935 157','lion':'74569 7537 9519 258','leaf':'18541 1589 456',
    'eye':'48624 789 123 852','mirror':'48264 759 153 852','wings':'74519 96537 258',
    'flame':'1496321 257862','frost':'753 159 852 48624','storm':'7946531 852',
    'star':'1579351 48624 258','blade':'1851 28532 456','spire':'17891 1953 258',
    'fang':'71839 149 963 4526','tide':'471596 12589 456','thorn':'153 48264 759 852',
    'scale':'258 486 741 963 123','hour':'79317 456 258','cross':'852 456 751 953',
    'web':'789632147 159 753 258 456','gate':'1793 48562 258','chain':'14854 26956 153',
    'sun':'48624 759 153 258 456','hook':'785214 5963 456','spiral':'789632145 859',
    'mask':'71539 786 759 456','mark':'789 123 159 753 456','wing':'741589 96352 4586',
    'cage':'17931 258 456 73591','blood':'1842691 153 258','mirror2':'153 759 82468',
    'power':'74869 4136 258 759','arrow':'483 482 852 516','sand':'78317 96319 258',
    'spear':'852 486 157 359','fangs':'74185 96385 123','root':'78523 18596 456',
    'gem':'48624 456 78317','lock':'142361 47896 852','moon':'781239 486 159',
    'fork':'735 915 258 456','orb':'789632147 48624','spark':'794529 153 456',
}


def glyph(m, key, o, r, c, h, ax=X, ay=UP, thickness=.044):
    def at(d):
        i = int(d)-1
        return o+r*((i%3-1)*ax+(i//3-1)*ay)
    for path in SIGNS[key].split():
        for a,b in zip(path,path[1:]):
            m.stroke(line(at(a),at(b),5),c,r*thickness*2.41,1.9,.31)
            m.stroke(line(at(a),at(b),5),h,r*thickness*.53,4.6,.14)
        m.shard(at(path[0])-ay*r*.11,at(path[0])+ay*r*.11,.052*r,h,3.47,.5)
    return m


def seal(s,p,f,end,r,sign,n=6,tilt=0.,reverse=False,detail=True):
    ay = Y*cos(tilt)+Z*sin(tilt)
    normal = X.cross(ay)
    for layer in range(2):
        m = Mesh()
        for j in range(n):
            a = tau*j/n
            radial = X*cos(a)+ay*sin(a)
            side = -X*sin(a)+ay*cos(a)
            if layer==0:
                m.stroke(arc(O,1.,a+.03,tau/n-.06,X,ay,32),s.c,.012,3.73,.19)
                m.stroke(arc(O,.937,a+.11,tau/n-.17,X,ay,26),s.h,.0045,3.25,.18)
                m.shard(radial*.9,radial*1.14,.029,s.a,2.11,.74)
                for k in range(1,9):
                    v = radial*cos(tau*k/(9*n))+side*sin(tau*k/(9*n))
                    m.stroke(line(v*.98,v*(1.06 if k%3==0 else 1.023),3),s.h,.006,2.34,.15)
            else:
                if detail:
                    glyph(m,sign,radial*.694,.143,s.c,s.h,side,radial,.032)
                m.stroke([radial*.84,side*.16+radial*.41,radial*.22,-side*.16+radial*.41,radial*.84],s.c,.011,1.9,.22)
                m.stroke(arc(O,.47,a,.74*tau/n,X,ay,19),s.a,.008,2.43,.42)
        if layer==1:
            m.wash(O,.87,s.d,.54,X,ay,44)
        direction = (-1 if layer else 1)*(-1 if reverse else 1)
        tm = end-f
        spin = [(f,(tilt,0,0)),(end,(tilt,0,.12*direction))] if tilt else [(f,0),(end,(1.33+layer*.78)*direction)]
        sizes = [(f,.03*r),(f+tm*.27,1.03*r),(f+tm*.42,r),(end-5,r*.99),(end,r*(.28 if reverse else 1.14))]
        s.add('Astrolabe · '+('inlay' if layer else 'rule'),m,f,end,p+normal*.018*layer,sizes,spin)


def emblem(s,p,f,end,sign,r=.74,spin=.09):
    m = glyph(Mesh(),sign,O,r,s.c,s.h)
    m.wash(O,r*2.04,s.d,.61)
    for j in range(4):
        m.stroke(arc(O,r*1.59,j*pi/2+.16,1.24,X,UP,23),s.a,.014,3.)
        v = (X,UP,-X,-UP)[j]
        m.shard(v*1.56*r,v*1.96*r,.078*r,s.h,2.3)
    pos = p if isinstance(p,list) else [(f,p-Z*.89),(f+8,p+Z*.23),(f+17,p),(end-5,p+Z*.26),(end,p+Z*.77)]
    return s.add('Emblem · '+sign,m,f,end,pos,[(f,.01),(f+8,1.09),(f+15,1.),(end-5,.94),(end,.04)],
                 [(f,(0,-spin,0)),(end,(0,spin,0))])


def corona(s,p,f,end,r,sign,n,kind):
    """The sign and the orbit have separate movement vocabularies."""
    m = Mesh()
    for i in range(n):
        a = i*tau/n
        radial,side = polar(a),polar(a+pi/2)
        def path(t):
            if kind=='bloom':
                return radial*r*(.14+sin(t*pi)*.81)+side*r*sin(t*tau)*.127+Z*(.12+1.91*t*t)
            if kind=='flying':
                return polar(a+t*2.24,r*(.42+.58*t),.16+1.89*t*t)
            if kind=='falling':
                return polar(a+.19*sin(t*5),r*(.62+.31*t),2.69*(1-t)**2)
            if kind=='wing':
                return radial*r*(.13+.81*t)+side*r*(.46*t*t)+Z*(.16+2.14*sin(t*1.65)**3)
            if kind=='edge':
                return polar(a+sin(t*pi)*.27,r*(.83+.09*cos(t*tau)),.06+sin(t*pi)*1.33)
            if kind=='climb':
                return polar(a+t*2.92,r*(.93-.54*t),.16+2.28*t)
            return radial*r*(.55+.43*t)+Z*(.21+.51*sin(t*pi))
        m.stroke([path(t) for t in steps(43)],s.h if i%3==0 else s.c,.073,2.31)
        m.stroke([path(t)+side*.067 for t in steps(43)],s.a,.014,2.16)
        q = path(.74)
        m.shard(q-Z*.11,q+Z*.33,.062,s.h,2.6)
        if kind in ('edge','spire','falling'):
            glyph(m,sign,radial*(r*.91)+Z*.56,.19,s.c,s.h,side,Z)
    s.add('Orbit · '+kind,m,f,end,p,[(f,(.56,.56,.01)),(f+10,1.),(end-9,(1.,1.,.89)),(end,(.64,.64,.02))],
          [(f,0),(end,3.26 if kind in ('flying','climb') else 1.27)])


def aura(s):
    parts = s.mode.split('-')
    sign,kind,n = parts[:3]
    variant = parts[3] if len(parts)>3 else ''
    n = int(n)
    vaal = variant=='vaal'
    gather(s,Z*.32,1,13,1.21)
    seal(s,O,4,63,2.78,sign,n,reverse=kind in ('falling','edge'))
    pool(s,O,4,64,3.63)
    s.section('02 · Mantle')
    corona(s,O,10,61,2.56,sign,n,kind)
    if variant in ('fire','rf','arcane','decay','circle'):
        for j in range(n):
            flame(s,polar(j*tau/n,1.97),10+j,60,1.35+.52*sin(j),.66,polar(j*tau/n+.71,.77),9)
        if variant=='arcane':
            for i in range(4):
                bolt(s,polar(i*pi/2,2.11),Z*2.68,18+6*i,15,.049,3,s.a)
    elif variant in ('herald','trigger','shock','vaal','echo'):
        emblem(s,Z*1.34,10,48,sign,.62)
        if variant=='herald':
            flight(s,lambda t:Z*1.49+X*3.29*t+UP*sin(t*pi),23,37,.26,'crystal',jets=6)
            impact(s,X*3.29+Z*.71,36,.92,'cold' if s.spec['ink']=='ice' else 'flash',22)
        if variant in ('shock','trigger','echo'):
            for i in range(4):
                p = polar(i*2.4,2.29,.41)
                bolt(s,Z*1.6,p,18+i*7,13,.051,4)
                spark(s,p,20+i*7,.55)
    elif variant=='stance':
        emblem(s,Z*1.58,9,37,sign,.68)
        emblem(s,Z*1.58,30,62,'sand' if sign!='sand' else 'blade',.72)
        crest(s,O,28,3.51,25,s.a,'wave')
    else:
        emblem(s,Z*1.42,11,61,sign,.67)
    if vaal:
        impact(s,Z*.34,24,1.72,'flash',26)
        corona(s,Z*.14,23,63,3.46,sign,n+2,'climb')
    for j in range(2):
        sparks(s,Z*.64,11+j*21,2.71,78,31,s.a,lift=1.28,fall=.23,inward=kind=='falling')


def guard(s):
    sign,kind,n = s.mode.split('-')
    n = int(n)
    gather(s,Z*.67,1,16,1.81)
    crest(s,O,9,2.91,24,style='line')
    pool(s,O,7,63,3.31)
    s.section('02 · Interlocking plates')
    if kind in ('dome','shell','ice','stone','bones','explode','vaal','flare','ward'):
        for j in range(2):
            m = Mesh()
            for i in range(n):
                a = (i+j*.5)*tau/n
                path = [polar(a+t*.54,2.39*cos(t*pi/2),2.91*sin(t*pi/2)) for t in steps(37)]
                m.stroke(path,s.h if j else s.c,.032 if j else .137,2.1 if j else .96,.28)
                path2 = [polar(a+(t-.5)*tau/n,2.32,.48+sin(pi*t)*.61) for t in steps(19)]
                m.stroke(path2,s.a,.027,1.87)
                if not j:
                    p = polar(a,2.31,.15)
                    q = polar(a+.22,1.76,1.96)
                    m.shard(p,q,.42 if kind in ('stone','ice','bones') else .21,s.c,1.22,.53,6)
            s.add('Dome · articulated ribs',m,8+j*3,60,O,[(8,.04),(21,1.),(32,.92),(37,1.06),(53,1.),(60,.14)],
                  [(8,0),(60,1.41*(-1 if j else 1))])
    else:
        seal(s,Z*1.52,6,57,1.91,sign,n,tilt=1.13)
        corona(s,O,9,61,2.36,sign,n,'wing' if kind=='cloak' else 'edge')
    emblem(s,Z*1.21,9,56,sign,.58)
    s.section('03 · Interception')
    aim = X*1.86+Z*1.25
    flight(s,lambda t:V((4.9,-.35,2.21)).lerp(aim,t),19,32,.23,'needle',s.a,jets=5)
    spark(s,aim,30,1.15,s.a)
    sparks(s,aim,31,1.85,81,23,s.c,X*.66,lift=1.19)
    if kind in ('explode','vaal','flare','ward'):
        impact(s,Z*.41,36,1.75,'fire' if kind in ('explode','vaal') else 'blade',25)
        if kind=='vaal':
            crest(s,Z,22,3.49,22,s.a,'wild')
    if kind in ('reflect','shock','mirror'):
        bolt(s,aim,V((4.39,.4,2.38)),32,14,.091)
    if kind=='ice':
        crest(s,O,31,3.6,25,s.h,'wild')


def curse(s):
    sign,kind,n = s.mode.split('-')
    n = int(n)
    marked = kind in ('aim','hunt','blood','alchemy','target')
    r = 1.69 if marked else 2.79
    spool(s,Z*.04,1,21,r*1.12,turns=.62)
    seal(s,O,3,59,r,sign,n,reverse=True,detail=not marked)
    s.section('02 · Mark and boundary')
    emblem(s,Z*1.86,9,61,sign,.91 if marked else .82,.24 if kind=='time' else .072)
    for i in range(n):
        ang = i*tau/n
        p = polar(ang,r)
        m = Mesh()
        if kind in ('time','bind','weak','drain','rot'):
            for j in range(8):
                q = Z*j*.256+polar(ang+pi,.082*j)
                m.stroke(arc(q,.17,ax=Z,ay=polar(ang+pi/2+j*pi/2,.64),n=17),s.c,.023,2.,0)
        elif kind in ('fire','venom','death','frost','storm'):
            if kind=='fire':
                flame(s,p,9+i*2,55,1.41,.38,-p*.14,7)
            elif kind=='storm':
                bolt(s,p,p*.51+Z*2.34,14+3*i,16,.038,4)
            for j in range(4):
                m.shard(polar(ang+1.5,j*.097),Z*(.62+.77*sin(j))-.26*p,.13,s.c,1.38)
        elif marked:
            m.shard(Z*.26,p*-.54+Z*.26,.13,s.h,2.73,.22)
        else:
            path = [polar(ang+pi+u*.78,r*u*.58,1.71*sin(u*pi*.76)) for u in steps(26)]
            m.stroke(path,s.c,.071,2.29)
        s.add('Binding · '+kind,m,8+i,57,p,[(8+i,.05),(21+i,1.),(48,1.),(57,.03)])
    if marked:
        for j in range(3):
            p = polar(j*2.41,3.48,1.)
            flight(s,lambda u:p.lerp(Z*.65,u),17+6*j,31+6*j,.165,'needle',s.a,jets=3)
            spark(s,Z*.69,30+j*6,.74)
        if kind=='alchemy':
            pool(s,O,25,63,3.66,s.a)
            flame(s,O,31,61,1.86,.8,count=15)
    sparks(s,Z*.86,22,2.81,108,36,s.c,inward=True)
    if kind in ('doom','rot','drain','weak'):
        crest(s,O,32,3.41,26,s.a,'wild',reverse=True)


def bond(s):
    sign,kind,n = s.mode.split('-')
    n = int(n)
    a,b = V((-3.11,-.53,1.21)),V((3.11,.53,1.21))
    for i,p in enumerate((a,b)):
        seal(s,p-Z*1.21,1+5*i,60,1.43,sign,n,reverse=bool(i),detail=False)
        emblem(s,p,2+i*10,60,sign if not i else 'gem',.52)
    s.section('02 · Conduction')
    def threads(t):
        m = Mesh()
        for i in range(n):
            def point(u):
                angle = i*tau/n+u*pi*(2.+n*.34)-t*.35
                h = sin(pi*u)*(.52 if kind!='veil' else 1.)
                return a.lerp(b,u)+h*(Y*cos(angle)+Z*sin(angle))
            m.stroke([point(t) for t in steps(51)],s.h if i==0 else s.c,.067 if i%2 else .03,2.88)
        return m
    s.morph('Link · braided light',threads,10,58,3)
    for j in range(3):
        start,end = (b,a) if kind in ('siphon','return') or (j%2==1 and kind=='share') else (a,b)
        f = 13+j*11
        flight(s,lambda t:start.lerp(end,t)+UP*.34*sin(t*tau),f,f+16,.18,'plasma',s.a,jets=5)
        spark(s,end,f+14,.64)
        if kind in ('spark','strike','storm'):
            bolt(s,end,end+polar(j*2.4,1.61,-.93),f+15,10,.039,3)
    if kind in ('fire','burn'):
        for i in range(5):
            flame(s,a.lerp(b,(i+1)/6)-Z*.91,16+i*2,55,1.12,.29,count=6)
    if kind in ('ward','veil'):
        corona(s,b-Z*1.2,16,62,1.51,sign,6,'climb')
    sparks(s,a.lerp(b,.5),38,2.14,87,25,s.a,lift=.73)
