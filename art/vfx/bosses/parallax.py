"""ART-VFX-020 | Teleport, then offset emissions from the origin and the echo."""
from math import sin, cos, tau, pi, atan2
from mathutils import Vector
from common import keys
from .brushes import NIGHT, DAY, ZERO, polar, size, spin, move, life
from .elements import FX
from .actions import comet


def build(scene, seed, energy):
    fx = FX(scene, seed, energy, 'PARALLAX', NIGHT, span=12.08, tilt=38, focus=.84)
    rng = fx.rng
    start, finish = Vector((-3.46, 1.62, .97)), Vector((3.46, 1.62, .97))
    for j, pos in enumerate((start, finish)):
        fx.layer(f'0{j+1} • ' + ('Origin echo' if not j else 'Arrival'))
        pole = fx.group('Transfer site', pos)
        tone = 1 if not j else DAY[1]
        lamp = fx.nucleus(pole, .39, tone, 2, dark=True)
        for k in range(4):
            a = k*tau/4
            arch = fx.arc('Half orbit', .68+.071*k, .02, tone if k%2 else 0, 4.3, lamp,
                          rot=(.68, .83, a), a=a, span=4.81, lift=.39)
            spin(arch, 1, 108, 2.1+k*.16, 1)
        fx.disk('Parallax', 1.84, tone, 1.16, lamp, (0, 0, -.96), turbulence=2.81)
        if not j:
            size(lamp, [(1, 0), (8, 1.18), (14, (.04, .04, 1.86)), (16, 0),
                        (29, .73), (74, .73), (87, 0)])
        else:
            size(lamp, [(20, 0), (23, (.04, .04, 1.86)), (28, 1.18), (35, 1), (85, 1), (105, 0)])
        fx.blast((0, 0, -.90), 14+10*j, 1.36, 17, tone, pole, 24)
    fx.layer('03 • Fold through space')
    for i in range(16):
        h = rng.uniform(.31, 1.42)
        a = rng.uniform(0, tau)
        pts = []
        for k in range(65):
            u = k/64
            p = start.lerp(finish, u)+Vector((0, .44*cos(tau*u+a), h*sin(pi*u)+.26*sin(13*u+a)))
            pts.append((*p, sin(pi*u)**.6))
        ob = fx.line('Slipstream', pts, rng.uniform(.008, .028), 3 if i%2 else 1, 4.32)
        f = 11+i%5
        keys(ob.data, 'bevel_factor_end', [(f, 0.), (f+9, 1.)])
        keys(ob.data, 'bevel_factor_start', [(f+5, 0.), (f+13, 1.)])
        life(ob, f, f+2, f+11, f+14)
    fx.layer('04 • Alternating fire')
    for i in range(6):
        j = i%2
        tone = 1 if not j else DAY[1]
        source = finish if j else start
        dst = Vector(((1-2*j)*(2.36-i*.24), -2.09, .16))
        v = dst-source
        f = 30+i*7
        impact = f+24
        round_ = fx.group('Echo round', rot=(0, .11, atan2(v.y, v.x)))
        wake = comet(fx, round_, .241, tone, 2 if not j else DAY[2], length=6.83)
        size(wake, [(f, 0), (f+6, .85), (impact, 1.16)])
        move(round_, [(f, source), (impact, dst)])
        life(round_, f, f+3, impact-1, impact+1)
        light = fx.flare(None, .87, tone, 4., source, roll=.32)
        life(light, f-1, f+1, f+2, f+6)
        fx.blast(dst, impact, 1.16, 19, tone, chips=21)
