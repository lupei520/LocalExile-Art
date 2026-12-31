"""Tidal Glyph Ring: engraved arcs, counter-rotating tracks and a rising release."""

from math import cos, pi, sin, tau
from random import Random

import bpy

from common import camera, curve, glow, keys


def polar(r, a, z, w=1):
    return r*cos(a), r*sin(a), z, w


def orbit(scene, name):
    obj = bpy.data.objects.new('TIDAL-' + name, None)
    obj.empty_display_type = 'PLAIN_AXES'
    obj.empty_display_size = .25
    scene.collection.objects.link(obj)
    return obj


def track(scene, name, material, depth, radius, start, span, lobes=0, rise=0, cyclic=False):
    points = []
    count = max(24, round(40 * abs(span) / pi))
    for i in range(count if cyclic else count + 1):
        p = i / count
        a = start + span*p
        taper = 1 if cyclic else .23 + .77*sin(pi*p)**.4
        points.append(polar(radius + lobes*(.5 - .5*cos(6*a)), a, .03 + rise*p*p, taper))
    return curve('TIDAL-' + name, points, depth, material, cyclic)


def reveal(obj, start, end, exit_start, exit_end, *, backwards=False):
    # Collapse the bevel span, not the shape, so the source line remains editable.
    if backwards:
        keys(obj.data, 'bevel_factor_start', [(1, 1), (start, 1), (end, 0)])
        keys(obj.data, 'bevel_factor_end', [(exit_start, 1), (exit_end, 0), (96, 0)])
    else:
        keys(obj.data, 'bevel_factor_end', [(1, 0), (start, 0), (end, 1)])
        keys(obj.data, 'bevel_factor_start', [(exit_start, 0), (exit_end, 1), (96, 1)])


def intensity(material, energy, pairs):
    strength = material.node_tree.nodes['Emission'].inputs['Strength']
    keys(strength, 'default_value', [(frame, level*energy) for frame, level in pairs])


