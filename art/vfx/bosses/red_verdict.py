"""ART-VFX-012 | A six-hit, re-aiming discharge with a fractured black spine."""
from math import sin, cos, tau, pi, atan2, hypot
from common import keys
from .brushes import ASH, ZERO, polar, size, spin, move, life
from .elements import FX


def build(scene, seed, energy):
    fx = FX(scene, seed, energy, 'VERDICT', ASH, span=12.5, tilt=42, focus=.55)
    rng = fx.rng
    origin = fx.group('Emitter', (-3.84, .12, .64))
    core = fx.nucleus(origin, .51, 2, 2, dark=True)
    fx.gather(origin, 1, 22, 2.05, 51, 2)
    fx.disk('Penumbra', 2.57, 2, 2.38, core, (0, 0, -.55), turbulence=2.4)
    for i in range(11):
        a = tau*i/11
        r = rng.uniform(.8, 1.16)
        ang = a + .27
        pts = [(.34, .21), (r, .18), (r+.58, -.13), (r-.13, .025)]
        vs = [(x*cos(ang)-z*sin(ang), 0., z*cos(ang)+x*sin(ang)) for x, z in pts]
        ob = fx.mesh('Obsidian quill', vs, [(0, 1, 3), (1, 2, 3)], fx.stone(1, 1.65, 1.9, .2, True), parent=core)
        fx.line('Cut edge', [(*v, w) for v, w in zip(vs[:3], [.2, 1, 0])], .017, 2, 6.4, ob)
        spin(ob, 1, 94, 1.17, 1)
    timing = [(21, 2.42), (29, 1.71), (37, .63), (45, -.75), (54, -2.16), (66, -1.17)]
    pulses = [(1, 0), (12, .77)]
    for i, (f, y) in enumerate(timing):
        pulses.extend([(f-2, .84), (f, 1.24 if i == 5 else 1.07), (f+4, .78)])
        fx.layer(f'{i+2:02} • Discharge {i+1}')
        final = i == 5
        dx = 7.68 - .19*abs(y)
        length, a = hypot(dx, y), atan2(y, dx)
        lane = fx.group('Target bearing', parent=origin, rot=(0, 0, a))
        aim = fx.line('Sight line', [(0, 0, 0, .1), (length*.8, 0, -.40, 1.), (length, 0, -.5, 0)], .013, 2, 2.6, lane)
        life(aim, 4 if not i else f-6, f-3, f-1, f+1)
        root = fx.group('Bolt', parent=lane, rot=(0, .065, 0))
        end = f+(12 if final else 7)
        w = .48 if final else .267
        size(root, [(f-1, 0), (f, (.85, 1.31, 1.31)), (f+1, (1., 1., 1.)),
                    (end-4, (1., .77, .77)), (end, (1., 0., 0.)), (end+1, 0)])
        # The last, longer burst has two serrated rails around a dark core.
        for sign in (-1, 1):
            fx.band('Incandescent jet', lambda u: (u*length, 0, sign*w*.47*sin(pi*u)),
                    fx.up, lambda u: w*(1.79+.51*sin(u*18)), 2, 6.4, root, turbulence=2.4, taper=.44)
            fx.band('Ion sheath', lambda u: (u*length, 0, sign*w*.37*sin(pi*u)),
                    fx.up, w*1.17, 1, 3.44, root, taper=.22)
            for j in range(3):
                pts = []
                for k in range(35):
                    u = k/34
                    d = sign*w*(.37+j*.42+rng.uniform(-.08, .14+.18*j))*sin(pi*u)**.48
                    pts.append((length*u, -.18, d, (.5+rng.random()*.68)*sin(pi*u)**.48))
                ob = fx.line('Shard lightning', pts, w*(.106-j*.037), 0 if j == 0 else 1, 6., root)
                keys(ob.data, 'bevel_factor_start', [(f+2, 0.), (end, .97)])
        fx.line('Occluded axis', [(0, -.18, 0, 0), (1., -.27, 0, 1), (length-.46, -.23, 0, .53),
                                  (length, 0, 0, 0)], w*.19, (.037, .0003, .001), 1, root)
        fx.disk('Scattered beam', (length*.62, w*3.4), 2, 1.6, root, (length*.5, 0, -.26), turbulence=2.62)
        scar = fx.group('Scorch', (length, 0, -.59), lane)
        fx.blast(ZERO, f+1, 1.69 if final else .89, 25 if final else 14, 1 if final else 2, scar, 48 if final else 19)
        for j in range(9 if final else 5):
            fx.crack(scar, rng.uniform(0, tau), rng.uniform(.39, 1.23), f+1, 94-i%3, 2)
        for j in range(19):
            spark = fx.line('Spit', [(-rng.uniform(.12, .57), 0, 0, 0), (0, 0, 0, 1), (.04, 0, 0, 0)],
                            rng.uniform(.009, .023), 1 if j%4 else 0, 4., lane)
            x, z = rng.uniform(.3, length-.8), rng.uniform(-.68, .76)
            move(spark, [(f, (x, 0, 0)), (end+3, (x+1.4, z, z*1.68))])
            life(spark, f, f+2, f+4, end+3)
    size(core, pulses+[(77, 1.06), (81, .43), (89, 0)])
