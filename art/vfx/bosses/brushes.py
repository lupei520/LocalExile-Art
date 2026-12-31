"""Procedural stage, shaders and editable geometry for the boss VFX studies.

Lengths are metres. Local X is the forward axis of a beam, local Z the
normal of a disk. All trajectories are baked as ordinary Blender keys.
"""
from math import cos, sin, tau, pi, radians, sqrt, atan2
import random

import bpy
from mathutils import Vector

from common import camera, curve, glow, keys

# Linear colours. The order is core, edge, body, scattered light, dark fringe.
DAY = ((1, .87, .48), (1, .41, .052), (1, .145, .014), (.26, .61, 1), (.077, .036, .21))
NIGHT = ((.70, .97, 1), (.08, .54, 1), (.115, .088, 1), (.67, .27, 1), (.027, .013, .14))
ASH = ((1, .69, .32), (1, .105, .012), (.87, .006, .022), (1, .027, .12), (.18, .002, .016))
ZERO = (0., 0., 0.)


def polar(angle, radius, z=0):
    return Vector((cos(angle)*radius, sin(angle)*radius, z))


def size(obj, pairs):
    keys(obj, 'scale', [(f, (v,)*3 if isinstance(v, (float, int)) else v) for f, v in pairs])
    return obj


def move(obj, pairs):
    keys(obj, 'location', pairs)
    return obj


def spin(obj, start, end, turns, axis=2):
    a = list(obj.rotation_euler)
    b = a.copy()
    b[axis] += tau*turns
    keys(obj, 'rotation_euler', [(start, a), (end, b)])
    return obj


def life(obj, start, peak, hold, end, value=1):
    # Scale to actual zero. A black emission surface could occlude later effects.
    return size(obj, sorted({start: 0, peak: value, hold: value, end: 0}.items()))


class Shader:
    """Small shader builder. Keep socket labels and columns legible in the editor."""

    def __init__(self, name, base):
        self.mat = bpy.data.materials.new(name)
        self.mat.diffuse_color = (*base, 1)
        self.mat.use_nodes = True
        self.tree = self.mat.node_tree
        self.tree.nodes.clear()
        self.columns = {}

    def node(self, kind, column, label=''):
        n = self.tree.nodes.new('ShaderNode' + kind)
        n.location = (column*250, self.columns.get(column, 0))
        self.columns[column] = n.location.y - (510 if kind.startswith('Tex') else 265)
        n.label = label
        return n

    def feed(self, n, *args):
        for socket, v in zip(n.inputs, args):
            if isinstance(v, bpy.types.NodeSocket):
                self.tree.links.new(v, socket)
            elif v is not None:
                socket.default_value = v
        return n.outputs[0] if n.outputs else None

    def calc(self, op, a, b, column):
        n = self.node('Math', column)
        n.operation = op
        return self.feed(n, a, b)

    def ramp(self, val, stops, column, label='Colour'):
        n = self.node('ValToRGB', column, label)
        ramp = n.color_ramp
        ramp.elements.remove(ramp.elements[1])
        for i, (position, color) in enumerate(stops):
            pt = ramp.elements.new(position) if i else ramp.elements[0]
            pt.position = position
            pt.color = (*color, 1)
        return self.feed(n, val)

    def noise(self, vector, freq, column, rate=0, detail=4, warp=.27):
        n = self.node('TexNoise', column, 'Surface flow')
        n.inputs['Scale'].default_value = freq
        n.inputs['Detail'].default_value = detail
        n.inputs['Roughness'].default_value = .62
        n.inputs['Distortion'].default_value = warp
        if rate:
            n.noise_dimensions = '4D'
            keys(n.inputs['W'], 'default_value', [(1, .17), (145, .17 + rate*6)])
        return self.feed(n, vector)

    def finish(self, color, strength, column, additive=False):
        emit = self.node('Emission', column, 'Radiance')
        out = self.feed(emit, color, strength)
        if additive:
            self.mat.surface_render_method = 'BLENDED'
            self.mat.use_transparency_overlap = True
            clear = self.node('BsdfTransparent', column)
            out = self.feed(self.node('AddShader', column + 1), clear.outputs[0], out)
        self.feed(self.node('OutputMaterial', column + 2), out)
        return self.mat


def ground_material(name, warm):
    """Unlit, removable slate for measuring the footprint of a ground effect."""
    s = Shader(name, (.02, .026, .05))
    xy = s.node('TexCoord', -5).outputs['Object']
    broad = s.noise(xy, .53, -4, detail=6, warp=.44)
    grit = s.noise(xy, 22, -4, detail=2, warp=.12)
    base = s.calc('ADD', broad, s.calc('MULTIPLY', grit, .22, -3), -2)
    colors = ((.005, .003, .009), (.019, .014, .022), (.048, .031, .036)) if warm else (
        (.002, .004, .012), (.009, .018, .043), (.024, .05, .078))
    slate = s.ramp(base, zip((.40, .63, .81), colors), -1, 'Slate')
    radial = s.node('VectorMath', -3)
    radial.operation = 'LENGTH'
    s.feed(radial, xy)
    falloff = s.feed(s.node('MapRange', -1), radial.outputs['Value'], 1., 7.8, 1., .12)
    return s.finish(slate, falloff, 0)


