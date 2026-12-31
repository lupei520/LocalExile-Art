# SPDX-License-Identifier: MIT
"""Native meshes, layered light, motion and photography for the Spell Atlas.
All animation is stored in the .blend. No handlers, linked assets or drivers.
"""
from math import cos, sin, pi, tau, exp, sqrt, atan2
from random import Random
from pathlib import Path
import sys

import bpy
from mathutils import Vector

V = Vector
X, Y, Z = V((1, 0, 0)), V((0, 1, 0)), V((0, 0, 1))
O = V((0, 0, 0))
EYE = V((0, -.837, .547)).normalized()
UP = EYE.cross(X)
WHITE = V((1, .94, .82))
END = 64
# Core, corona, penumbra, counter-light. Linear radiance, not UI hex values.
INKS = {
    'ember': ((1,.62,.14),(1,.125,.012),(.72,.018,.007),(.26,.57,1)),
    'sun': ((1,.89,.39),(1,.45,.055),(.92,.085,.012),(.09,.77,1)),
    'ice': ((.67,1,1),(.07,.68,1),(.018,.12,.98),(.9,.55,1)),
    'tide': ((.49,1,.92),(.018,.8,.69),(.01,.225,.54),(1,.61,.25)),
    'volt': ((.75,.88,1),(.14,.36,1),(.19,.017,.85),(.18,1,.95)),
    'storm': ((.95,.88,1),(.61,.25,1),(.069,.11,.96),(1,.57,.16)),
    'venom': ((.93,1,.3),(.33,.92,.045),(.005,.39,.19),(.75,.15,.91)),
    'void': ((1,.62,.99),(.73,.066,.94),(.18,.009,.49),(.04,.99,.78)),
    'blood': ((1,.42,.27),(.99,.018,.037),(.44,.004,.056),(1,.74,.31)),
    'bone': ((1,.93,.69),(.66,.64,.46),(.17,.25,.24),(.01,1,.74)),
    'steel': ((.85,.94,1),(.36,.53,.76),(.074,.12,.21),(1,.38,.085)),
    'jade': ((.68,1,.73),(.05,.89,.36),(.008,.32,.27),(1,.87,.27)),
    'aether': ((.95,.83,1),(.43,.37,1),(.12,.065,.49),(1,.27,.64)),
    'sand': ((1,.87,.53),(.92,.39,.11),(.36,.063,.019),(.19,.93,.9)),
    'rose': ((1,.81,.68),(1,.22,.42),(.44,.017,.22),(.33,.79,1)),
    'ghost': ((.7,1,.95),(.07,.95,.88),(.028,.19,.4),(.87,.22,.66)),
    'prism': ((1,.91,.65),(.07,.79,.98),(.26,.06,.78),(1,.18,.042)),
}


def polar(a, r=1, z=0):
    return V((cos(a)*r, sin(a)*r, z))


def unit(v):
    return V(v).normalized()


def clamp(u):
    return max(0., min(1., u))


def ease(u):
    u = clamp(u)
    return u*u*(3-2*u)


def steps(n):
    return (i/n for i in range(n+1))


def line(a, b, n=8):
    return [V(a).lerp(b, t) for t in steps(n)]


def arc(o, r, start=0., span=tau, ax=X, ay=Y, n=72):
    return [V(o)+r*(cos(start+span*t)*ax+sin(start+span*t)*ay) for t in steps(n)]


def orient(d):
    d = unit(d)
    side = d.cross(EYE)
    side = X.copy() if side.length < .001 else side.normalized()
    return side, d.cross(side).normalized()


