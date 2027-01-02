"""ART-VFX-007: Shaper teleport slam, revision 0.2.0.

Local native descriptors establish vanish/appear/contact, a violet seal, dark
star-textured volumes, impact cylinders and a weapon sweep. Geometry and packed
PNGs below are original; no client mesh, texture, character or sound is embedded.
"""
from math import cos, sin, pi, tau
from pathlib import Path
import struct
import tempfile
import zlib
import bpy
import numpy as np
from mathutils import Vector, noise
from common import keys
from .brushes import polar, size, move, spin
from .elements import FX

REVISION = '0.2.0'
APPEAR, CONTACT = 25, 44
VIOLET = ((.58, .17, 1.), (.22, .008, 1.), (.058, .008, .18),
          (.11, .16, .38), (.004, .002, .014))


def smooth(a, b, value):
    t = np.clip((value-a)/(b-a), 0, 1)
    return t*t*(3-2*t)


def paint(kind):
    """Original astral clouds, encoded as straight-alpha FILE PNGs."""
    width, height = (512, 512) if kind in ('ground', 'mist', 'cold', 'smoke') else (512, 256)
    u, v = np.meshgrid((np.arange(width)+.5)/width, (np.arange(height)+.5)/height)
    coords = np.stack((np.cos(tau*u)*1.8, np.sin(tau*u)*1.8, v*3.5), axis=-1)
    def field(freq, offset):
        values = [noise.fractal(Vector(p)*freq+Vector(offset), .8, 2., 4) for p in coords.reshape(-1, 3)]
        return np.asarray(values, dtype=np.float32).reshape(height, width)*.5+.5
    broad = field(1.8, (2.1, -3.8, 1.7))
    fine = field(5.1, (-4.3, .7, 2.9))
    cloud = smooth(.32, .82, broad)*(.62+.38*fine)
    rgb = np.zeros((height, width, 3), dtype=np.float32)
    if kind == 'curtain':
        rgb[:] = (.00015, .00019, .00038)
        ribbon = np.exp(-((v-.49-.14*np.sin(tau*u+.3))/.14)**2)
        rgb += (ribbon*cloud)[..., None]*np.array((.016, .019, .052))
        rgb += cloud[..., None]*np.array((.0014, .0005, .004))
        edge = np.maximum(np.abs(2*u-1), np.abs(2*v-1))
        alpha = 1-smooth(.91+.065*broad, 1., edge)
    elif kind == 'tear':
        rgb[:] = (.00010, .00008, .00030)
        rgb += cloud[..., None]*np.array((.0018, .0004, .007))
        across = 1-smooth(.63+.15*broad, 1., np.abs(u*2-1))
        alpha = across*(.46+.54*smooth(.24, .62, broad))
    elif kind == 'burst':
        rgb[:] = (.030, .003, .24)
        rgb += cloud[..., None]*np.array((.030, .006, .14))
        alpha = (.16+.34*cloud)*(1-smooth(.65, 1., v))
    elif kind == 'void':
        rgb[:] = (.0013, .0006, .004)
        rgb += cloud[..., None]*np.array((.019, .003, .061))
        alpha = (.30+.56*smooth(.20, .72, broad))*(.48+.52*np.sin(pi*v))
    elif kind == 'skirt':
        ragged = .68+.17*np.sin(tau*9*u)+.09*np.sin(tau*23*u+1.3)
        body = smooth(.01, .12, v)*(1-smooth(ragged-.18, ragged+.08, v))
        rgb[:] = (.011, .002, .040)
        rgb += cloud[..., None]*np.array((.066, .007, .20))
        alpha = body*(.15+.70*cloud)
    elif kind in ('mist', 'cold', 'smoke'):
        radius = np.sqrt((u*2-1)**2+(v*2-1)**2)
        alpha = (1-smooth(.18, 1., radius))**1.4*(.10+.50*cloud)
        rgb[:] = {'mist':(.13, .007, .46), 'cold':(.10, .24, .42), 'smoke':(.0004, .0003, .0011)}[kind]
        if kind == 'cold':alpha *= .32
        if kind == 'smoke':alpha = np.minimum(1., alpha*2.8)
    else:
        x, y = u*2-1, v*2-1
        radius = np.sqrt(x*x+y*y);angle = np.arctan2(y, x)
        alpha = (1-smooth(.74, .99, radius))*(.36+.35*cloud)
        rgb[:] = (.0011, .0007, .003)
        arc = np.exp(-((radius-.64-.04*np.sin(3*angle))/.12)**2)
        rgb += (arc*cloud)[..., None]*np.array((.027, .007, .085))
    if kind in ('void', 'curtain', 'skirt', 'ground'):
        rng = np.random.default_rng(87207)
        for _ in range(185 if kind != 'ground' else 95):
            sx, sy = rng.random(2)
            d = ((u-sx)*width)**2+((v-sy)*height)**2
            star = np.exp(-d/rng.uniform(.18, .85))*rng.uniform(.018, .15)
            rgb += star[..., None]*np.array((.33, .39, .84))
    rgba = np.concatenate((np.clip(rgb, 0, 1), np.clip(alpha, 0, 1)[..., None]), axis=-1)
    rgb = rgba[:, :, :3]
    rgb[:] = np.where(rgb <= .0031308, 12.92*rgb, 1.055*np.maximum(rgb, 0)**(1/2.4)-.055)
    encoded = np.rint(np.clip(rgba, 0, 1)*255).astype(np.uint8)
    def chunk(tag, data):
        return struct.pack('>I', len(data))+tag+data+struct.pack('>I', zlib.crc32(tag+data)&0xffffffff)
    png = (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 6, 0, 0, 0))+
           chunk(b'IDAT', zlib.compress(b''.join(b'\x00'+row.tobytes() for row in encoded[::-1]), 6))+chunk(b'IEND', b''))
    with tempfile.TemporaryDirectory(prefix='vault-paint-') as folder:
        path = Path(folder)/(kind+'.png');path.write_bytes(png)
        image = bpy.data.images.load(str(path), check_existing=False)
        image.name = 'Vault '+kind+' original';image.pack()
        image.filepath_raw = '//textures/vault-'+kind+'.png'
    return image