class Studio:
    def __init__(self, scene, seed, energy, prefix, palette=DAY, span=11, tilt=42, focus=.55):
        self.scene, self.rng, self.energy, self.prefix = scene, random.Random(seed), energy, prefix
        self.p = palette
        self.cache = {}
        self.end = scene.frame_end
        self.tilt = radians(tilt)
        self.view = Vector((0, -cos(self.tilt), sin(self.tilt)))
        self.up = Vector((0, sin(self.tilt), cos(self.tilt)))
        self.face = (pi/2-self.tilt, 0, 0)
        center = Vector((0, 0, focus))
        camera(scene, center + self.view*18, center, span)
        scene.eevee.taa_render_samples = 12
        scene.render.dither_intensity = .35
        scene.render.fps = 24
        scene.view_settings.exposure = -.3
        glare = next(n for n in scene.compositing_node_group.nodes if n.type == 'GLARE')
        glare.inputs['Strength'].default_value = .80
        glare.inputs['Size'].default_value = .52
        glare.inputs['Threshold'].default_value = .68
        self.layer('00 • Preview ground  |  hide to isolate')
        mat = ground_material(prefix + ' • Obsidian', palette == ASH)
        # Push the preview plane back along the orthographic view. It must not
        # cut hard lines through transparent effects that straddle z = 0.
        self.mesh('Slate', [(-24, -24, 0), (24, -24, 0), (24, 24, 0), (-24, 24, 0)],
                  [(0, 1, 2, 3)], mat, -self.view*8)
        self.layer('01 • Origin')

    def layer(self, name):
        self.collection = bpy.data.collections.new(self.prefix + '  ' + name)
        self.scene.collection.children.link(self.collection)

    def obj(self, name, data, at=ZERO, parent=None, rot=ZERO):
        ob = bpy.data.objects.new(self.prefix + ' · ' + name, data)
        self.collection.objects.link(ob)
        ob.parent, ob.location, ob.rotation_euler = parent, at, rot
        return ob

    def group(self, name, at=ZERO, parent=None, rot=ZERO):
        ob = self.obj(name, None, at, parent, rot)
        ob.empty_display_size = .20
        return ob

    def mesh(self, name, verts, faces, mat, at=ZERO, parent=None, rot=ZERO, mask=None):
        data = bpy.data.meshes.new(self.prefix + ' · ' + name)
        data.from_pydata(verts, [], faces)
        if mask is not None:
            attrib = data.attributes.new('Falloff', 'FLOAT', 'POINT')
            attrib.data.foreach_set('value', mask)
        data.materials.append(mat)
        data.update()
        return self.obj(name, data, at, parent, rot)

    def solid(self, index, power):
        key = ('Light', index, power)
        if key not in self.cache:
            self.cache[key] = glow(f'{self.prefix} · Light {index} · {power}', self.color(index), power*self.energy)
        return self.cache[key]

    def color(self, index):
        return self.p[index] if isinstance(index, int) else index

    def fade(self, ob, pairs):
        """Key radiance on a private copy of an additive material."""
        mat = ob.data.materials[0].copy()
        ob.data.materials[0] = mat
        emit = next(n for n in mat.node_tree.nodes if n.type == 'EMISSION')
        gain = emit.inputs['Strength'].links[0].from_node.inputs[1]
        base = gain.default_value
        keys(gain, 'default_value', [(f, base*v) for f, v in pairs])
        return ob

    def gas(self, index, power, turbulence=0):
        """Additive mesh with feathered vertex weights and animated fractal density."""
        key = ('Mist', index, power, turbulence)
        if key in self.cache:
            return self.cache[key]
        color = self.color(index)
        s = Shader(f'{self.prefix} · Flow {index} · {power}', color)
        a = s.node('Attribute', -2, 'Paintable edge mask')
        a.attribute_name = 'Falloff'
        val = a.outputs['Factor']
        if turbulence:
            xyz = s.node('TexCoord', -5).outputs['Object']
            noise = s.noise(xyz, turbulence, -4, .81, warp=.42)
            clouds = s.feed(s.node('MapRange', -3, 'Turbulence'), noise, .36, .675, 0., 1.55)
            val = s.calc('MULTIPLY', val, s.calc('POWER', clouds, 2.22, -2), -1)
        strength = s.calc('MULTIPLY', val, power*self.energy, 0)
        self.cache[key] = s.finish((*color, 1), strength, 1, True)
        return self.cache[key]

    def stone(self, index=1, power=1, freq=3, rim=1., molten=False):
        """Luminous, depth-tested sphere or fractured basalt. No image textures."""
        key = ('Ore', index, power, freq, rim, molten)
        if key in self.cache:
            return self.cache[key]
        color = self.color(index)
        s = Shader(f'{self.prefix} · Mineral {index} · {power}', color)
        xyz = s.node('TexCoord', -6).outputs['Generated']
        n = s.noise(xyz, freq, -5, .36 if not molten else 0, detail=5, warp=.62)
        facing = s.node('LayerWeight', -5).outputs['Facing']
        edge = s.calc('POWER', facing, 2.4, -4)
        if molten:
            cell = s.node('TexVoronoi', -5)
            cell.feature = 'DISTANCE_TO_EDGE'
            cell.inputs['Scale'].default_value = freq
            seam = s.feed(cell, xyz)
            cracks = s.feed(s.node('MapRange', -4), seam, .003, .055, .64, 0.)
            n = s.calc('ADD', s.calc('MULTIPLY', n, .76, -3), cracks, -2)
        val = s.calc('ADD', n, s.calc('MULTIPLY', edge, rim, -2), -1)
        stops = [(.25, (.0006, .0002, .001)), (.46, (.005, .003, .008)),
                 (.56, tuple(c*.044 for c in color)), (.68, tuple(c*.37 for c in color)),
                 (.82, color), (.97, self.p[0])]
        result = s.ramp(val, stops, 0, 'Surface to rim')
        self.cache[key] = s.finish(result, self.energy*power, 1)
        return self.cache[key]

    def line(self, name, pts, width, index, power, parent=None, at=ZERO, rot=ZERO, cyclic=False):
        ob = curve(self.prefix + ' · ' + name, pts, width, self.solid(index, power), cyclic)
        self.scene.collection.objects.unlink(ob)
        self.collection.objects.link(ob)
        ob.parent, ob.location, ob.rotation_euler = parent, at, rot
        return ob

    def arc(self, name, radius, width, index, power, parent=None, at=ZERO, rot=ZERO,
            a=0., span=tau, wave=0., lift=0., count=96):
        pts = []
        closed = abs(abs(span)-tau) < .00001 and not lift
        for i in range(count + int(not closed)):
            u = i/count
            t = a + span*u
            v = polar(t, radius + wave*(sin(3*t+a)+.55*sin(7*t)), wave*sin(4*t)+lift*u)
            pts.append((*v, 1. if closed else max(0, sin(pi*u))**.64))
        return self.line(name, pts, width, index, power, parent, at, rot, closed)

    def disk(self, name, radius, index, power, parent=None, at=ZERO, rot=ZERO, turbulence=0,
             ridge=0., width=1., exponent=2.7, steps=18, count=64):
        verts, faces, mask = [], [], []
        rx, ry = (radius, radius) if isinstance(radius, (int, float)) else radius
        for i in range(steps+1):
            u = i/steps
            w = max(0, 1-abs(u-ridge)/width)**exponent
            for j in range(count):
                a = tau*j/count
                verts.append((rx*u*cos(a), ry*u*sin(a), 0.))
                mask.append(w)
                if i:
                    b = (i-1)*count
                    l, r = b+j, b+(j+1)%count
                    faces.append((l, l+count, r+count, r))
        return self.mesh(name, verts, faces, self.gas(index, power, turbulence), at, parent, rot, mask)

    def ball(self, name, radius, material, parent=None, at=ZERO, rough=0, segments=40):
        verts, faces = [(0, 0, -radius)], []
        rows = segments//2
        for j in range(1, rows):
            t = pi*(j/rows-.5)
            for i in range(segments):
                p = polar(tau*i/segments, cos(t), sin(t))
                verts.append(p*radius*(1 + self.rng.uniform(-rough, rough)))
        top = len(verts)
        verts.append((0, 0, radius))
        for i in range(segments):
            a, b = 1+i, 1+(i+1)%segments
            faces.append((0, b, a))
            for j in range(rows-2):
                faces.append((a, b, b+segments, a+segments))
                a += segments
                b += segments
            faces.append((a, b, top))
        ob = self.mesh(name, verts, faces, material, at, parent)
        if not rough:
            ob.data.polygons.foreach_set('use_smooth', [True]*len(faces))
        return ob

    def band(self, name, path, axis, width, index, power, parent=None, at=ZERO, rot=ZERO,
             turbulence=0, count=96, taper=.7, cuts=8):
        """Editable ruled surface. path(u), axis(u), width(u) use normalized arc time."""
        verts, faces, mask = [], [], []
        for i in range(count+1):
            u = i/count
            center = Vector(path(u))
            across = Vector(axis(u) if callable(axis) else axis)
            across *= width(u) if callable(width) else width
            strength = max(0, sin(pi*u))**taper
            for j in range(cuts+1):
                v = 2*j/cuts-1
                verts.append(center + v*across)
                mask.append((1-abs(v))**1.65*strength)
                if i and j:
                    k = len(verts)-1
                    faces.append((k-cuts-2, k-cuts-1, k, k-1))
        return self.mesh(name, verts, faces, self.gas(index, power, turbulence), at, parent, rot, mask)