class Mesh:
    """Small batches of geometry with independent radiance and light absorption."""
    def __init__(self):
        self.v, self.f, self.c = [], [], []

    def point(self, p, rgb, alpha=0.):
        self.v.append(tuple(p))
        self.c.extend((*rgb, alpha))

    def grid(self, offset, rows, cols):
        for i in range(rows-1):
            for j in range(cols-1):
                a = offset+i*cols+j
                self.f.append((a, a+1, a+1+cols, a+cols))

    def stroke(self, path, color, width, power=1., taper=.7, normal=None, flat=False):
        """Swept, edge-softened ribbon. Color, width and power may vary with u."""
        path = list(map(V, path))
        start = len(self.v)
        last = len(path)-1
        old = None
        sides = ((-1,.45),(0,1),(1,.45)) if flat else ((-1,0),(-.26,.65),(0,1),(.26,.65),(1,0))
        for i, p in enumerate(path):
            t = i/last
            tangent = path[min(i+1,last)]-path[max(i-1,0)]
            b = normal if normal is not None else tangent.cross(EYE).normalized()
            if b.length < .0001:
                b = old if old is not None else UP
            if old is not None and old.dot(b) < 0:
                b = -b
            old = b
            w = (width(t) if callable(width) else width)*max(.001,sin(pi*t))**taper
            c = (color(t) if callable(color) else color)*(power(t) if callable(power) else power)
            for x, k in sides:
                self.point(p+b*(w*x), c*k)
        self.grid(start, last+1, len(sides))
        return self

    def wash(self, p, radius, color, power=1., ax=X, ay=UP, n=20, hole=0.):
        p = V(p)
        start = len(self.v)
        knots = ((.001,1.),(.085,.94),(.21,.72),(.37,.42),(.55,.18),(.74,.058),(1.,0.))
        if hole:
            knots = [(hole+(1.-hole)*u, sin(pi*u)**2) for u in steps(8)]
        for r, k in knots:
            for t in steps(n):
                self.point(p+radius*r*(cos(t*tau)*ax+sin(t*tau)*ay), color*(k*power))
        self.grid(start, len(knots), n+1)
        return self

    def star(self, p, r, c, power=1., arms=4, phase=0.):
        p = V(p)
        for i in range(arms):
            a = phase+i*tau/arms
            tip = cos(a)*X+sin(a)*UP
            k = 1 if i%2==0 else .58
            self.stroke(line(p, p+tip*r*k, 5), c, lambda t: r*(.003+.081*(1-t)**3),
                        lambda t: power*(1-t)**1.3, taper=0)
        self.wash(p,r*.44,c,power*.44,n=10)
        return self

    def shard(self, a, b, width, c, power=1., ridge=.33, sides=5, roll=0., absorb=.65):
        """Asymmetric faceted spindle, with true thickness and a highlight edge."""
        a, b = V(a), V(b)
        x, y = orient(b-a)
        o = a.lerp(b, ridge)
        start = len(self.v)
        self.point(a,c*power*.11,absorb)
        self.point(b,c*power*1.53,absorb*.47)
        for j in range(sides):
            u = tau*j/sides+roll
            self.point(o+width*(x*cos(u)+y*sin(u)),c*(power*(.048+.92*max(0,cos(u+.6))**4)),absorb)
            l, r = start+2+j, start+2+(j+1)%sides
            self.f.extend(((start,r,l),(start+1,l,r)))
        return self

    def dust(self, p, d, w, c):
        p, d = V(p), V(d)
        side = d.cross(EYE).normalized()*w
        i = len(self.v)
        for v,k in ((-d,.07),(side,.6),(d,1.),(-side,.6)):
            self.point(p+v,c*k)
        self.f.append((i,i+1,i+2,i+3))
        return self


def linear_keys(data):
    animation = data.animation_data
    if not animation or not animation.action:
        return
    for layer in animation.action.layers:
        for strip in layer.strips:
            bag = strip.channelbag(animation.action_slot)
            if bag:
                for fc in bag.fcurves:
                    for k in fc.keyframe_points:
                        k.interpolation = 'LINEAR'


def keys(obj, path, pairs):
    for frame, val in pairs:
        setattr(obj, path, val)
        obj.keyframe_insert(data_path=path, frame=frame)


