# SPDX-License-Identifier: MIT
"""Travel, offerings, standards, blades and inscribed ground."""
from loom import (X,Y,Z,O,V,UP,EYE,Mesh,arc,line,polar,steps,unit,clamp,
                  ease,orient,pi,tau,cos,sin)
from elements import (orb,crest,bolt,flight,impact,pool,flame,sparks,spark,spool,gather)
from sigils import seal,emblem,glyph,corona
from conjure import effigy


def portal(s):
    mode = s.mode
    ground = mode in ('breach','rift','lens','abyss')
    o = O if ground else Z*1.97
    ay = Y if ground else UP
    r = 2.81 if ground else 1.69
    gather(s,o,1,17,r*.72)
    s.section('02 · Aperture')
    for j in range(3):
        m = Mesh()
        for i in range(18):
            a = i*2.4
            k = (1.+.043*sin(i)) if j==0 else .35+.033*i
            pts = [(X*cos(a+t*3.74)+ay*sin(a+t*3.74))*r*(k+.051*sin(13*t+i)) for t in steps(59)]
            m.stroke(pts,s.h if i%4==0 else s.c,.048 if not j else .017,2.4 if not j else .88)
        if j==0:
            m.wash(O,r*1.45,s.c,.64,X,ay,48,.47)
            m.wash(O,r*.91,s.d,.49,X,ay,48)
            for i in range(33):
                v = X*cos(i*2.4)+ay*sin(i*2.4)
                m.shard(v*r,v*r*(1.19+.13*sin(i*4)),.041,s.h,1.72)
        axis = Z if ground else EYE
        # Rotate in the portal's own plane by axis/angle.
        ob = s.add('Passage · event horizon',m,6+2*j,63,o,
                   [(6,.03),(21,.93),(42,1.),(52,.94),(63,.02)],noise=bool(j))
        ob.rotation_mode = 'AXIS_ANGLE'
        for f,a in [(6,0.),(63,(j+1)*(-1 if j%2 else 1)*2.41)]:
            ob.rotation_axis_angle = (a,*axis)
            ob.keyframe_insert(data_path='rotation_axis_angle',frame=f)
    pool(s,O,9,61,r*1.58)
    for j in range(3):
        sparks(s,o,5+12*j,r*1.52,93,29,s.a,inward=True)
    if ground:
        for i in range(6):
            p = polar(i*tau/6,r)
            bolt(s,p,p+Z*2.13,19+i*4,13,.041,4)
    elif mode in ('projectile','gate','mirror'):
        for j in range(3):
            flight(s,lambda u:o+X*3.35*u+UP*(j-1)*u,21+j*6,39+j*6,.21,'crystal',jets=5)


