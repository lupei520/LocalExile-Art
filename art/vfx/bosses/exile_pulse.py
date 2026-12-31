"""ART-VFX-011 | An outward pressure wave and a blue-violet stellar implosion."""
from math import sin, cos, tau, pi
from common import keys
from .brushes import NIGHT, DAY, polar, size, spin, move, life
from .elements import FX


def build(scene, seed, energy):
    fx = FX(scene, seed, energy, 'EXILE', NIGHT, span=12.51, tilt=42, focus=.62)
    rng = fx.rng
    center = fx.group('Caster', (0, 0, .62))
    fx.gather(center, 1, 22, 2.75, 79, 3)
    iris = fx.nucleus(center, .66, DAY[1], 3, dark=True)
    size(iris, [(1, 0), (16, 1.21), (20, .48), (26, .86), (42, 1.31), (57, 1.59), (63, .33), (67, 0)])
    for i in range(5):
        ring = fx.arc('Axis', .86+i*.072, .023, DAY[1] if i%2 else 3, 4., iris, rot=(.47, .24*i, .7*i),
                      a=i, span=4.24, wave=.018, lift=.18)
        spin(ring, 1, 66, -.84-.31*i)
    fx.layer('02 • Expanding front')
    for i in range(3):
        f, end = 20+5*i, 45+7*i
        plate = fx.group('Shell', parent=center)
        size(plate, [(f, 0), (f+7, (.66, .66, .28)), (end-6, (.97, .97, .73)), (end, (1, 1, .81))])
        for j in range(9):
            a = tau*j/9
            r = 3.91-.31*i
            width = .85 if i == 0 else .47
            surface = fx.band('Curved shell', lambda u: polar(a+u*1.18, r, .31*sin(7*u+a)),
                              lambda u: polar(a+u*1.18, 1, -.74), width, [1, 2, 3][i], 2.2,
                              plate, turbulence=2.13, count=56)
            fx.fade(surface, [(f, 0.), (f+6, 1.), (end-6, .56), (end, 0.)])
            edge = fx.arc('Wave edge', r, .026, [0, 3, DAY[1]][i], 3.66, plate,
                          a=a, span=.64, wave=.052, lift=.31, count=32)
            keys(edge.data, 'bevel_depth', [(f, 0.), (f+7, .023), (end, 0.)])
        spin(plate, f, end, .245*(-1)**i)
    fx.layer('03 • Return current')
    for i in range(16):
        a = tau*i/16
        f, end = 26+i%8, 62+i%7
        r = rng.uniform(3.03, 4.16)
        angle = rng.uniform(1.2, 2.52)
        h = rng.uniform(.38, 1.56)
        path = lambda u: polar(a+angle*u, r*(1-u)**.73, h*sin(pi*u))
        arm = fx.group('Current', parent=center)
        mist = fx.band('Tidal ribbon', path, lambda u: polar(a+angle*u, 1, .45), .57,
                       2 if i%3 else 3, 1.63, arm, turbulence=2.3)
        fx.fade(mist, [(f, 0.), (f+9, .88), (end-8, .73), (end, 0.)])
        pts = [(*path(j/96), sin(pi*j/96)**.58) for j in range(97)]
        ob = fx.line('Star trail', pts, .018, 0 if i%3 else DAY[1], 3.28, arm)
        keys(ob.data, 'bevel_factor_end', [(f, 0.), (f+17, 1.)])
        keys(ob.data, 'bevel_factor_start', [(f+12, 0.), (end, 1.)])
        life(arm, f, f+6, end-8, end)
        spin(arm, f, end, .36)
    for i in range(182):
        a = rng.uniform(0, tau)
        radius = rng.uniform(2.13, 4.59)
        f = rng.randint(18, 40)
        d = rng.randint(18, 33)
        p = fx.line('Dust', [(0, -.12, 0, 0), (0, 0, 0, 1.), (.02, .05, 0, 0)],
                    rng.uniform(.006, .023), [0, 1, 3, DAY[1]][i%4], 4., center, rot=(0, 0, a))
        move(p, [(f+d*u, polar(a+u*1.61, radius*(1-u*u), .58*sin(2*pi*u))) for u in (j/8 for j in range(9))])
        life(p, f, f+4, f+d-3, f+d)
    fx.blast((0, 0, .65), 64, 1.47, 20, 3, chips=47, ground=False)
