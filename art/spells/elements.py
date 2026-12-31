# SPDX-License-Identifier: MIT
"""Reusable particle systems and optical motifs. Coordinates are world units."""
from loom import (O, X, Y, Z, EYE, UP, WHITE, Mesh, V, arc, line, polar, orient,
                  steps, unit, ease, clamp, pi, tau, sin, cos, Random)


def spark(s,p,f,r=1.,color=None,life=10):
    c = color if color is not None else s.h
    m = Mesh().star(O,.85,WHITE,7,6,.2)
    m.wash(O,1.45,c,1.24).wash(O,2.22,c,.37,X,Y)
    m.stroke(line(-X*2,X*2),c,.028,3)
    return s.add('Lens · ignition',m,f,f+life,p,[(f,r*.08),(f+2,r),(f+life,r*1.32)],
                 fade=[(f+2,1),(f+4,.32)])


def pool(s,p,f,end,r=2.,c=None):
    c = s.d if c is None else c
    m = Mesh().wash(O,r,c,.28,X,Y,n=42).wash(O,r*.53,s.c,.19,X,Y)
    return s.add('Ground · bounce',m,f,end,V(p)+Z*.01,[(f,.38),(f+6,1.),(end,1.22)],noise=True)


def sparks(s,p,f,r=2.,n=80,life=20,c=None,force=O,lift=1.,fall=1.,inward=False):
    """Ballistic streamers. Sample each trail head and tail on the same parabola."""
    c = s.c if c is None else c
    rng = s.rand
    paths = []
    for i in range(n):
        v = polar(rng.random()*tau,rng.uniform(.13,1.),rng.uniform(.04,.92)*lift)+V(force)
        pigment = rng.choice((s.h,c,c,c,s.a if i%7==0 else c))
        paths.append((v*r, rng.uniform(.03,.4),rng.uniform(.47,1.03),rng.uniform(.008,.027),
                      pigment*rng.uniform(1.5,6.),rng.uniform(.02,.136)))
    def particles(t):
        m = Mesh()
        for v,lag,duration,w,tint,dt in paths:
            u = clamp(((t-f)/life-lag*.48)/duration)
            if inward:
                u = 1-u
            def place(k):
                return v*(1.75*k-.75*k*k)-Z*(r*.58*fall*k*k)
            d = (place(u)-place(u-dt))*.65
            tail = clamp((1-u)*4)*clamp(u*18)
            m.dust(place(u),d*tail,w*tail,tint)
        return m
    return s.morph('Cinders · ballistic flight' if not inward else 'Spindrift · attraction',
                   particles,f,f+life,2,p=p,fade=[(f+2,1),(f+life*.61,.93)])


def crest(s,p,f,r,life=17,c=None,style='wave',tilt=0.,reverse=False,wide=.12):
    """Interrupted outer lip, striated veil and hairlines on a sloped wavefront."""
    c = s.c if c is None else c
    m = Mesh()
    rng = s.rand
    ay = Y*cos(tilt)+Z*sin(tilt)
    if style=='wave':
        m.wash(O,1,c,.47,X,ay,68,.64)
    for i in range(20):
        a = rng.uniform(0,tau)
        ang = rng.uniform(.28,1.83) if i>2 else 2.52
        rad = rng.uniform(.79,1.1)
        def path():
            for t in steps(30):
                k = a+t*ang
                off = sin(k*9+i)*(.008 if style!='wild' else .035)
                yield (X*cos(k)+ay*sin(k))*(rad+off+(.07*t if style=='wild' else 0))+Z*(.016*i/3)
        m.stroke(path(), s.h if i<4 else c, wide*(.065 if i>3 else .155),rng.uniform(1.1,3.7))
    if style=='wild':
        for j in range(59):
            a = rng.random()*tau
            m.dust(polar(a,rng.uniform(.75,1.)),polar(a,rng.uniform(.01,.11)),.005,s.h*2.8)
    sizes = [(f,.12*r),(f+life*.35,.72*r),(f+life*.65,.94*r),(f+life,r*1.04)]
    if reverse:
        sizes = [(f+f+life-t,a) for t,a in reversed(sizes)]
    return s.add('Pressure front · '+style,m,f,f+life,p,sizes,
                 [(f,-.24),(f+life,.36)],fade=[(f+2,1.),(f+life*.45,.78)])


