"""ART-VFX-018 | A ring of decoys with a single true attack direction. No characters."""
from math import sin, cos, tau, pi
from common import keys
from .brushes import ASH, ZERO, polar, size, spin, move, life
from .elements import FX
from .actions import boulders


def build(scene, seed, energy):
    fx = FX(scene, seed, energy, 'FALSE', ASH, span=13.87, tilt=45.5, focus=.60)
    rng = fx.rng
    count = 12
    radius = 3.51
    angle = pi-.39
    # All stations use the same symbol until the charge reveals the caster.
    for j in range(count):
        a = angle+j*tau/count
        fx.layer(f'{j+1:02} • ' + ('Source' if not j else 'Decoy'))
        f = 1+min(j, count-j)*3
        station = fx.group('Origin', polar(a, radius, .61))
        move(station, [(f, polar(a-.5, radius*.63, 1.16)), (f+8, polar(a, radius, .61)),
                       (72, polar(a, radius, .61)), (93, polar(a+.16, radius+.41, .32))])
        iris = fx.nucleus(station, .257, 2, 2, dark=True)
        if j:
            size(iris, [(f, 0), (f+7, 1.14), (f+12, .94), (41, 1.18), (51, .74), (74, .63), (85+j%8, 0)])
        else:
            size(iris, [(f, 0), (f+7, 1.14), (f+12, .94), (41, 1.18), (51, 1.83), (55, 2.14), (73, 1.4), (93, 0)])
        for k in range(3):
            r = .37+.066*k
            curve = fx.arc('Halo', r, .015, 2 if k else 1, 4., iris, rot=fx.face, a=k*1.38,
                           span=4.27-k*.52, wave=.018, lift=.051)
            spin(curve, 1, 90, .98+k*.47, 1)
        for sign in (-1, 1):
            pts = [(.15*sign, 0, -.22, 0), (.38*sign, 0, .01, 1.), (.46*sign, 0, .42, .58),
                   (.37*sign, 0, .68, 0)]
            fx.line('Horn', pts, .046, 1, 3.6, iris)
        foot = fx.disk('Shadow fire', 1.05, 2, 2.81, station, (0, 0, -.59), turbulence=3.)
        life(foot, f, f+6, 71, 92)
        sight = fx.group('Lock', parent=station, rot=(0, 0, a+pi))
        ray = fx.line('Sight', [(0, 0, 0, .16), (.86, 0, 0, 1.), (radius, 0, 0, .13)],
                      .014, 2 if j else 1, 3.41, sight)
        keys(ray.data, 'bevel_factor_end', [(23+j%5, 0.), (39+j%3, 1.)])
        keys(ray.data, 'bevel_depth', [(23, 0.), (41, .014), (52, 0. if j else .036), (55, 0.)])
        if j:
            ripple = fx.arc('Dispel', .54, .012, 2, 4., station, rot=fx.face)
            size(ripple, [(73, 0), (81, 1.21), (90, 1.57)])
            keys(ripple.data, 'bevel_depth', [(77, .018), (91, 0.)])
            fx.scatter(station, 73+j%4, 15, .86, 7, 2)
    fx.layer('13 • Discharge')
    root = fx.group('Attack axis', polar(angle, radius, .61), rot=(0, 0, angle+pi))
    fx.gather(root, 39, 54, 1.53, 34, 1)
    beam = fx.group('True beam', parent=root)
    fx.stream(beam, 7.94, .30, 2, 1, 8)
    size(beam, [(52, 0), (54, (.55, 1.19, 1.19)), (55, (1., 1.48, 1.48)),
                (61, (1., .94, .94)), (68, (1., 1.16, 1.16)), (75, (1., .04, .04)), (76, 0)])
    fx.blast((radius, 0, -.57), 55, 1.92, 24, 1, root, 46)
    fx.blast((7.94, 0, -.52), 56, 1.31, 24, 2, root, 26)
    boulders(fx, fx.group('Ground', (radius, 0, -.59), root), 56, 82, 1.88, 28)
    ground = fx.disk('Scorched line', (4.2, .61), 2, 2.7, root, (3.96, 0, -.59), turbulence=4.12)
    life(ground, 53, 60, 72, 96)
