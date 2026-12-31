"""Shared kinetics for the missile, masonry and meteor shots."""
from math import cos, sin, pi, tau, atan2
from mathutils import Vector
from common import keys
from .brushes import ZERO, polar, size, spin, move, life


def comet(fx, parent, r, color=1, fringe=2, dark=False, length=5., thin=False):
    """The wake is authored in local -X. Grow it as the projectile accelerates."""
    if thin:
        fx.ball('Pellet', r, fx.solid(0, 4), parent, segments=16)
        fx.disk('Envelope', r*3.2, color, 3., parent, rot=fx.face)
    else:
        ball = fx.nucleus(parent, r, color, fringe, dark=dark)
        for i in range(3):
            wheel = fx.group('Skew orbit', parent=ball, rot=(.64+i, 1.04+i*.2, .25))
            seg = fx.arc('Magnetic loop', r*(1.13+.09*i), r*.047, color if i else 0, 5., wheel,
                         a=i*2.1, span=4.5, wave=.048*r, lift=.43*r)
            spin(seg, 1, fx.end, 2.3+i)
    tail = fx.group('Velocity wake', parent=parent)
    for i in range(1 if thin else 3):
        def path(u):
            return (-r*length*u, r*.23*u*sin(11*u+i*2), r*.44*u*sin(7*u+i*2.1))
        fx.band('Wake', path, fx.up, lambda u: (1-u)**.76*r*(1.8-.42*i),
                color if i%2 == 0 else fringe, 3.9-i, tail, turbulence=0 if thin else 3.5,
                taper=.32, count=24 if thin else 68)
    for i in range(1 if thin else 5):
        pts = []
        for j in range(48):
            u = j/47
            a = 2.4*i+6.7*u
            w = r*(.68+u*.96)
            pts.append((-length*r*u*(.65+i*.082), cos(a)*w, sin(a)*w, sin(pi*u)**.8*(1-u)))
        arm = fx.line('Plume', pts, r*.093, color if i%2 else 0, 3.5, tail)
        spin(arm, 1, fx.end, (-1)**i*fx.end/26, 0)
    return tail


def boulders(fx, parent, f, end, radius, count=20, tone=2):
    rng = fx.rng
    mat = fx.stone(tone, 1.36, 2.4, .21, True)
    for i in range(count):
        ang = tau*i/count+rng.uniform(-.09, .09)
        r = radius*rng.uniform(.45, 1.)
        h = r*rng.uniform(.08, .51)
        ob = fx.ball('Rock spall', rng.uniform(.036, .136)*radius/2.65, mat, parent,
                     rough=.46, segments=8)
        start = f+rng.randint(0, 4)
        stop = start+int((end-start)*rng.uniform(.62, 1.))
        size(ob, [(start, 0), (start+2, (1, .66, 1.42)), (stop-4, .67), (stop, 0)])
        move(ob, [(start+u*(stop-start), polar(ang, (.12+.88*u)*r, .06+4*h*u*(1-u)))
                  for u in (0, .16, .32, .48, .64, .80, .96, 1)])
        spin(ob, start, stop, rng.uniform(-1.2, 1.2), i%3)


def monolith(fx, parent, pos, angle, width, depth, height, f, end, edge=1):
    """A rough hexagonal barrier rises from the ground, with a heated cap."""
    rng = fx.rng
    root = fx.group('Barrier', pos, parent, (0, 0, angle))
    verts, faces = [], []
    dx, dy = rng.uniform(-.06, .06), rng.uniform(-.05, .05)
    for j, scale in enumerate([1., 1.04, .78]):
        for i in range(6):
            a = tau*i/6
            k = rng.uniform(.88, 1.11)*scale
            z = (0, .63, .95+rng.uniform(-.12, .1))[j]
            verts.append((k*width*cos(a)+dx*z, k*depth*sin(a)+dy*z, height*z))
            if j:
                l, r = (j-1)*6+i, (j-1)*6+(i+1)%6
                faces.extend([(l, r, r+6), (r+6, l+6, l)])
    faces.extend([tuple(reversed(range(6))), tuple(range(12, 18))])
    fx.mesh('Obsidian', verts, faces, fx.stone(2, 1.25, 2.12, .12, True), parent=root)
    fx.line('Hot edge', verts[14:18], .011, edge, 2.7, root)
    size(root, [(f, 0), (f+2, (1., 1., .28)), (f+6, (1., 1., 1.14)), (f+9, 1),
                (end-7, 1), (end-2, (1., 1., .15)), (end, 0)])
    return root


def target(fx, parent, radius, start, hit, index=1):
    g = fx.group('Landing zone', (0, 0, .024), parent)
    for i in range(3):
        fx.arc('Aim arc', radius, .016, index, 3.2, g, a=i*tau/3, span=1.93)
        fx.arc('Interior sweep', radius*.80, .009, 0, 1.6, g, a=i*tau/3+.28, span=1.08)
    fx.disk('Warning field', radius*1.18, 2, 1.30, g, ridge=.76, width=.24, exponent=1.55)
    ring = fx.arc('Countdown', radius, .012, 0, 3.3, g)
    size(ring, [(start, 1.28), (hit-2, .04), (hit, 0)])
    spin(g, start, hit, .32)
    life(g, start, start+5, hit, hit+4)
    return g


def meteor(fx, parent, radius, offset, start, hit, tail_length=2.2):
    """A spinning, fissured stone follows a falling arc. The wake trails the velocity."""
    head = fx.group('Falling body', parent=parent)
    d = Vector(offset)
    move(head, [(start+(hit-start)*u, (d.x*(1-u), d.y*(1-u), d.z*(1-u*u)+radius*.27))
                for u in (0, .2, .4, .6, .8, 1)])
    size(head, [(start, 0), (start+3, .64), (hit-2, 1), (hit, 1), (hit+3, 0)])
    ob = fx.ball('Basalt', radius, fx.stone(1, 3.2, 3.21, .26, True), head, rough=.124, segments=22)
    spin(ob, start, hit, .45, 1)
    spin(fx.arc('Ablation', radius*1.02, radius*.055, 1, 7.6, head, rot=fx.face,
                a=2, span=4.7, wave=radius*.084), start, hit, .32, 1)
    fx.disk('Fire', radius*3.25, 1, 4.08, head, rot=fx.face, turbulence=3.)
    for i in range(5):
        v = polar(i*tau/5, radius*.82)
        fx.band('Re-entry flame', lambda u: v*(1-u)+d.normalized()*radius*tail_length*u,
                (1, 0, 0), lambda u: radius*(1-u)*1.24, 2 if i%2 else 1,
                2.15, head, turbulence=3.4, count=32, taper=.4)
    return head
