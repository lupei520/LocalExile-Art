"""ART-VFX-022 | Three high feeders converge on a moving cutter. The scar outlives it."""
from math import sin, cos, tau, pi
from mathutils import Vector
from common import keys
from .brushes import ASH, ZERO, polar, size, spin, move, life
from .elements import FX
from .actions import boulders


def build(scene, seed, energy):
    fx = FX(scene, seed, energy, 'RAIL', ASH, span=13.11, tilt=33, focus=1.68)
    rng = fx.rng
    src = Vector((-2.53, .36, 3.34))
    node = fx.group('Fusion point', src)
    eye = fx.nucleus(node, .51, 1, 2, dark=True)
    size(eye, [(1, 0), (16, .51), (35, 1.3), (39, .94), (48, 1.04), (75, 1.11), (82, 0)])
    for j in range(3):
        a = j*tau/3+.21
        p = Vector((2.03*cos(a), .37*sin(a), 1.14*sin(a)))
        feeder = fx.group('Feeder', parent=node, rot=p.to_track_quat('X', 'Z').to_euler())
        fx.stream(feeder, p.length, .084, 2, 1, 3)
        fx.nucleus(feeder, .21, 2, 1, (p.length, 0, 0))
        size(feeder, [(1+j*3, 0), (15+j*3, 1), (32, 1), (38, .48), (41, 0)])
    for j in range(7):
        circuit = fx.arc('Circuit', .65+.072*j, .018, 2 if j%2 else 1, 5., eye,
                         rot=(.83, .27*j, .66), a=j, span=3.01, wave=.041)
        spin(circuit, 1, 81, 1.62+j*.14, 1)
    fx.layer('02 • Target and track')
    start, end = Vector((-1.75, -1.91, .12)), Vector((3.73, -.25, .12))
    lane = fx.group('Ground direction', start, rot=(end-start).to_track_quat('X', 'Z').to_euler())
    for sign in (-1, 1):
        arc = fx.line('Telegraph', [(0, .34*sign, 0, .01), (1, .34*sign, 0, 1),
                                   (5.6, .34*sign, 0, .03)], .024, 2, 3.77, lane)
        keys(arc.data, 'bevel_factor_end', [(22, 0.), (37, 1.)])
        keys(arc.data, 'bevel_factor_start', [(46, 0.), (75, 1.)])
        life(arc, 22, 27, 69, 76)
    ray = fx.group('Tracking ray', src)
    fx.stream(ray, 1., .31, 1, 2, 10)
    bearing, length = [], []
    for f in range(38, 81):
        u = min(1., max(0., (f-45)/30))
        v = start.lerp(end, u)-src
        bearing.append((f, v.to_track_quat('X', 'Z').to_euler()))
        w = min(1., (f-38)/3, (80-f)/6)*(1.07+.15*sin(f*.61))
        length.append((f, (v.length*min(1., (f-38)/4), w, w)))
    keys(ray, 'rotation_euler', bearing)
    size(ray, length+[(81, 0)])
    light = fx.flare(None, 1.48, 0, 4.)
    life(light, 41, 43, 76, 81)
    move(light, [(45, start), (75, end)])
    fx.layer('03 • Progressive trench')
    for i in range(17):
        f = 42 if not i else 45+round(i*30/16)
        point = fx.group('Scar', start.lerp(end, i/16))
        scorch = fx.disk('Scorch', .93, 2, 3.52, point, turbulence=3.34)
        life(scorch, f-1, f+4, 86, 107)
        fx.fade(scorch, [(f, 1.), (f+12, .38), (96, .28), (107, 0)])
        fx.scatter(point, f, 14, 1.23, 10, 1)
        for side in (-1, 1):
            fx.crack(point, side*1.57+rng.uniform(-.27, .44), rng.uniform(.49, 1.08), f, 99+i%9, 1, .024)
        if i%4 == 0:
            fx.blast(ZERO, f, 1.26 if i < 16 else 1.82, 20, 1, point, 25)
            boulders(fx, point, f, f+22, 1.74, 10)
