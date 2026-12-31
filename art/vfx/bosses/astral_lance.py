"""ART-VFX-005 | A persistent three-dimensional ray spun inside a blue accretion collar."""
from math import sin, cos, pi, tau
from common import keys
from .brushes import DAY, NIGHT, polar, size, spin, move, life
from .elements import FX


def build(scene, seed, energy):
    fx = FX(scene, seed, energy, 'LANCE', DAY, span=12.0, tilt=32, focus=1.)
    rng = fx.rng
    origin = fx.group('Emitter', (-3.66, .86, 1.03), rot=(0, 0, -.246))
    fx.gather(origin, 1, 22, 1.95, 60, NIGHT[1])
    eye = fx.nucleus(origin, .545, NIGHT[1], NIGHT[2], dark=True)
    size(eye, [(1, 0), (11, .82), (18, .71), (22, 1.34), (32, 1), (80, 1), (87, .47), (93, 0)])
    for i in range(7):
        r = .78+.097*i
        wheel = fx.group('Gimbal', parent=origin, rot=(.34*i, 1.0+.10*i, .16*i))
        arc = fx.arc('Arclet', r, .016 if i%3 else .033, [0, 1, NIGHT[1]][i%3], 5., wheel,
                     a=i, span=pi*(.7+.16*i), wave=.032, lift=.24)
        spin(arc, 1, 94, (-1)**i*(1+i*.14))
        size(wheel, [(1+i, .0), (14+i, 1.28), (22+i, .78), (80, .82), (90+i, 0.)])
    foot = fx.disk('Reflected starlight', 2.5, NIGHT[1], .65, origin, (0, 0, -1.01), turbulence=1.9)
    life(foot, 1, 21, 81, 96)
    fx.layer('02 • Fixed channel')
    beam = fx.group('Ray length and radius', parent=origin)
    fx.stream(beam, 7.65, .282, 1, 2, 11)
    keys(beam, 'scale', [(18, (0, 0, 0)), (20, (.08, .22, .22)), (23, (1, 1.7, 1.7)),
                         (28, (1, 1, 1)), (47, (1, 1.17, 1.17)), (59, (1, .93, .93)),
                         (76, (1, 1.28, 1.28)), (81, (1, .92, .92)), (87, (1, 0, 0)), (88, (0, 0, 0))])
    for i in range(9):
        a = i*tau/9
        start = 18+i*6
        ring = fx.arc('Travelling pulse', .48, .024, NIGHT[1] if i%3 else 0, 5, beam,
                      rot=(a, pi/2, 0), a=a, span=4.7)
        move(ring, [(start, (.18, 0, 0)), (start+14, (7.6, 0, 0))])
        size(ring, [(start, 0), (start+3, 1.36), (start+10, .84), (start+14, 0)])
    for i in range(104):
        a, r = rng.uniform(0, tau), rng.uniform(.28, .97)
        f, d = rng.randint(19, 72), rng.randint(7, 17)
        obj = fx.line('Streaming sparks', [(-rng.uniform(.08, .5), 0, 0, 0), (0, 0, 0, 1), (.05, 0, 0, .01)],
                      rng.uniform(.004, .014), [0, 1, 3][i%3], 4, beam)
        move(obj, [(f+d*u, (7.65*u, cos(a+4*u)*r, sin(a+4*u)*r)) for u in (0, .25, .5, .75, 1)])
        life(obj, f, f+2, f+d-2, f+d)
    foot = fx.disk('Pool of light', (5.03, 1.17), 1, .47, origin, (3.8, 0, -1), turbulence=1.6)
    life(foot, 20, 25, 81, 91)
    fx.layer('03 • Termination')
    target = fx.group('Terminus', (7.65, 0, 0), origin)
    fx.blast((0, 0, 0), 23, 1.48, 19, 1, target, 36, False)
    spot = fx.flare(target, 1.43, 0, 8, roll=.26)
    size(spot, [(21, 0), (24, 1), (30, .62), (56, .94), (77, .73), (83, 1), (89, 0)])
    for i in range(7):
        fx.scatter(target, 24+i*8, 17, 1.23, 13, 1 if i%2 else 3)
    fx.blast((0, 0, -.94), 81, 1., 15, 1, target, 20)
