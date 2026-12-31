"""ART-VFX-021 | A short directional tell, discontinuous displacement, one shot."""
from math import sin, cos, tau, pi, atan2
from mathutils import Vector
from common import keys
from .brushes import ASH, polar, size, spin, move, life
from .elements import FX


def build(scene, seed, energy):
    fx = FX(scene, seed, energy, 'BLINK', ASH, span=10.71, tilt=41, focus=.73)
    rng = fx.rng
    a = Vector((-2.86, -1.61, .85))
    b = Vector((2.82, 1.66, .93))
    dest = Vector((-2.43, .19, .12))
    angle = atan2((b-a).y, (b-a).x)
    for j, p in enumerate((a, b)):
        root = fx.group('Remnant' if not j else 'New origin', p, rot=(0, 0, angle))
        fx.nucleus(root, .42, 2, 2, dark=True)
        for i in range(5):
            ob = fx.arc('Shear', .58+i*.074, .028, 1 if i%2 else 2, 4.8, root,
                        rot=(.62+i*.52, .72, .36*i), a=i, span=3.24, wave=.08)
            spin(ob, 1, 76, 1.12+i*.27, 0)
        if not j:
            size(root, [(1, 0), (9, 1.22), (13, 1), (16, (1.72, .22, .31)), (19, 0)])
        else:
            size(root, [(23, 0), (27, (1.44, .43, .5)), (32, 1.1), (41, .81), (44, 1.26), (57, .94), (72, 0)])
        fx.blast((p.x, p.y, .07), 15+11*j, 1.62, 16, 2, chips=31)
    fx.layer('02 • Vanishing trace')
    for k in range(41):
        u = k/41
        p = a.lerp(b, u)
        side = polar(angle+pi/2, rng.uniform(-.51, .51), rng.uniform(-.59, .59))
        f = 12+round(u*11)
        v = (b-a).normalized()
        shard = fx.line('Tell', [(*(-v*1.42), 0.), (0, 0, 0, 1.), (*(v*.18), .0)],
                        rng.uniform(.008, .034), k%3, 3.6)
        move(shard, [(f, p), (f+4, p+side*.74), (f+9, p+side+v*.85)])
        life(shard, f, f+2, f+4, f+9)
    fx.layer('03 • Single cast')
    d = dest-b
    axis = fx.group('Alignment', b, rot=d.to_track_quat('X', 'Z').to_euler())
    sight = fx.line('Direction', [(0, 0, 0, .04), (d.length*.7, 0, 0, 1), (d.length, 0, 0, .02)],
                    .017, 2, 3.44, axis)
    life(sight, 30, 36, 42, 44)
    ray = fx.group('Needle', parent=axis)
    fx.stream(ray, d.length, .163, 2, 1, 6)
    for i in range(4):
        ripple = fx.arc('Pressure', .41, .023, 1, 3.6, ray, rot=(0, pi/2, 0), a=i, span=4.86)
        move(ripple, [(42+i, (.38, 0, 0)), (49+i, (d.length, 0, 0))])
        life(ripple, 42+i, 44+i, 46+i, 49+i)
    size(ray, [(42, 0), (43, (.76, 1.57, 1.57)), (44, (1., 1.42, 1.42)),
               (48, 1.), (55, (1., 0., 0.)), (56, 0)])
    fx.blast(dest, 44, 1.82, 24, 1, chips=64)
    contact = fx.group('Impact', dest)
    for i in range(14):
        fx.crack(contact, i*tau/14, rng.uniform(.58, 1.33), 44, 76-i%5, 2)