def travel(s):
    mode = s.mode
    a,b = V((-3.12,-.68,.14)),V((3.12,.68,.14))
    flamepath = mode in ('flame','return','incinerate','burn','ashes')
    frost = mode in ('frost','winter','chill')
    reverse = mode in ('return','rewind','recall','swap','loop')
    gather(s,a+Z*.77,1,17,1.22)
    s.section('02 · Departure')
    for j,p in enumerate((a,b)):
        f = 10+j*14
        crest(s,p,f,1.82 if frost else 1.56,23,style='wave',reverse=j==0)
        sparks(s,p,f,1.91,73,22,s.c,lift=1.22,inward=j==0)
        pool(s,p,6+j*9,54,1.98)
        if mode in ('warp','storm','light','marker','vaal','blink'):
            bolt(s,p+Z*3.87,p,f+4,17,.073,6)
        if mode in ('swap','sacrifice','explode','ambush') or frost:
            impact(s,p,f+5,1.04 if mode!='winter' else 1.43,'cold' if frost else 'fire',20)
    if mode=='wand':
        flight(s,lambda u:a-X*2.6*u+Z,8,22,.28,'plasma',jets=5)
    if mode in ('vaal','pack','mirror','party'):
        for j in range(4):
            q = b+polar(j*pi/2,1.89,.51)
            bolt(s,a+Z,q,15+j*3,15,.034,3)
            crest(s,q,22+j*3,1.12,18)
    if mode in ('veil','wither','phase','smoke'):
        for j in range(4):
            p = a.lerp(b,(j+1)/5)
            s.add('Afterimage',effigy(s,'ghost',5),13+j*3,39+j*4,p+Z,[(13+j*3,.73),(39+j*4,.08)],fade=[(20+j*3,.64)])
            if mode=='wither':
                crest(s,p,14+j*4,1.68,22,s.a,'wild')
    for i in range(2 if reverse else 1):
        p,q = (b,a) if i else (a,b)
        f = 14+20*i
        life = 9 if mode in ('dash','ambush','flame','frost','blink') else 14
        def curve(t):
            return p.lerp(q,ease(t))+Z*(.68+sin(t*pi)*(.28 if i==0 else 1.08))
        flight(s,curve,f,f+life,.35,'crystal' if frost else 'plasma',s.a if i else s.c,tail=10,jets=14)
        spark(s,q+Z*.68,f+life-2,.95)
        if flamepath:
            for k in range(8):
                flame(s,p.lerp(q,k/7),f+k,min(63,47+i*14+k),1.41 if mode!='incinerate' else 2.13,.53,X*(-.43 if not i else .43),8)
        if mode in ('quick','leap','skip','rewind'):
            for k in range(4):
                spark(s,curve(.25*k),f+3*k,.67,s.a)
    s.section('03 · Arrival')
    arrival = a if reverse else b
    if mode in ('sacrifice','ambush','burn'):
        impact(s,arrival,37,1.27,'blade' if mode=='ambush' else 'fire',24)
    crest(s,arrival,39,1.81,24,s.a,'line')
    sparks(s,arrival,36,1.64,52,27,s.h,lift=1.24,fall=.21)


def blade(s):
    mode = s.mode
    scythe = mode in ('reap','blood','butcher','arc','harvest','scythe','gash')
    forge = mode in ('infuse','staff','energy','transform','axe','lance')
    count = 1 if forge else 3 if scythe else 5 if mode in ('saw','blast','daggers') else 9
    o = Z*.91
    gather(s,o,1,18,1.69)
    pool(s,O,8,61,3.71)
    s.section('02 · Sweep')
    if forge:
        m = effigy(s,'staff' if mode=='staff' else 'sword',5)
        for j in range(8):
            m.stroke([polar(j*.78+t*4,.24*sin(t*pi),t*2.4-1.08) for t in steps(25)],s.h if j%3==0 else s.c,.046,2.13)
        s.add('Consecration · weapon',m,7,62,Z*1.31,[(7,.02),(21,1.52),(55,1.41),(62,.01)],
              [(7,(0,-1.34,0)),(27,(0,.52,.21)),(49,(0,.52,3.36)),(62,(0,1.84,4.13))])
        for j in range(4):
            bolt(s,polar(j*2.4,2.76,.83),Z*2.67,13+j*8,13,.037,4)
        spark(s,Z*2.57,29,1.14)
        return
    if mode in ('blast','unload','daggers','blood','vaal'):
        impact(s,o,28,1.42,'blade',26)
    for j in range(count):
        angle = j*tau/count
        f = 7+j*(6 if scythe else 1)
        r = 2.28+.39*sin(j)
        m = Mesh()
        if scythe:
            for k in range(12):
                m.stroke(arc(O,r+.061*k,k*.024,3.75 if mode=='butcher' else 2.34,X,Y+.22*Z),s.h if k%6==0 else s.c,.089,1.96)
            m.shard(X*r,-X*r*.48,.091,s.h,2.4,.74)
        else:
            m.shard(X*r-Y*.68,X*r+Y*.89,.17,s.h,2.74,.69,4)
            m.shard(X*(r-.38)-Y*.34,X*(r+.38)-Y*.34,.074,s.a,1.92,.5)
            for k in range(4):
                m.stroke(arc(O,r+.073*k,-1.73,.991+.57*k/4,n=38),s.c,.052 if k==0 else .022,2.21)
        path = o
        if mode in ('vaal','saw','chase','arc'):
            path = [(f,o-X*1.83),(49,o+X*2.03)]
        end = 61-j%4
        spin = 3.8 if scythe else 12.06 if mode=='fast' else 8.46
        scale = [(f,.02),(f+11,1.),(end-7,.86),(end,.02)]
        if mode in ('blast','unload','daggers'):
            scale = [(f,.02),(f+7,.73),(27,.26),(33,1.31),(end,.04)]
        s.add('Hook · '+mode,m,f,end,path,scale,[(f,(.24,0,angle-spin*.34)),(end,(-.28,.14,angle+spin))])
        p = polar(angle,2.43,.52)
        sparks(s,p,23+j*2,1.29,26,18,s.c,polar(angle+pi/2,.52))
        if mode in ('unload','blast','blood','daggers'):
            spark(s,p,26+j*2,.72)
    if mode in ('blood','gash','harvest'):
        crest(s,O,26,3.17,31,s.d,'wave')