def painted(fx, kind, image, power=1., velocity=(0., 0.)):
    material = bpy.data.materials.new('Vault'+kind+'Original')
    material.use_nodes = True;material.diffuse_color = (*VIOLET[1], 1)
    tree = material.node_tree;tree.nodes.clear()
    uv = tree.nodes.new('ShaderNodeTexCoord')
    drift = tree.nodes.new('ShaderNodeVectorMath');drift.operation = 'ADD'
    tree.links.new(uv.outputs['UV'], drift.inputs[0])
    keys(drift.inputs[1], 'default_value', [(1, (0., 0., 0.)), (84, (velocity[0]*83/24, velocity[1]*83/24, 0.))])
    texture = tree.nodes.new('ShaderNodeTexImage');texture.image = image;texture.extension = 'REPEAT'
    tree.links.new(drift.outputs[0], texture.inputs['Vector'])
    shader = tree.nodes.new('ShaderNodeBsdfPrincipled')
    shader.inputs['Roughness'].default_value = 1;shader.inputs['Specular IOR Level'].default_value = 0
    shader.inputs['Emission Strength'].default_value = power*fx.energy
    for output, target in (('Color', 'Base Color'), ('Color', 'Emission Color'), ('Alpha', 'Alpha')):
        tree.links.new(texture.outputs[output], shader.inputs[target])
    if kind in ('curtain', 'tear'):
        # Ink uses a cutout, matching the native AlphaTest construction and
        # keeping merged native layers from sorting behind translucent vapour.
        clip = tree.nodes.new('ShaderNodeMath');clip.operation = 'GREATER_THAN'
        clip.inputs[1].default_value = .48
        tree.links.new(texture.outputs['Alpha'], clip.inputs[0])
        tree.links.new(clip.outputs[0], shader.inputs['Alpha'])
    tree.links.new(shader.outputs[0], tree.nodes.new('ShaderNodeOutputMaterial').inputs['Surface'])
    material.surface_render_method = 'BLENDED';material.use_backface_culling = True
    if kind in ('curtain', 'tear'):
        material.surface_render_method = 'DITHERED'
    material['vfx_native_paint'] = True;material['vfx_uv_velocity'] = list(velocity)
    return material


