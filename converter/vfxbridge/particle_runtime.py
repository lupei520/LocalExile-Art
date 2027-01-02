"""Deterministic offline PET sampling with explicit source clocks and birth poses.

The output is a local preview simulation. Random distribution, emitter shape
conventions, screen distortion and the client's sorting are not pixel validated.
"""
from __future__ import annotations

import math
import random
from bisect import bisect_right

from .particle_sources import curve


def add(a,b):return tuple(x+y for x,y in zip(a,b))
def sub(a,b):return tuple(x-y for x,y in zip(a,b))
def mul(a,s):return tuple(x*s for x in a)
def norm(a):
    length=math.sqrt(sum(x*x for x in a))
    return mul(a,1/length) if length>1e-10 else (1.,0.,0.)
def point(matrix,p=(0.,0.,0.)):
    return tuple(sum(matrix[i][j]*p[j] for j in range(3))+matrix[i][3] for i in range(3))
def direction(matrix,p):return sub(point(matrix,p),point(matrix))


def scalar(emitter,key,default=0.):
    tokens=emitter['fields'].get(key)
    if tokens and len(tokens)>1 and emitter['version']>=2:
        return at(curve(emitter,key),0.,(default,))[0]
    return float(tokens[0]) if tokens else default


def preview_end(seconds, fps, playback, emitters):
    """Only extend a continuously running loop whose PETs are all infinite."""
    if seconds is None:return None
    if type(seconds) not in (int,float) or not math.isfinite(seconds) or not 0<seconds<=60:
        raise ValueError('Preview seconds must be finite and within (0, 60]')
    if playback!='loop':raise ValueError('Explicit preview duration requires a loop action')
    if not emitters or any(not scalar(e,'is_infinite') for e in emitters):
        raise ValueError('Explicit preview duration requires only infinite PET emitters; repeated finite events are not implemented')
    frame=round(seconds*fps)
    if frame<1:raise ValueError('Preview duration is shorter than one frame')
    return frame


def atlas_dimensions(emitter):
    """Keep both PET atlas dimensions; missing Y retains the legacy square fallback."""
    columns=scalar(emitter,'number_of_frames',1.)
    rows=scalar(emitter,'number_of_frames_y',columns)
    dimensions=[]
    for key,count in (('number_of_frames',columns),('number_of_frames_y',rows)):
        if not math.isfinite(count) or count<1 or count!=int(count):
            raise ValueError(f'Invalid PET atlas dimension {key}: {count!r}')
        dimensions.append(int(count))
    return tuple(dimensions)


def at(rows,t,default=(0.,)):
    if not rows:return default
    if t<=rows[0][0]:return tuple(rows[0][1])
    for a,b in zip(rows,rows[1:]):
        if t<=b[0]:
            if a[2] in ('Step','Constant'):return tuple(a[1])
            alpha=(t-a[0])/(b[0]-a[0]) if b[0]>a[0] else 1.
            return tuple(x+(y-x)*alpha for x,y in zip(a[1],b[1]))
    return tuple(rows[-1][1])


def integral(rows,t):
    if t<=0 or not rows:return 0.
    points=sorted({0.,t,*[max(0.,min(t,row[0])) for row in rows]})
    total=0.
    for a,b in zip(points,points[1:]):
        left=at(rows,a)[0];right=at(rows,b-1e-10)[0]
        total+=(left+right)*.5*(b-a)
    return total


def births(emitter,last):
    start=emitter['event']['time'];duration=scalar(emitter,'emitter_duration',1.)
    if last<start:return []
    end=last if scalar(emitter,'is_infinite') else min(last,start+max(0.,duration))
    rate=curve(emitter,'particles_per_second')
    if duration<=0:return [start] if at(rate,0)[0]>0 else []
    times=sorted({start,end,*[start+row[0]*duration for row in rate if start<start+row[0]*duration<end]})
    result=[start] if at(rate,0)[0]>0 else []
    accumulated=0.;target=1.
    for a,b in zip(times,times[1:]):
        p0=max(0.,at(rate,(a-start)/duration)[0]);p1=max(0.,at(rate,(b-start)/duration-1e-10)[0])
        area=(p0+p1)*.5*(b-a);slope=(p1-p0)/(b-a) if b>a else 0.
        while accumulated+area>=target-1e-10:
            wanted=target-accumulated
            if abs(slope)<1e-12:delta=wanted/p0 if p0>0 else b-a
            else:
                discriminant=max(0.,p0*p0+2*slope*wanted)
                denom=p0+math.sqrt(discriminant)
                delta=2*wanted/denom if denom else b-a
            birth=min(b,max(a,a+delta))
            if not result or abs(birth-result[-1])>1e-9:result.append(birth)
            if len(result)>20000:raise ValueError('Particle bake exceeds 20000 births per emitter')
            target+=1.
        accumulated+=area
    return result