def tendril(s):
    mode = s.mode
    a = V((-3.51,0,.83))
    gather(s,a,1,17,1.32)
    n = 4 if mode in ('chain','leech','grip') else 9
    s.section('02 · Branching')
    for j in range(n):
        start = a
        end = V((2.39+sin(j*2.4),5.1*(j/(n-1)-.5),.88+.61*cos(j*1.3)))
        if mode=='chain':
            start = a if not j else last
            end = V((-1.42+j*1.64,1.66*(-1)**j,.77))
        last = end
        f = 9+j*(6 if mode=='chain' else 2)
        def thread(t):
            m = Mesh()
            for i in range(5):
                def at(u):
                    v = u*ease((t-f)/10)
                    a = v*9.1+j*2.3+i*.29-.31*t
                    return start.lerp(end,v)+(Z*cos(a)+Y*sin(a))*(.19+.081*i)*sin(pi*v)
                m.stroke([at(k) for k in steps(51)],s.h if i==0 else s.c,.042 if i else .089,2.16)
            return m
        s.morph('Filament · grasp',thread,f,min(62,f+29),3,noise=mode in ('blight','rot','drain'))
        spark(s,end,f+9,.56,s.c)
        if mode in ('rot','spread','blight','grip'):
            pool(s,end-Z*.71,f+9,60,1.62)
            if j%2==0:
                crest(s,end-Z*.66,f+12,1.21,21,s.a,'wild',reverse=mode=='rot')
        if mode in ('leech','drain','tether'):
            flight(s,lambda u:end.lerp(start,u),f+13,f+27,.151,'dark',s.a,jets=3)
    sparks(s,a if mode=='drain' else last,32,1.78,91,31,s.a,lift=.61)


def offering(s):
    sign,mode = s.mode.split('-')
    n = 8 if mode in ('army','vaal','mass') else 5
    p = Z*1.89
    seal(s,O,1,62,2.76,sign,n,reverse=True)
    if mode not in ('raise','desecrate','scatter','spawn'):
        emblem(s,p,17,62,sign,.76)
    for i in range(n):
        a = polar(i*tau/n,2.31,.11)
        m = Mesh()
        for j in range(8):
            v = polar(j*2.4,.41,.097)
            m.shard(v,-v*.53+Z*(.41+.32*sin(j)),.102,s.h,1.72,.62)
        f = 3+i*2
        end = 50+i if mode in ('desecrate','raise','scatter','spawn') else 22+i*2
        s.add('Offering · fragments',m,f,end,a,[(f,.03),(f+7,1.),(end-6,.94),(end,.01)])
        to = p if mode!='recall' else Z*.42
        origin,dest = (to,a) if mode in ('desecrate','raise','scatter','spawn') else (a,to)
        flight(s,lambda t:origin.lerp(dest,t)+Z*.73*sin(pi*t),f+6,f+23,.16,'dark',s.c,jets=4)
        spark(s,dest,f+21,.51)
        if mode in ('bone','army','raise','recall','spirit'):
            m = effigy(s,'ghost' if mode!='bone' else 'soldier',4)
            s.add('Invocation · seal',m,f+17,61,[(f+17,a),(f+31,a+Z),(60,dest+Z*.6)],.53)
    s.section('02 · Blessing')
    if mode in ('blood','flesh','vaal','consume','devour'):
        impact(s,Z*.53,34,1.32,'fire',24)
    else:
        corona(s,O,26,62,2.81,sign,n,'climb' if mode!='recall' else 'falling')
    sparks(s,p,30,2.63,89,31,s.h,lift=.68,inward=mode=='consume')