def orb(m,r,h,c,d,kind='plasma',seed=9):
    rng = Random(seed)
    m.wash(O,2.55*r,c,.63).wash(O,r*.95,h,1.85)
    if kind=='dark':
        m.shard(-UP*r,UP*r,r*.77,d,.28,.5,12,absorb=1)
    elif kind=='crystal':
        for j in range(14):
            v = polar(rng.random()*tau,r,r*rng.uniform(-1.,1.))
            m.shard(-v*.4,v,.23*r,h if j%4==1 else c,1.38)
    else:
        m.star(O,1.24*r,h,4.6,6,.28)
    for j in range(14):
        angle = rng.random()*pi
        ax = unit(polar(angle,1,rng.uniform(-1,1)))
        ay = unit(ax.cross(polar(angle+1,1,rng.uniform(-2,2))))
        sweep = rng.uniform(1.6,5.95)
        path = arc(O,r*rng.uniform(.6,1.18),rng.random()*tau,sweep,ax,ay,42)
        m.stroke(path,c if j%4 else h,r*(.035 if j%3 else .11),rng.uniform(1.2,4.))
    return m


def spool(s,p,f,end,r=1.,c=None,turns=1.,reverse=False):
    c = s.c if c is None else c
    m = Mesh()
    for j in range(8):
        a = j*tau/8
        path = [polar(a+t*turns*3.48,.09+.92*t,(1-t)*(.38 if j%2 else -.28)) for t in steps(50)]
        m.stroke(path,s.h if j%3==0 else c,.03 if j%2 else .014,2.14)
    m.wash(O,1.22,c,.41)
    scale = (.23,r) if reverse else (r,.18)
    return s.add('Filaments · spiral',m,f,end,p,[(f,scale[0]),(end,scale[1])],
                 [(f,-.86),(end,2.1)],[(f+3,.97),(end-3,.88)])


def gather(s,p,f=1,end=18,r=1.25):
    spool(s,p,f,end,r)
    sparks(s,p,f,r*1.3,47,end-f,s.c,lift=.83,fall=.19,inward=True)
    m = Mesh().wash(O,1.35,s.c,.41).star(O,.79,s.h,6,6,-.28)
    s.add('Ignition · heart',m,f,end+3,p,[(f,.011),(end-3,r),(end+3,r*.28)])


def flame(s,base,f,end,height=.98,width=.36,lean=O,count=12):
    """Coherent motion along cubic flame spines with turbulent shading."""
    seed = s.rand.randrange(1<<24)
    def build(k):
        rng = Random(seed)
        m = Mesh()
        for j in range(count):
            a,rad = rng.uniform(0,tau),rng.uniform(.02,.88)
            o = polar(a,width*rad)
            phase = a-k*.32
            h = height*(1.02-.56*rad)*(.96+.24*cos(phase))
            path = [o*(1-u*.65)+V(lean)*u*u+Z*h*u+
                    polar(phase+u*6,width*(.42*u+.08)) for u in steps(14)]
            m.stroke(path,lambda u:s.h.lerp(s.c,clamp(u*2)).lerp(s.d,u**2),
                     lambda u:width*(.51 if j%3 else .19)*(1-u)**.78,lambda u:1.77*(1-u)**.77,.36)
        return m
    return s.morph('Plasma · convection',build,f,end,4,p=base,noise=True,
                   scale=[(f,(.46,.46,.02)),(f+4,1.),(end-5,1.),(end,(.75,.75,.03))])


def bolt_mesh(a,b,c,h,rng,width=.052,noise=.15,forks=5):
    a,b = V(a),V(b)
    v = b-a
    m = Mesh()
    def jagged(p,q,depth,amp):
        if not depth:
            return [p,q]
        mid = p.lerp(q,rng.uniform(.37,.63))+V([rng.uniform(-amp,amp) for _ in range(3)])
        return jagged(p,mid,depth-1,amp*.57)[:-1]+jagged(mid,q,depth-1,amp*.57)
    path = jagged(a,b,5,noise*v.length)
    m.stroke(path,c,width*3.7,2.18,.32).stroke(path,h,width,14.,.26)
    for j in range(forks):
        i = rng.randint(3,26)
        q = path[i]+v*rng.uniform(-.13,.32)+polar(rng.random()*tau,rng.uniform(.08,.46),rng.uniform(-.35,.32))*v.length*.55
        branch = jagged(path[i],q,3,.16*(q-path[i]).length)
        m.stroke(branch,c,width*.59,4.84,.7)
    return m