def sample(emitter,time,pose_at,*,seed=0,birth_clock=None):
    """pose_at(seconds) returns name -> native 4x4 bone matrix; no axis guessing."""
    output=[];fields=emitter['fields']
    curves={key:curve(emitter,key) for key in ('scale','stretch','velocity_along','velocity_up','up_acceleration_graph','rotation_speed','opacity','colour')}
    duration=scalar(emitter,'particle_duration',1.)
    max_life=max(1e-4,duration+abs(scalar(emitter,'particle_duration_variance')))
    atlas=atlas_dimensions(emitter)
    bones=emitter['event']['bones']
    clock=births(emitter,time) if birth_clock is None else birth_clock
    first=bisect_right(clock,time-max_life)
    last=bisect_right(clock,time)
    for slot in range(first,last):
        birth=clock[slot]
        rng=random.Random((seed*0x9E3779B1+emitter['event_index']*0x85EBCA77+emitter['index']*0x27D4EB2F+slot*7919)&0xffffffff)
        uniform=lambda key:rng.uniform(-scalar(emitter,key),scalar(emitter,key))
        life=max(1e-4,duration+uniform('particle_duration_variance'))
        age=time-birth
        if not 0<=age<life:continue
        t=age/life
        birth_pose=pose_at(birth);current_pose=pose_at(time)
        selected=[name for name in bones if name in birth_pose]
        if bones and len(selected)!=len(bones):raise ValueError('PET references a missing attachment bone')
        if not selected:selected=[next(iter(birth_pose))]
        anchor=selected[0];matrix=birth_pose[anchor]
        origin=point(matrix);axis=norm(direction(matrix,(1.,0.,0.)))
        if emitter['type']=='LineEmitter' and len(selected)>1:
            other=point(birth_pose[selected[1]]);axis=norm(sub(other,origin));origin=add(origin,mul(sub(other,origin),rng.random()))
        elif emitter['type']=='AxisAlignedBoxEmitter' and len(selected)>1:
            points=[point(birth_pose[n]) for n in selected]
            origin=tuple(rng.uniform(min(p[i] for p in points),max(p[i] for p in points)) for i in range(3))
        elif emitter['type'] in ('CylinderEmitter','SphereEmitter') and len(selected)>1:
            radius=math.sqrt(sum(x*x for x in sub(point(birth_pose[selected[1]]),origin)))
            angle=rng.uniform(0.,math.tau)
            if emitter['type']=='SphereEmitter':
                height=rng.uniform(-1.,1.);extent=radius*rng.random()**(1/3)
                offset=(math.sqrt(1-height*height)*math.cos(angle)*extent,math.sqrt(1-height*height)*math.sin(angle)*extent,height*extent)
            else:
                extent=math.sqrt(rng.random())*radius;offset=(math.cos(angle)*extent,math.sin(angle)*extent,0.)
            origin=add(origin,direction(matrix,offset))
        elif emitter['type'] not in ('PointEmitter','CylinderEmitter','SphereEmitter','LineEmitter'):
            raise ValueError('Unsupported emitter shape '+emitter['type'])
        scatter=scalar(emitter,'scatter_cone_size')
        if scatter:
            tangent=norm((axis[1],-axis[0],0.)) if abs(axis[2])<.9 else (1.,0.,0.)
            bitangent=(axis[1]*tangent[2]-axis[2]*tangent[1],axis[2]*tangent[0]-axis[0]*tangent[2],axis[0]*tangent[1]-axis[1]*tangent[0])
            cosine=rng.uniform(math.cos(min(math.pi,scatter)),1.);angle=rng.uniform(0.,math.tau);radius=math.sqrt(max(0.,1-cosine*cosine))
            axis=norm(add(mul(axis,cosine),add(mul(tangent,radius*math.cos(angle)),mul(bitangent,radius*math.sin(angle)))))
        speed_offset=uniform('velocity_along_variance');up_offset=uniform('velocity_up_variance')
        scale=max(0.,at(curves['scale'],t)[0]+uniform('scale_variance'))
        emit_scale=fields.get('emit_scale')
        scale*=scalar(emitter,'emit_scale',1.) if not emit_scale or len(emit_scale)==1 else at(curve(emitter,'emit_scale'),min(1.,max(0.,(birth-emitter['event']['time'])/max(1e-9,scalar(emitter,'emitter_duration',1.)))))[0]
        stretch=max(0.,at(curves['stretch'],t,(1.,))[0]+uniform('stretch_variance'))
        rotation=life*integral(curves['rotation_speed'],t)+uniform('rotation_speed_variance')*age
        if scalar(emitter,'rotation_direction'):rotation=-rotation
        along=life*integral(curves['velocity_along'],t)+speed_offset*age
        up=life*integral(curves['velocity_up'],t)+up_offset*age
        gravity=at(curves['up_acceleration_graph'],t)[0]
        up+=.5*gravity*age*age
        location=add(origin,add(mul(axis,along),mul((0.,0.,-1.),up)))
        locked=bool(scalar(emitter,'is_locked_to_bone'))
        if locked:
            # Transform a born point through current * inverse(birth) to keep
            # source anchoring, while freely moving particles retain birth pose.
            from mathutils import Matrix,Vector
            delta=Matrix(current_pose[anchor])@Matrix(matrix).inverted_safe()
            location=tuple(delta@Vector(location))
        color=at(curves['colour'],t,(1.,1.,1.,1.));opacity=at(curves['opacity'],t,(1.,))[0]
        frame_rate=scalar(emitter,'anim_speed',1.)
        total=atlas[0]*atlas[1]
        frame_index=int(max(0.,age*frame_rate*total))
        frame_index=min(total-1,frame_index) if scalar(emitter,'anim_play_once') else frame_index%total
        output.append(dict(key=(emitter['event_index'],emitter['index'],slot),emitter=emitter,slot=slot,birth=birth,
                           location=location,scale=scale,stretch=stretch,rotation=rotation,
                           color=(*color[:3],max(0.,opacity*(color[3] if len(color)>3 else 1.))),
                           frame_index=frame_index,atlas=atlas,
                           velocity=mul(axis,at(curves['velocity_along'],t)[0]+speed_offset),
                           flip=(bool(scalar(emitter,'random_flip_x') and rng.random()<.5),bool(scalar(emitter,'random_flip_y') and rng.random()<.5)),
                           matrix=current_pose[anchor] if locked else matrix))
    return output
