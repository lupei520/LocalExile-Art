"""ART-VFX-016 | A corridor assembles, contains alternating volleys and breaks apart."""
from math import sin, cos, tau, pi
from common import keys
from .brushes import ASH, polar, size, spin, move, life
from .elements import FX
from .actions import monolith, comet, boulders


def build(scene, seed, energy):
    fx = FX(scene, seed, energy, 'LANE', ASH, span=13.01, tilt=47, focus=.42)
    rng = fx.rng
    corridor = fx.group('Direction', rot=(0, 0, .40))
    for side in (-1, 1):
        fx.layer('01 • South wall' if side < 0 else '02 • North wall')
        y = side*1.62
        for j in range(29):
            x = -4.18+.3*j
            f = 1+round(j*.56)
            end = 100+round(j*.4)
            h = rng.uniform(.51, 1.05) if side > 0 else rng.uniform(.32, .73)
            monolith(fx, corridor, (x, y, 0), 0., .225, .24, h, f, end, 1 if j%3 else 2)
            if j%4 == 0:
                fx.scatter(fx.group('Rubble', (x, y, .012), corridor), f+2, 11, .58, 5, 2)
        for k in (-1, 1):
            pts = [(-4.38+8.76*j/96, y+.19*k+rng.uniform(-.066, .066), .017, .92+.3*sin(j))
                   for j in range(97)]
            lip = fx.line('Incandescent seam', pts, .026, 2, 4.2, corridor)
            keys(lip.data, 'bevel_factor_end', [(1, 0.), (18, 1.)])
            keys(lip.data, 'bevel_factor_start', [(92, 0.), (110, 1.)])
            life(lip, 1, 3, 107, 111)
        dust = fx.band('Wall dust', lambda u: (-4.51+9.02*u, y, .32), (0, .69, 1),
                       .91, 2, 1.47, corridor, turbulence=2.48)
        fx.fade(dust, [(1, 0.), (20, .94), (92, .77), (111, 0.)])
    fx.layer('03 • Alternating batteries')
    for side in (-1, 1):
        source = fx.group('Emitter', (-3.83, side*.74, .74), corridor)
        fx.nucleus(source, .32, 1, 2, dark=True)
        for i in range(3):
            curve = fx.arc('Spiral', .44+.082*i, .019, 2 if i%2 else 1, 4., source,
                           rot=(0, 1., .52), a=i, span=4.13, wave=.04)
            spin(curve, 1, 99, 1.56+i, 0)
        life(source, 10, 22, 78, 93)
    for j in range(8):
        f, side = 22+j*8, (-1)**j
        d = 21
        y = .74*side
        head = fx.group('Round %02d' % (j+1), parent=corridor)
        tail = comet(fx, head, .225, 1, 2, dark=True, length=7.73)
        size(tail, [(f, 0), (f+6, (.62, 1, 1)), (f+d, 1.)])
        life(head, f, f+3, f+d-1, f+d+1)
        move(head, [(f, (-3.81, y, .74)), (f+d, (3.92, y, .25))])
        trace = fx.line('Lane', [(-3.8, y, .045, 0.), (-2.76, y, .045, 1.), (3.97, y, .045, .04)],
                        .017, 2, 3.8, corridor)
        life(trace, f-6, f-3, f, f+3)
        muzzle = fx.flare(corridor, .89, 0, 5.2, (-3.83, y, .74), roll=.12)
        life(muzzle, f-2, f, f+2, f+6)
        fx.blast((3.94, y, .13), f+d, .97, 13, 2, corridor, chips=15)
    fx.layer('04 • Collapse')
    for j in range(8):
        pos = (-3.7+j*1.08, 1.62*(-1)**j, .04)
        boulders(fx, fx.group('Collapse', pos, corridor), 89+j, 112, 1.41, 7)