def material(name, turbulent=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.surface_render_method = 'BLENDED'
    m.use_transparency_overlap = True
    m.use_transparent_shadow = False
    tree = m.node_tree
    tree.nodes.clear()
    def make(kind, x, y):
        node = tree.nodes.new('ShaderNode'+kind)
        node.location = (x,y)
        return node
    def plug(a, b):
        if isinstance(a,(int,float)):
            b.default_value = a
        else:
            tree.links.new(a,b)
    def calc(op, a, b, x, y):
        n = make('Math',x,y)
        n.operation = op
        plug(a,n.inputs[0]); plug(b,n.inputs[1])
        return n.outputs[0]
    attr = make('VertexColor',-850,210)
    attr.layer_name = 'Radiance'
    info = make('ObjectInfo',-850,-70)
    alpha = info.outputs['Alpha']
    if turbulent:
        tex = make('TexNoise', -850,-370)
        tex.noise_dimensions = '4D'
        tex.inputs['Scale'].default_value = 5.8
        tex.inputs['Detail'].default_value = 4.2
        tex.inputs['Roughness'].default_value = .68
        tex.inputs['Distortion'].default_value = .35
        keys(tex.inputs['W'],'default_value',[(1,0.),(END,1.85)])
        linear_keys(tree)
        cloud = calc('SUBTRACT',tex.outputs['Fac'],.355,-600,-400)
        cloud = calc('MULTIPLY',cloud,6.1,-410,-400)
        cloud = calc('MAXIMUM',cloud,0,-220,-400)
        alpha = calc('MULTIPLY',cloud,alpha,0,-310)
    fade = calc('MULTIPLY',attr.outputs['Alpha'],info.outputs['Alpha'],-490,-110)
    transmit = calc('SUBTRACT',1.,fade,-270,-110)
    emission = make('Emission',225,270)
    plug(attr.outputs['Color'],emission.inputs['Color'])
    plug(alpha,emission.inputs['Strength'])
    transparent = make('BsdfTransparent',225,-40)
    plug(transmit,transparent.inputs[0])
    add = make('AddShader',450,120)
    plug(emission.outputs[0],add.inputs[0]); plug(transparent.outputs[0],add.inputs[1])
    plug(add.outputs[0], make('OutputMaterial',665,120).inputs['Surface'])
    return m


def setup(scene, width):
    scene.frame_start, scene.frame_end, scene.render.fps = 1, END, 24
    scene.unit_settings.system = 'METRIC'
    r = scene.render
    r.engine = 'BLENDER_EEVEE'
    r.resolution_x, r.resolution_y, r.resolution_percentage = 1280,720,100
    scene.eevee.taa_render_samples = 12
    r.image_settings.file_format = 'PNG'
    r.image_settings.color_mode = 'RGB'
    r.image_settings.compression = 24
    r.filepath = '//frames/shot-'
    r.use_compositing = True
    scene.view_settings.view_transform = 'AgX'
    try:
        scene.view_settings.look = 'AgX - Medium High Contrast'
    except TypeError:
        pass
    world = bpy.data.worlds.new('Obsidian · dark blue cyclorama')
    world.use_nodes = True
    next(n for n in world.node_tree.nodes if n.type=='BACKGROUND').inputs[0].default_value = (.004,.008,.019,1)
    scene.world = world
    lens = bpy.data.cameras.new('Orthographic · ground plane XY')
    lens.type = 'ORTHO'
    lens.ortho_scale = width
    cam = bpy.data.objects.new('Atlas · presentation',lens)
    scene.collection.objects.link(cam)
    cam.location = EYE*23+Z*.85
    cam.rotation_euler = (-EYE).to_track_quat('-Z','Y').to_euler()
    scene.camera = cam
    tree = bpy.data.node_groups.new('Diffusion · near and far', 'CompositorNodeTree')
    scene.compositing_node_group = tree
    tree.interface.new_socket(name='Image',in_out='OUTPUT',socket_type='NodeSocketColor')
    previous = tree.nodes.new('CompositorNodeRLayers')
    for i,(size, power, cutoff) in enumerate([(.23,.52,.83),(.55,.29,1.35)]):
        glare = tree.nodes.new('CompositorNodeGlare')
        glare.location = (250*(i+1),0)
        for prop,val in [('Type','Fog Glow'),('Quality','High'),('Threshold',cutoff),('Size',size),('Strength',power)]:
            glare.inputs[prop].default_value = val
        tree.links.new(previous.outputs['Image'],glare.inputs['Image'])
        previous = glare
    out = tree.nodes.new('NodeGroupOutput')
    out.location = (775,0)
    tree.links.new(previous.outputs['Image'],out.inputs['Image'])
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type=='VIEW_3D':
                space = area.spaces.active
                space.overlay.show_overlays = False
                space.region_3d.view_perspective = 'CAMERA'
                space.shading.color_type = 'MATERIAL'
                space.shading.light = 'FLAT'
                space.shading.background_type = 'WORLD'
    world.color = (.004,.008,.019)


class Stage:
    def __init__(self, scene, spec, energy=1.):
        self.scene, self.spec, self.energy = scene, spec, energy
        self.rand = Random(spec['seed'])
        self.h, self.c, self.d, self.a = (V(k) for k in INKS[spec['ink']])
        self.mode = spec['gesture']
        self.groups = {}
        self.mats = [material('01 · luminous enamel'),material('02 · flowing plasma',True)]
        setup(scene,spec.get('width',12.4))
        self.section('01 · Cast')

    def section(self,name):
        if name not in self.groups:
            self.groups[name] = bpy.data.collections.new(name)
            self.scene.collection.children.link(self.groups[name])
        self.collection = self.groups[name]

    def add(self,name,m,start,end,p=O,scale=1.,rot=0.,fade=None,noise=False,parent=None):
        if not m.v or end <= start:
            raise ValueError((name, start, end))
        data = bpy.data.meshes.new(name)
        data.from_pydata(m.v, [], m.f)
        attr = data.color_attributes.new(name='Radiance', type='FLOAT_COLOR', domain='POINT')
        attr.data.foreach_set('color',m.c)
        data.color_attributes.active_color = attr
        data.update()
        obj = bpy.data.objects.new(name,data)
        self.collection.objects.link(obj)
        data.materials.append(self.mats[int(noise)])
        obj.parent = parent
        def as3(k, spin=False):
            if isinstance(k,(float,int)):
                return (0,0,k) if spin else (k,k,k)
            return k
        def tracks(prop, v):
            if isinstance(v,list):
                keys(obj,prop,[(t,as3(w,prop=='rotation_euler')) for t,w in v])
            else:
                setattr(obj,prop,as3(v,prop=='rotation_euler'))
        tracks('location',p)
        tracks('scale',scale)
        tracks('rotation_euler',rot)
        if fade is None:
            fade = [(start+min(3,(end-start)*.25),1.),(end-min(7,(end-start)*.35),1.)]
        # Object alpha controls both emitted radiance and absorption.
        tone = V(max(zip(*[iter(m.c)]*4),key=lambda k:sum(k[:3]))[:3])
        tone /= max(.1,max(tone))
        end = min(end, END)
        if start >= end-1:
            raise ValueError(f'No space left on timeline for {name} at {start}')
        envelope = [(t,v) for t,v in fade if start < t < end]
        if not envelope:
            envelope = [((start+end)/2,1.)]
        keys(obj,'color',[(t,(*tone,clamp(v))) for t,v in [(start,0),*envelope,(end,0)]])
        # Hide at handles, including in Solid view.
        for f,hidden in ((start,True),(start+1,False),(end,True)):
            obj.hide_render = hidden
            obj.keyframe_insert(data_path='hide_render',frame=f)
            obj.hide_viewport = hidden
            obj.keyframe_insert(data_path='hide_viewport',frame=f)
        linear_keys(obj)
        return obj

    def morph(self,name,fn,start,end,stride=3,**options):
        times = list(range(start,end,stride))+[end]
        m = fn(start)
        ob = self.add(name,m,start,end,**options)
        ob.shape_key_add(name='Basis')
        for i,t in enumerate(times[1:],1):
            key = ob.shape_key_add(name=f'Pose {t:02d}',from_mix=False)
            pose = fn(t)
            if len(pose.v)!=len(m.v):
                raise ValueError(f'{name} changed topology at frame {t}')
            key.data.foreach_set('co',[x for v in pose.v for x in v])
            keys(key,'value',[(times[i-1],0.),(t,1.)]+([(times[i+1],0.)] if i+1<len(times) else []))
        linear_keys(ob.data.shape_keys)
        return ob

    def finish(self):
        for mat in self.mats:
            # One editable intensity control per shared material.
            tree = mat.node_tree
            for attr in tree.nodes:
                if attr.type=='EMISSION':
                    link = attr.inputs['Strength'].links[0]
                    source = link.from_socket
                    tree.links.remove(link)
                    k = tree.nodes.new('ShaderNodeMath')
                    k.operation = 'MULTIPLY'
                    k.location = (20,140)
                    k.label = 'Energy · global gain'
                    k.inputs[1].default_value = self.energy
                    tree.links.new(source,k.inputs[0])
                    tree.links.new(k.outputs[0],attr.inputs['Strength'])
                    break
        self.scene.frame_set(self.spec['coverFrame'])