def bolt(s,a,b,f,life=10,w=.06,forks=5,c=None,noise=.14):
    c = s.c if c is None else c
    seed = s.rand.randrange(1<<23)
    def build(k):
        return bolt_mesh(a,b,c,s.h,Random(seed+k//2),w,noise,forks)
    return s.morph('Discharge · branching leader',build,f,f+life,3,
                   fade=[(f+1,.96),(f+life*.42,.48),(f+life*.61,.81)])


def impact(s,p,f,r=1.,mode='fire',life=22):
    p = V(p)
    spark(s,p,f,r,s.c,min(12,life))
    crest(s,p,f+1,1.8*r,life-1,style='wild' if mode!='cold' else 'wave')
    sparks(s,p,f,r*2.28,93,life,s.c,lift=.95,fall=.81)
    m = Mesh()
    rng = s.rand
    for j in range(30):
        v = polar(rng.random()*tau,rng.uniform(.33,1.18),rng.uniform(-.29,1.))
        if mode in ('cold','blade'):
            m.shard(v*.46,v*1.55,rng.uniform(.03,.116),s.c if j%3 else s.h,2.)
        elif mode=='fire':
            m.wash(v*.63,rng.uniform(.25,.89),s.d,.6,n=12)
            m.stroke([v*t*1.6+Z*.36*t*t+polar(j+t*5,t*.17) for t in steps(12)],
                     lambda t:s.h.lerp(s.c,t).lerp(s.d,t*t),rng.uniform(.045,.21),2.6)
        else:
            m.stroke(line(v*.36,v*1.6),s.h if j%5==0 else s.c,rng.uniform(.012,.053),3.12)
    s.add('Fracture · '+mode,m,f,f+life,p,[(f,.04*r),(f+4,.79*r),(f+life,1.43*r)],
          [(f,-.17),(f+life,.45)],[(f+3,1),(f+8,.62)],noise=mode=='fire')


def flight(s,pos,f,end,r=.4,kind='plasma',tint=None,tail=9.,jets=13):
    c = s.c if tint is None else tint
    h,d,rng = s.h,s.d,s.rand
    times = range(f,end+1)
    def at(k):
        return V(pos(clamp((k-f)/(end-f))))
    motion = [(k,at(k)) for k in times]
    length = end-f
    end2 = end+min(7,tail*.55)
    seed = rng.randrange(1<<24)
    if kind in ('needle','knife'):
        m = Mesh()
        v = unit(at(end)-at(f))*r
        m.shard(-v*2.8,v*2.7,r*.53,c,2.5,.42).shard(-v*.85,v*2.75,r*.25,h,4.)
        m.stroke(line(-v*3,v*3),h,r*.086,4.)
        rot = 0.
    else:
        m = orb(Mesh(),r,h,c,d,kind,seed)
        rot = [(f,(0.,0.,0.)),(end,(1.22,2.9,5.28))]
    s.add('Flight · '+kind,m,f,end+3,motion,[(f,.18),(f+3,1.),(end,1.),(end+3,.12)],rot,
          [(f+2,1.),(end,1.)])
    def trail(k):
        m = Mesh()
        rng = Random(seed)
        for j in range(jets):
            a,dur = j*2.4,rng.uniform(.63,1.64)*tail
            amp = rng.uniform(.15,1.11)*r
            points = []
            for u in steps(22):
                t = k-u*dur
                ax,ay = orient(at(t+.2)-at(t-.2))
                theta = a+u*6.4-k*.135
                points.append(at(t)+(ax*cos(theta)+ay*sin(theta))*amp*(.53+1.28*u))
            m.stroke(points,lambda u:(h if j%4==0 else c).lerp(d,u**.61),
                     lambda u:r*(.52 if j%3==0 else .106)*(1-u)**.7,lambda u:1.9*(1-u)**.63,.24)
        return m
    s.morph('Slipstream · trailing ribbons',trail,f,int(end2),2,noise=kind=='plasma',fade=[(f+4,1.),(end,1.)])
    m = Mesh().wash(O,r*2.13,c,.38,X,Y)
    s.add('Flight · pool of light',m,f,end+2,[(k,V((pt.x,pt.y,.01))) for k,pt in motion])