def banner(s):
    sign = s.mode
    pole = Mesh().shard(O,Z*4.29,.099,s.h,3.18,.82,6)
    pole.shard(X*.21+Z*3.65,-X*.21+Z*3.65,.164,s.a,3.,.5)
    pole.shard(Z*3.51,Z*4.58,.23,s.c,2.78,.47)
    s.add('Standard · spear',pole,1,63,[(1,Z*2.9),(10,Z*.12),(15,O),(61,O)],1.)
    seal(s,O,9,62,2.46,sign,7)
    impact(s,O,9,.88,'blade',17)
    def cloth(f):
        m = Mesh()
        def point(u,v):
            return V((u*3.22,.51*u*sin(8*u-.27*f+v),3.87-1.72*v+.24*u*cos(u*7-f*.28)-.32*u*u+.34*u**5*sin(v*pi)))
        for j in range(16):
            for k in range(33):
                u,v = k/32,j/15
                m.point(point(u,v),s.c*(.13+.64*(.5+.5*cos(11*u-v))),.52)
        m.grid(0,16,33)
        for v in (0,.12,.91,1.):
            m.stroke([point(u,v) for u in steps(50)],s.h,.024,2.21,.1)
        for path in __import__('sigils').SIGNS[sign].split():
            coords = [((int(i)-1)%3*.18+.25,.82-(int(i)-1)//3*.31) for i in path]
            for (u,v),(a,b) in zip(coords,coords[1:]):
                m.stroke([point(u+(a-u)*t,v+(b-v)*t)-Y*.024 for t in steps(12)],s.h,.042,3.22,.18)
        return m
    s.morph('Fabric · waves',cloth,6,62,3,scale=[(6,(.04,1,1)),(19,1.),(54,1.),(62,(.01,1,1))])
    for j in range(3):
        crest(s,O,10+j*13,3.16,24,s.c,'line')
        sparks(s,O,10+j*13,2.94,66,26,s.h,lift=1.31,fall=.13)


def runes(s):
    mode = s.mode
    if mode in ('sigil','shrine','recall','stop'):
        seal(s,O,1,63,3.18,'hour' if mode=='stop' else 'power',10)
        for j in range(4):
            p = polar(j*pi/2,2.16,1.18)
            emblem(s,p,6+j*7,59,'gem' if mode=='recall' else 'spire',.41)
            flight(s,lambda t:p.lerp(Z,t),18+j*6,37+j*6,.18,'crystal',jets=4)
        impact(s,O,37,1.61,'flash',26)
        return
    cells = [(i,j) for i in range(-2,3) for j in range(-1,2)]
    cells.sort(key=lambda p:p[0]**2+p[1]**2)
    for k,(x,y) in enumerate(cells):
        p = V((x*1.36,y*1.36,.04))
        m = Mesh().wash(O,.78,s.d,.56,X,Y)
        m.stroke(arc(O,.91,pi/4,tau,n=4),s.c,.035,3.,0)
        glyph(m,('gem','hour','fork','gate')[k%4],O,.29,s.h,s.a,X,Y)
        f = 2+k*2
        s.add('Rune · relay '+str(k),m,f,41+k,p,[(f,.01),(f+6,1.),(37+k,1.),(41+k,.06)])
        spark(s,p,34+k,.61,s.c)
        sparks(s,p,34+k,.84,23,14,s.c,lift=1.21)
    if mode in ('warp','step'):
        bolt(s,X*-3,X*3+Z*.43,32,17,.096,9)
        flight(s,lambda u:X*(6*u-3)+Z*.87,31,48,.34,'crystal')
    if mode in ('detonate','step','maze'):
        crest(s,O,33,3.64,27,s.a,'wild')
