"""ART-VFX-007 | A folded star disappears and strikes a displaced patch of ground."""
from math import cos, sin, pi, tau
from .brushes import NIGHT, DAY, polar, size, spin, move, life
from .elements import FX
from .actions import boulders, target


def build(scene, seed, energy):
    fx = FX(scene, seed, energy, 'VAULT', NIGHT, span=12.1, tilt=36.5, focus=.78)
    rng = fx.rng
    before = fx.group('Lost point', (-2.76, .62, .92))
    fx.nucleus(before, .58, 1, 2, dark=True)
    fx.gather(before, 1, 17, 2.11, 47)
    for i in range(6):
        ring = fx.arc('Collapsing orbit', .66+.104*i, .018, 0 if i%2 else 3, 4., before,
                      rot=(.38*i, .64, i*1.31), a=i, span=4.8, lift=.36)
        spin(ring, 1, 17, .5, 1)
    size(before, [(1, 0), (6, 1.09), (11, (.63, .57, 1.38)), (15, (.11, .11, 1.86)), (17, 0)])
    fx.layer('02 • Re-entry mark')
    center = fx.group('Slam centre', (.33, .09, 0))
    target(fx, center, 1.86, 16, 44, 1)
    fx.gather(center, 18, 44, 2.96, 72, 3)
    falling = fx.group('Gravity', parent=center)
    fx.nucleus(falling, .63, DAY[1], 2, dark=True)
    for i in range(11):
        a = tau*i/11
        pts = [(*polar(a+u*2.56, (.41+u*.76), .08+u*1.93), sin(pi*u)**.72) for u in (k/48 for k in range(49))]
        ob = fx.line('Vertical wake', pts, .031 if i%2 else .066, [0, 1, DAY[1]][i%3], 3.8, falling)
        spin(ob, 34, 46, -.34)
    move(falling, [(34, (0, 0, 3.28)), (38, (0, 0, 2.84)), (41, (0, 0, 1.77)), (44, (0, 0, 0))])
    size(falling, [(33, 0), (36, .48), (41, .85), (44, 1), (46, 0)])
    fx.layer('03 • Radial fracture')
    fx.blast((0, 0, .03), 44, 3.84, 33, 1, center, 90)
    boulders(fx, center, 44, 82, 3.64, 54, 1)
    for i in range(29):
        a = tau*i/29+rng.uniform(-.06, .06)
        fx.crack(center, a, rng.uniform(1.68, 3.5), 44+rng.randrange(3), rng.randint(67, 84), 1 if i%3 else DAY[1])
    for j in range(17):
        a = j*tau/17
        h, r = rng.uniform(.53, 2.08), rng.uniform(1.25, 2.74)
        sheet = fx.band('Impact crown', lambda u: polar(a+u*.23, .46+u*r, h*(1-(1-u)**2)),
                        polar(a+pi/2, 1), lambda u: .61*(1-u)**.64, 3 if j%3 else 1, 3.6,
                        center, turbulence=2.85, count=42)
        size(sheet, [(44, 0), (49, 1), (54, (1.08, 1.08, .67)), (65, (1.14, 1.14, .05))])
        fx.fade(sheet, [(47, 1), (55, .36), (65, 0)])
    warm = fx.disk('Afterglow', 2.13, DAY[1], 2.35, center, (0, 0, .058), turbulence=2.8)
    life(warm, 43, 48, 54, 81)