def mesh(fx, name, verts, faces, coords, material, parent=None, at=(0, 0, 0), rot=(0, 0, 0)):
    ob = fx.mesh(name, verts, faces, material, at, parent, rot)
    uv = ob.data.uv_layers.new(name='VaultUV');uv.active_render = True
    for face in ob.data.polygons:
        for loop in face.loop_indices:
            uv.data[loop].uv = coords[ob.data.loops[loop].vertex_index]
    ob['vfx_native_paint'] = True
    return ob


def plane(fx, name, radius, material, parent, at=(0, 0, 0), rot=(0, 0, 0)):
    return mesh(fx, name, [(-radius, -radius, 0), (radius, -radius, 0), (radius, radius, 0), (-radius, radius, 0)],
                [(0, 1, 2, 3)], [(0, 0), (1, 0), (1, 1), (0, 1)], material, parent, at, rot)


def shell(fx, name, radius, material, parent):
    verts, uv, faces = [], [], [];count, rows = 64, 28
    for j in range(rows+1):
        v = j/rows;t = (v-.5)*pi
        for i in range(count+1):
            u = i/count
            verts.append((radius*cos(t)*cos(tau*u), radius*cos(t)*sin(tau*u), radius*sin(t)))
            uv.append((u, v))
            if i and j:
                k = len(verts)-1;faces.append((k-count-2, k-count-1, k, k-1))
    ob = mesh(fx, name, verts, faces, uv, material, parent)
    ob.data.polygons.foreach_set('use_smooth', [True]*len(faces))
    return ob


def cylinder(fx, name, radius, height, material, parent):
    verts, uv, faces = [], [], [];count, rows = 112, 16
    for j in range(rows+1):
        v = j/rows
        for i in range(count+1):
            u = i/count;a = tau*u;r = radius*(.93+.17*v+.024*sin(9*a+2*v))
            verts.append((r*cos(a), r*sin(a), height*v));uv.append((u*2, v))
            if i and j:
                k = len(verts)-1;faces.append((k-count-2, k-count-1, k, k-1))
    return mesh(fx, name, verts, faces, uv, material, parent)


def hemisphere(fx, material, parent):
    verts, uv, faces = [], [], [];count, rows = 112, 24
    for j in range(rows+1):
        v = j/rows;t = v*pi/2
        for i in range(count+1):
            u = i/count;a = tau*u
            radius = 1.72*cos(t)*(1+.036*sin(7*a+v*3))
            verts.append((radius*cos(a), radius*sin(a), 1.49*sin(t)))
            uv.append((u*2, v))
            if i and j:
                k = len(verts)-1;faces.append((k-count-2, k-count-1, k, k-1))
    return mesh(fx, 'Expanding violet impact shell', verts, faces, uv, material, parent)