def build(scene, seed, energy):
    rng = Random(seed)
    camera(scene, (0, -5.6, 7.8), (0, 0, .25), 8.55)
    outer = orbit(scene, 'Gold track · clockwise')
    inner = orbit(scene, 'Blue track · counterclockwise')
    keys(outer, 'rotation_euler', [(1, (0,0,-.18)), (20, (0,0,0)), (43, (0,0,.10)), (68, (0,0,.57)), (96, (0,0,1.43))])
    keys(inner, 'rotation_euler', [(1, (0,0,.3)), (42, (0,0,.04)), (68, (0,0,-.61)), (96, (0,0,-1.43))])

    gilt = glow('TIDAL-Sand gold', (1, .46, .115), 3*energy)
    copper = glow('TIDAL-Deep brass', (.85, .285, .105), 1.1*energy)
    blue = glow('TIDAL-Lagoon blue', (.034, .58, 1), 3*energy)
    pearl = glow('TIDAL-Sea glass', (.39, 1, .91), 4*energy)
    coral = glow('TIDAL-Coral phase flags', (1, .24, .19), 2*energy)
    intensity(gilt, energy, [(1, .5), (22, 2.3), (43, 2.4), (58, 4.3), (68, 3.4), (80, 1.3), (96, 0)])
    intensity(blue, energy, [(1, .8), (42, 1.5), (58, 3.8), (68, 3.2), (88, .23), (96, 0)])
    intensity(pearl, energy, [(1, .8), (42, 2.1), (58, 5.4), (68, 2.6), (91, .18), (96, 0)])
    intensity(copper, energy, [(1, .5), (18, 1.6), (58, 1.65), (84, .42), (96, 0)])
    intensity(coral, energy, [(1, .4), (46, 2.1), (59, 4.1), (69, 2), (88, .1), (96, 0)])

    for i in range(8):
        a = tau*i / 8
        arc = track(scene, f'Outer blade {i+1:02d}', gilt, .016, 2.28, a+.05, .65, -.052)
        arc.parent = outer
        reveal(arc, 2+i, 13+i, 67+i, 82+i)
        bevel = track(scene, f'Notched undercut {i+1:02d}', copper, .008, 2.12, a+.13, .43, .05)
        bevel.parent = outer
        reveal(bevel, 5+i, 15+i, 66+i, 80+i)
        split = (i % 3 == 0)
        for j in range(3 + split):
            b = a+.15+.115*j
            length = .11 if j == 0 else (.076 if j % 2 else .047)
            tick = curve(f'TIDAL-Tick {i:02d}.{j:02d}', [polar(2.02-length, b-.025, .034, .6), polar(2.02, b, .038)], .008, gilt if j == 0 else copper)
            tick.parent = outer
            reveal(tick, 17+(i+j)%9, 22+(i+j)%9, 71+(i+j)%6, 80+(i+j)%8)

    for i in range(6):
        a = tau*i/6
        waveform = track(scene, f'Lagoon crest {i+1:02d}', blue, .014, 1.53, a+.13, .76, .11)
        waveform.parent = inner
        reveal(waveform, 20+2*i, 31+2*i, 73+i, 90+i, backwards=True)
        diamond = curve(f'TIDAL-Diamond {i+1:02d}', [polar(r, a+t, .055) for r,t in [(1.58,0), (1.80,-.084), (1.98,0), (1.80,.084), (1.58,0)]], .014, coral)
        diamond.parent = inner
        reveal(diamond, 24+2*i, 31+2*i, 72+i, 85+i)
        stylus = curve(f'TIDAL-Inset pen {i+1:02d}', [polar(r,a+t,.04,w) for r,t,w in [(1.44,.12,.6),(1.29,.17,1),(1.09,.1,1),(1.02,.02,.3)]], .012, pearl)
        stylus.parent = inner
        reveal(stylus, 26+2*i, 37+i, 72+i, 86+i, backwards=True)

    for i in range(3):
        a = tau*i/3
        for j, (r, depth) in enumerate(((.63,.017), (.44,.009))):
            wave = track(scene, f'Heart nautilus {i+1} layer {j+1}', pearl if j == 0 else blue, depth, r, a, 1.57, .10)
            wave.parent = inner
            reveal(wave, 24+3*i+j, 39+2*i, 76+i+j, 90+2*i, backwards=(j==0))

    # Bolder traveling strokes lead the fine engraved detail as the charge builds.
    pulse = glow('TIDAL-Traveling light', (.38, .93, 1), 0)
    intensity(pulse, energy, [(1,0), (40,0), (49,2.6), (58,8.3), (63,4.1), (69,0)])
    lead = orbit(scene, 'Charge leads')
    keys(lead, 'rotation_euler', [(41,(0,0,-.48)),(58,(0,0,.06)),(69,(0,0,.66))])
    for i in range(3):
        a = tau*i/3
        stroke = track(scene, f'Charge lead {i+1}', pulse, .036, 1.19, a, .43, .05)
        stroke.parent = lead
        reveal(stroke, 44+i, 52+i, 60+i, 69)
        thread = track(scene, f'Charge echo {i+1}', pulse, .008, 1.05, a-.1, .20, .025)
        thread.parent = lead
        reveal(thread, 48+i, 55+i, 62+i, 69)

    # These ribbons start lying along the outer engravings, then follow helices up.
    for i in range(14):
        a = tau*i/14
        height = rng.uniform(.72, 1.42)
        filament = track(scene, f'Rising ink {i+1:02d}', blue if i%4 else gilt, .009, rng.uniform(1.43, 2.10), a, rng.uniform(.36,.68), .08, height)
        born = 66 + i%8
        reveal(filament, born, born+8, born+9, min(96, born+20))
        keys(filament, 'scale', [(1,(1,1,.01)), (born,(1,1,.05)), (born+9,(.92,.92,.91)), (96,(.77,.77,1))])
        keys(filament, 'rotation_euler', [(born,(0,0,.2)), (born+10,(0,0,.53)), (96,(0,0,.89))])
