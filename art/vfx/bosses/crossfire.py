"""ART-VFX-013 | Four pinions collapse to form a rotating hazard."""
from math import sin, cos, tau, pi
from common import keys
from .brushes import ASH, ZERO, polar, size, spin, move, life
from .elements import FX


def build(scene, seed, energy):
    fx = FX(scene, seed, energy, 'PYRE', ASH, span=11.5, tilt=48, focus=.36)
    rng = fx.rng
    pivot = fx.group('Centre', (0, 0, .48))
    star = fx.nucleus(pivot, .48, 1, 2, dark=True)
    size(star, [(1, 0), (18, .55), (27, 1.40), (35, 1), (102, 1), (110, .47), (118, 0)])
    fx.gather(pivot, 2, 27, 2.46, 57, 2)
    for i in range(4):
        a = pi*i/2+.37
        line = fx.group('Compression ray', parent=pivot, rot=(0, 0, a))
        fx.line('Feeder', [(0, 0, 0, .8), (2.43, 0, 0, 1), (3.28, 0, 0, .14)], .031, 1, 6, line)
        fx.band('Fuel', lambda u: (u*3.28, 0, .21*sin(pi*u)), (0, 1, .1), .52, 2, 3.4, line, turbulence=3.)
        fx.nucleus(line, .23, 1, 2, (3.28, 0, 0))
        size(line, [(1+i, 0), (4+i, (1, .19, .19)), (10+i, 1), (17, 1), (25, .03), (27, 0)])
    fx.blast((0, 0, .045), 26, 2.24, 20, 2, chips=47)
    fx.layer('02 • Rotor  |  change Z keys to alter speed')
    rotor = fx.group('Angular velocity', parent=pivot, rot=(0, 0, .3))
    keys(rotor, 'rotation_euler', [(27, (0, 0, .3)), (37, (0, 0, .53)), (105, (0, 0, 4.11)), (119, (0, 0, 4.47))])
    for i in range(4):
        arm = fx.group('Blade %02d' % (i+1), parent=rotor, rot=(0, 0, pi*i/2))
        size(arm, [(26, 0), (31, (.44, 1.5, 1.5)), (37, 1), (104, 1), (111, (1, .25, .25)), (117, 0)])
        fx.stream(arm, 3.54, .147, 1, 2, 5)
        fx.disk('Burn scar', (2.16, .58), 2, 1.9, arm, (1.9, 0, -.44), turbulence=3.06)
        fx.nucleus(arm, .136, 1, 2, (3.54, 0, 0))
        for j in range(7):
            r = 3.48-.18*j
            a = -.16-j*.039
            fx.arc('Trailing flare', r, .018 if j%2 else .01, 2 if j%3 else 1, 3.9, arm,
                   a=a, span=-a+.065, wave=.027, count=24)
        fx.band('Swept sector', lambda u: polar(-u*.73, 2.13, -.07), lambda u: polar(-u*.73, 1.),
                lambda u: 1.65*(1-u)**.46, 2, 1.12, arm, turbulence=2.27, taper=.34)
        for j in range(29):
            radius = rng.uniform(.69, 3.32)
            a = rng.uniform(-.57, -.01)
            z = rng.uniform(-.3, .37)
            obj = fx.line('Ember', [(*polar(a, radius, z), .12), (*polar(a+.026, radius, z), 1.),
                                    (*polar(a+.064, radius, z+.018), 0.)], rng.uniform(.005, .015), j%3, 3., arm)
            f = rng.randint(28, 87)
            life(obj, f, f+5, f+16, f+28)
    for j in range(3):
        ring = fx.arc('Gyre', .64+j*.14, .016, j, 5, star, a=2*j, span=5.06, wave=.06, lift=.24)
        spin(ring, 1, 120, -2-j*.26)
    fx.layer('03 • Extinction')
    fx.blast((0, 0, .06), 105, 1.25, 15, 2, chips=21)