def rupture(fx, parent, materials):
    """Tall black torn sheets over a brief, thick violet pressure shell."""
    rng = fx.rng
    dome = hemisphere(fx, materials['burst'], parent)
    size(dome, [(43, 0), (44, (.56, .56, .65)), (46, (1.47, 1.47, 1.42)),
                (49, (1.73, 1.73, 1.08)), (53, (1.84, 1.84, .43)), (58, 0)])
    for i in range(15):
        a = tau*i/15+rng.uniform(-.14, .14)
        h = rng.uniform(3.9, 5.3)-max(0, sin(a))*.70
        reach = rng.uniform(.45, 1.20);width = rng.uniform(.24, .58)
        verts, uv, faces = [], [], []
        for j in range(41):
            v = j/40
            radius = .24+reach*(v**1.65)+.09*sin(12*v+a)
            center = polar(a+.16*sin(v*3+a), radius, h*v)
            across = polar(a+pi/2, 1)
            w = width*(.24+.76*sin(pi*v)**.55)*(1-v**7)
            w *= 1+.23*sin(47*v+i)
            for side in (-1, 1):
                verts.append(center+across*w*side)
                uv.append(((side+1)/2, v))
            if j:
                k = len(verts)-1;faces.append((k-3, k-2, k, k-1))
        # A sheet viewed from either side remains an opaque tear in space.
        faces += [tuple(reversed(face)) for face in faces.copy()]
        ob = mesh(fx, 'Black vertical rupture', verts, faces, uv, materials['tear'], parent)
        start = 44+(i%3 == 0)
        size(ob, [(start-1, 0), (start, (.36, .36, .26)), (47, (1., 1., 1.)),
                  (50, (1.12, 1.12, .89)), (55, (1.31, 1.31, .56)), (62, (1.48, 1.48, .11)), (65, 0)])
        move(ob, [(44, (0, 0, 0)), (51, polar(a, .16, -.02)), (63, polar(a, .44, -.12))])
    for i in range(46):
        a = rng.uniform(0, tau);reach = rng.uniform(.78, 2.5);h = rng.uniform(.6, 2.6)
        ob = mesh(fx, 'Flying ink fragment', [(-.07, 0, -.16), (.10, .01, -.10), (.07, 0, .20), (-.02, -.01, .26)],
                  [(0, 1, 2, 3), (3, 2, 1, 0)], [(0, 0), (1, 0), (1, 1), (0, 1)], materials['tear'], parent)
        start = 44+rng.randrange(3);end = start+rng.randrange(12, 23)
        move(ob, [(start, polar(a, .2, .12)), (start+5, polar(a, reach*.70, h)),
                  (end, polar(a+.12, reach, h*.24))])
        size(ob, [(start-1, 0), (start+1, rng.uniform(.5, 1.15)), (end-4, .55), (end, 0)])
        spin(ob, start, end, rng.uniform(-.21, .21))
    for i in range(9):
        a = tau*i/9
        ob = plane(fx, 'Expanding dark impact smoke', rng.uniform(1.05, 1.48), materials['smoke'], parent,
                   polar(a, .48, .16), fx.face)
        move(ob, [(44, polar(a, .48, .20)), (51, polar(a, 1.9, .42)), (64, polar(a+.1, 2.6, .16))])
        size(ob, [(43, 0), (46, .84), (51, 1.24), (60, 1.13), (71, 0)])


def curtain(fx, material, parent):
    """Broad folded astral cloth with a curling lower edge and torn silhouette."""
    verts, uv, faces = [], [], [];count, rows = 52, 34
    for j in range(rows+1):
        v = j/rows
        for i in range(count+1):
            u = i/count
            edge = .045*sin(77*u)+.027*sin(137*u+.7)
            x = (u-.5)*(2.65+.48*v)+.20*sin(pi*v)
            y = -.44+.60*cos((u-.5)*pi)+.24*sin(pi*v+u*4)+.24*(1-v)**3
            z = -1.05+2.75*v+.15*sin(pi*u)+edge*(abs(2*v-1)**8)
            verts.append((x, y, z));uv.append((u, v))
            if i and j:
                k = len(verts)-1;faces.append((k-count-2, k-count-1, k, k-1))
    ob = mesh(fx, 'Unfurling black star curtain', verts, faces, uv, material, parent)
    ob.data.polygons.foreach_set('use_smooth', [True]*len(faces))
    return ob


def stroke(fx, parent, name, points, width=.008, tone=1, power=1.35, end=61):
    ob = fx.line(name, points, width, tone, power, parent)
    keys(ob.data, 'bevel_depth', [(1, 0.), (43, 0.), (44, width*.48), (46, width),
                                 (50, width*.86), (56, width*.28), (end, 0.)])
    return ob


