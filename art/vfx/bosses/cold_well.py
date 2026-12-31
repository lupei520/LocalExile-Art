"""ART-VFX-009 | A wandering anomaly fractures into a persistent ice pool."""
from math import sin, cos, tau, pi, sqrt
from mathutils import Vector
from .brushes import NIGHT, ZERO, polar, size, spin, move, life
from .elements import FX


def build(scene, seed, energy):
    fx = FX(scene, seed, energy, 'WELL', NIGHT, span=10.77, tilt=46, focus=.54)
    rng = fx.rng
    def chase(t):
        return Vector((-3.22+3.95*t, 1.26*sin(t*tau)-.53*(1-t), 1.04+.18*sin(pi*t)-.97*t**8))
    orb = fx.group('Seeking anomaly')
    fx.nucleus(orb, .55, 1, 2, dark=True)
    fx.gather(orb, 1, 13, 1.31, 33, 1)
    for i in range(5):
        orbit = fx.group('Inclination', parent=orb, rot=(.46*i, -.57, .54*i))
        ring = fx.arc('Event horizon', .67+.043*i, .016, i%4, 4., orbit, a=i, span=4.6, wave=.04, lift=.16)
        spin(ring, 1, 47, (-1)**i*(1.56+.13*i))
    size(orb, [(1, 0), (11, 1.08), (16, 1), (41, .97), (44, 1.16), (47, 0)])
    move(orb, [(12+i, chase(i/33)) for i in range(34)])
    for j in range(47):
        t = j/47
        f = 12+int(33*t)
        p = chase(t)
        v = polar(j*2.4, rng.uniform(.12, .52), rng.uniform(-.5, .48))
        mote = fx.ball('Discarded light', rng.uniform(.013, .048), fx.solid(j%4, 3.4), at=p, segments=8)
        move(mote, [(f, p), (f+13, p+v)])
        life(mote, f, f+2, f+6, f+13)
        if j%3 == 0:
            mist = fx.disk('Chill trail', .99, 2, 1.35, at=p, rot=fx.face, turbulence=4.)
            life(mist, f, f+3, f+6, f+16)
    fx.layer('02 • Frost field')
    pool = fx.group('Ground contact', (.73, 0, .026))
    fx.blast(ZERO, 45, 2.64, 23, 1, pool, 56)
    water = fx.group('Stable radius', parent=pool)
    size(water, [(44, 0), (51, .82), (56, 1.), (98, 1.), (112, .84), (120, 0)])
    for i in range(4):
        radius = 3.19-.16*i
        mat = 1 if i%2 else 2
        sheet = fx.disk('Rime', radius, mat, .57, water, (0, 0, i*.014), turbulence=1.54+.58*i,
                        ridge=.73-i*.14, width=.26+.14*i, exponent=1.27, steps=36, count=112)
        spin(sheet, 44, 120, -.11-.046*i)
    for i in range(12):
        a, r = i*tau/12, rng.uniform(1.98, 2.84)
        spiral = fx.group('Eddy', parent=water)
        path = lambda u: polar(a-3.9*u, r*(1-u)**.71, .09+.14*sin(5*u+a))
        fx.band('Fog curl', path, lambda u: polar(a-3.9*u, 1), .35, 1 if i%3 else 3, .67,
                spiral, turbulence=3.08)
        pts = [(*path(u), sin(pi*u)**.6) for u in (k/92 for k in range(93))]
        fx.line('Icy filament', pts, rng.uniform(.009, .022), i%2, 3.36, spiral)
        spin(spiral, 44, 120, -.54-.035*i)
    eye = fx.nucleus(water, .42, 3, 2, (0, 0, .12), dark=True)
    size(eye, [(48, 0), (62, (1.31, 1.31, .43)), (97, (1., 1., .32)), (109, 0)])
    fx.layer('03 • Ice facets')
    mat = fx.stone(1, 2.64, 2.31, .61, True)
    for i in range(68):
        a, r = tau*i/68, rng.uniform(2., 2.82)
        h, w = rng.uniform(.13, .78), rng.uniform(.042, .147)
        verts = [polar(j*tau/5, w, .01) for j in range(5)] + [(.3*h, .09*h, h)]
        faces = [(j, (j+1)%5, 5) for j in range(5)] + [(4, 3, 2, 1, 0)]
        crystal = fx.mesh('Ice', verts, faces, mat, polar(a, r), pool, rot=(.12, .24, a))
        fx.line('Prism edge', [(*verts[2], .9), (*verts[-1], 0.)], .012, 0, 4., crystal)
        f = 48+rng.randrange(14)
        life(crystal, f, f+7, rng.randint(91, 102), rng.randint(107, 117))
    for i in range(72):
        a = rng.uniform(0, tau)
        r = rng.uniform(.55, 2.63)
        f = rng.randrange(47, 93)
        particle = fx.ball('Suspended ice', rng.uniform(.012, .042), fx.solid(i%2, 4.), water, segments=6)
        move(particle, [(f, polar(a, r)), (f+19, polar(a-.31, r-.47, rng.uniform(.4, 1.56)))])
        life(particle, f, f+4, f+10, f+19)