def rune(fx, parent):
    """Four-cardinal seal, illuminated at contact, without a pre-hit countdown."""
    for radius, width in ((2.43, .010), (2.24, .006), (1.52, .006), (.83, .005)):
        stroke(fx, parent, 'Seal circle', [(*polar(tau*k/144, radius, .038), 1.) for k in range(145)], width)
    for i in range(8):
        a = tau*i/8;at = polar(a, 1.79, .041)
        stroke(fx, parent, 'Eight inner knots', [tuple(at+polar(tau*k/40, .205))+(1.,) for k in range(41)], .007)
        stroke(fx, parent, 'Seal spoke', [(*polar(a, .12, .04), .12), (*polar(a, 1.58, .04), 1.)], .006)
        stroke(fx, parent, 'Interlace', [(*polar(a+u*pi/4, 1.91+.26*sin(u*pi), .042), 1.)
                                        for u in (k/32 for k in range(33))], .007)
    for i in range(4):
        a = tau*i/4;at = polar(a, 2.43, .045)
        stroke(fx, parent, 'Cardinal roundel', [tuple(at+polar(tau*k/48, .238))+(1.,) for k in range(49)], .010)
        stroke(fx, parent, 'Cardinal diamond', [(*polar(a+d, r, .044), 1.) for d, r in
               ((0, 2.99), (.085, 2.43), (0, 2.05), (-.085, 2.43), (0, 2.99))], .010)
        stroke(fx, parent, 'Roundel cross', [(*polar(a, r, .048), 1.) for r in (2.08, 2.82)], .005)
    for i in range(48):
        if i%6 in (0, 1, 5):continue
        a = tau*i/48
        stroke(fx, parent, 'Short seal etching', [(*polar(a, 2.065, .044), .5),
               (*polar(a+.018, 2.12, .044), 1.), (*polar(a-.009, 2.172, .044), .5)], .004, power=2.2)


def transit(fx, parent, material, mist, start, disappear):
    body = curtain(fx, material, parent)
    if disappear:
        size(body, [(1, (.12, .18, .32)), (4, (.62, .74, .72)), (8, (1.02, 1., .98)),
                    (11, (1.12, 1.16, 1.04)), (14, (.22, .24, 1.12)), (17, 0)])
        spin(body, 1, 17, -.13)
    else:
        size(body, [(24, 0), (25, (.10, .12, .20)), (29, (.43, .46, .65)), (33, (.78, .71, .92)),
                    (38, (.86, .84, 1.05)), (41, (.64, .58, 1.02)), (44, (.15, .13, .37)), (46, 0)])
        move(body, [(25, (0, .12, 2.62)), (33, (0, .10, 2.10)), (40, (0, 0, 1.66)), (44, (0, 0, .41))])
        spin(body, 25, 44, .12)
    for i in range(3):
        a = tau*i/3
        points = [(*polar(a+u*1.16, (.41+.11*sin(9*u+a))*(1-u*.48), -.84+2.60*u),
                   max(0, sin(pi*u))**1.3) for u in (k/42 for k in range(43))]
        ob = fx.line('Faint curtain edge light', points, .002 if i%2 else .004, 1, .32, parent)
        if disappear:
            size(ob, [(1, (.74, .74, .78)), (7, (.87, .87, 1.06)), (13, (.18, .18, 1.13)), (17, 0)])
        else:
            size(ob, [(24, 0), (28, (.18, .18, 1.37)), (34, (.77, .77, 1.12)), (40, (.62, .62, .76)), (44, 0)])
            move(ob, [(25, (0, 0, 1.0)), (38, (0, 0, .66)), (44, (0, 0, -.1))])
    haze = plane(fx, 'Transit haze', 1.36, mist, parent, (0, .36, .4), fx.face)
    size(haze, [(start-1, 0), (start+4, 1), (start+10, .58), (start+16, 0)])
    for i in range(21):
        # Separate irregular tatters make the opening resemble the provided
        # disintegration image; each is editable and ordinarily keyframed.
        x, z = fx.rng.uniform(-1.5, 1.5), fx.rng.uniform(-.30, 1.55)
        chip = mesh(fx, 'Curtain tatter', [(-.10, 0, -.08), (.11, .03, -.05), (.06, 0, .12), (-.08, -.02, .07)],
                    [(0, 1, 2, 3)], [(0, 0), (1, 0), (1, 1), (0, 1)], material, parent)
        if disappear:
            move(chip, [(1, (x*.38, .02, z*.3)), (7, (x, .03, z)), (14, (x*.4, .06, z+1.0))])
            size(chip, [(1, 0), (4, 1.25), (9, .94), (16, 0)])
        else:
            move(chip, [(26, (x*.3, .1, z+2.2)), (34, (x*.90, .02, z+1.4)), (43, (x*.28, 0, z*.6))])
            size(chip, [(25, 0), (29, .75), (35, 1), (44, 0)])


def preslam_lightning(fx, parent, material):
    cold = (.48, .70, 1.)
    for i in range(14):
        a = tau*i/14+.12
        start = polar(a, .52, fx.rng.uniform(1.02, 1.75))
        end = polar(a+.21, fx.rng.uniform(1.80, 2.65), .06)
        points = []
        for j in range(19):
            u = j/18;p = start.lerp(end, u)
            jitter = sin(pi*u)
            p += Vector((fx.rng.uniform(-.13, .13), fx.rng.uniform(-.14, .14), fx.rng.uniform(-.15, .15)))*jitter
            points.append((*p, .45+.55*sin(pi*u)))
        bolt = fx.line('Cold pre-slam lightning', points, .010 if i%3 else .016, cold, 3.1, parent)
        begin = 36+(i%5)
        blink = [(1, 0), (begin-1, 0), (begin, 1), (begin+1, .78), (begin+2, 0), (43, 0), (44, 0)]
        size(bolt, sorted(dict(blink).items()))
        glow = fx.line('Cold lightning glow', points, .031, (.12, .32, .65), .26, parent)
        size(glow, sorted(dict(blink).items()))
        fork_start = Vector(points[9][:3]);fork_end = end+polar(a+.7, .35, .07)
        fork = fx.line('Cold lightning fork', [tuple(fork_start.lerp(fork_end, j/8)+
                        Vector((.06*sin(j*3.1), .05*cos(j*4.3), .07*sin(j*2.2))))+(1-j/10,)
                        for j in range(9)], .005, cold, 2.0, parent)
        size(fork, sorted(dict(blink).items()))
    haze = plane(fx, 'Brief cold re-entry haze', 2.95, material, parent, (0, .2, .64), fx.face)
    size(haze, [(35, 0), (38, .76), (41, 1), (44, 0)])


def build(scene, seed, energy):
    fx = FX(scene, seed, energy, 'VAULT', VIOLET, span=12.2, tilt=41, focus=1.25)
    ground = next(o for o in scene.objects if any('Preview ground' in c.name for c in o.users_collection))
    ramp = next(n for n in ground.active_material.node_tree.nodes if n.type == 'VALTORGB')
    for element, color in zip(ramp.color_ramp.elements, ((.006, .009, .014), (.028, .035, .046), (.055, .065, .08))):
        element.color = (*color, 1)
    rng = fx.rng
    materials = {kind: painted(fx, kind, paint(kind), power, velocity) for kind, power, velocity in
                 (('void', 1.0, (.045, 0.)), ('curtain', 1.0, (0., 0.)), ('skirt', 2.2, (.075, 0.)),
                  ('ground', 1.0, (0., 0.)), ('mist', 1.6, (0., 0.)), ('cold', 1.2, (0., 0.)),
                  ('tear', .8, (0., 0.)), ('burst', 1.0, (.025, 0.)), ('smoke', .55, (0., 0.)))}
    origin = fx.group('Vanish position', (-2.70, .75, 1.03))
    transit(fx, origin, materials['curtain'], materials['cold'], 1, True)
    for i in range(36):
        a = rng.uniform(0, tau);r = rng.uniform(.28, 1.02)
        ob = fx.line('Vanishing star', [(0, 0, -.035, 0.), (0, 0, 0, 1.), (0, 0, .08, 0.)],
                     rng.uniform(.004, .010), 3 if i%4 else 0, 1.9, origin)
        start = rng.randrange(1, 9);end = start+rng.randrange(6, 11)
        move(ob, [(start, polar(a, r, rng.uniform(-.4, .6))), (end, polar(a+.3, r*.16, rng.uniform(.6, 1.4)))])
        size(ob, [(start-1, 0), (start+1, 1), (end, 0)])
    fx.layer('02 - Reappear and weapon sweep')
    center = fx.group('Contact position', (.48, -.02, 0))
    transit(fx, center, materials['curtain'], materials['cold'], APPEAR, False)
    preslam_lightning(fx, center, materials['cold'])
    for i in range(4):
        spread = (i-1.5)/3;points = []
        for k in range(53):
            u = k/52
            points.append((-.65+.96*u+.55*sin(pi*u)+spread*.20, -.16+spread*.23,
                           3.25*(1-u)**.74+.12, sin(pi*u)**1.1))
        ob = fx.line('Arcing downstroke', points, .003 if i%3 else .008, 1, .65, center)
        start = 37+(i%3)
        size(ob, [(start-1, 0), (start, 1), (44, 1), (46, 0)])
        keys(ob.data, 'bevel_factor_end', [(start, .02), (40, .52), (44, 1.)])
        keys(ob.data, 'bevel_factor_start', [(start, 0.), (40, .12), (44, .87), (46, 1.)])
    fx.layer('03 - Contact rune and astral shock')
    rune(fx, center)
    rupture(fx, center, materials)
    stain = plane(fx, 'Astral ground imprint', 3.04, materials['ground'], center, (0, 0, .022))
    size(stain, [(43, 0), (44, .92), (47, 1), (72, 1.02), (84, 0)])
    for i, radius in enumerate((1.18, 1.53)):
        ob = cylinder(fx, 'Torn impact cylinder', radius, 1.58 if i == 0 else 1.12, materials['skirt'], center)
        spin(ob, 44, 64, .035 if i else -.026)
        size(ob, [(43, 0), (44, (.66, .66, .52)), (47, (1., 1., 1.)), (52, (1.28, 1.28, .74)),
                  (58, (1.46, 1.46, .29)), (66, (1.53, 1.53, .001)), (68, 0)])
    dome = shell(fx, 'Short dark impact dome', 1.04, materials['void'], center)
    move(dome, [(44, (0, 0, .08)), (53, (0, 0, -.10))])
    size(dome, [(43, 0), (44, (.53, .53, .68)), (47, (1.42, 1.42, 1.04)), (51, (1.72, 1.72, .61)), (55, 0)])
    for i in range(2):
        front = fx.disk('Low violet pressure wave', 3.15+i*.13, 1, 1.1, center, (0, 0, .045+i*.015),
                        turbulence=3.4, ridge=.83, width=.17, exponent=1.8)
        size(front, [(43+i, 0), (46+i, .58), (51+i, 1.), (58+i, 1.10), (65+i, 0)])
        fx.fade(front, [(44+i, .90), (48+i, .54), (56+i, .15), (65+i, 0.)])
    flash = fx.disk('Brief contact glow', 1.0, 0, 1.7, center, (0, 0, .07), turbulence=2.7)
    size(flash, [(43, 0), (44, .62), (45, 1), (48, 0)])
    for i in range(6):
        a = tau*i/6
        mist = plane(fx, 'Low astral vapour', rng.uniform(.55, .86), materials['mist'], center, polar(a, .3, .22), fx.face)
        move(mist, [(44, polar(a, .20, .2)), (53, polar(a, 1.35, .20)), (65, polar(a+.12, 2.14, .12))])
        size(mist, [(43, 0), (47, .90), (53, 1.24), (63, .30), (68, 0)])
    for i in range(64):
        a = rng.uniform(0, tau);r = rng.uniform(.45, 2.48);h = rng.uniform(.11, .68)
        ob = fx.line('Impact astral grain', [(-.02, 0, -.025, 0.), (0, 0, 0, 1.), (.025, 0, .045, 0.)],
                     rng.uniform(.003, .009), 1 if i%4 else 3, rng.uniform(1.4, 2.6), center)
        start = 44+rng.randrange(0, 4);end = start+rng.randrange(9, 21)
        move(ob, [(start, polar(a, .27, .09)), (start+5, polar(a, r*.61, h)), (end, polar(a+.10, r, .02))])
        size(ob, [(start-1, 0), (start+1, 1), (end-4, .58), (end, 0)])
    scene['vault_revision'] = REVISION
    scene['vault_timing'] = '24 fps: disappear 1-24; appear 25; contact 44, nearest frame to appear + 0.8 s.'
    scene['vault_reference'] = 'Three pre-slam and four impact screenshots supplied by the user; local teleport descriptors, skeleton envelopes and materials. Native component particle rendering is not client validated.'
