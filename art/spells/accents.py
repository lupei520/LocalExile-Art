# SPDX-License-Identifier: MIT
"""Secondary choreography for variants whose main gestures are shared."""
from math import sin, cos, pi, tau
from loom import Mesh, X, Y, Z, O, UP, V, polar, arc, line
from elements import spark, sparks, bolt, flame, flight, crest, impact, spool


def paint(s):
    count,width,lean = {'x1849':(7,1.1,.48),'x1850':(5,.62,.89),'x1851':(11,.33,1.13)}[s.spec['code']]
    for j in range(count):
        f = 21+j*2
        p = V((2.13+.83*cos(j*2.4),4.41*(j/count-.5),.06))
        m = Mesh()
        for k in range(26):
            a,r = s.rand.uniform(0,tau),s.rand.uniform(.04,1.24)
            m.wash(polar(a,r),.09+.22*(1-r),s.c,2.1,X*lean,Y*width,10)
        if count==7:
            m.star(Z*.13,.83,s.h,3.2,6,.13*j)
        s.add('Pigment · wet splash',m,f,63,p,[(f,.02),(f+4,.74),(60,1.)],noise=True)


def cinders(s):
    for j in range(7):
        a = j*tau/7
        p = polar(a,3.51,.11)
        flame(s,p,29+j*2,62,1.32,.42,polar(a,.54),6)
        sparks(s,p,28+j*2,1.14,23,15,s.h,polar(a,.55))


def skyfall(s):
    for j in range(6):
        v = polar(j*tau/6,2.83,.14)
        bolt(s,v+Z*3.96,v,16+3*j,15,.048,3)
        crest(s,v,23+3*j,1.04,16,style='line')


def chain_storm(s):
    for j in range(7):
        p = V((j-3.,.42*sin(j),.42))
        bolt(s,p+Z*3.09,p,11+4*j,11,.062,4)
        bolt(s,p,p+X+Y*.34,16+4*j,9,.042,3)


def shards(s):
    for i in range(7):
        f = 14+4*i
        side = 1. if i%2 else -1.
        flight(s,lambda t:V((-3.51+6.72*t,side*(.72+sin(t*pi)),.9+side*t)),f,f+14,.131,'needle',jets=3)


def consume(s):
    for i in range(5):
        q = polar(i*tau/5,2.32,.2)
        crest(s,q,8+3*i,.74,19,style='line',reverse=True)
        flight(s,lambda t:q.lerp(Z*.31,t)+UP*sin(pi*t),13+3*i,31+3*i,.173,'dark',s.a,jets=3)


def debris(s):
    m = Mesh()
    for j in range(13):
        v = polar(j*tau/13,.6)
        m.shard(v,v+Z*1.23,.134,s.h,1.24,.54,4)
    for i in range(2):
        m.stroke(arc(Z*(.29+.71*i),.67),s.a,.059,2.68,0)
    s.add('Staves · burst',m,2,34,O,[(2,.01),(10,1.),(25,1.),(34,(2.7,2.7,.15))])
    sparks(s,Z*.63,24,2.91,114,27,s.a,lift=1.28)


def current(s):
    for i in range(11):
        a = polar(i*2.4,2.66,.11)
        b = polar(i*2.4+2.,2.06,.17)
        bolt(s,a,b,17+3*i,14,.044,3,s.a)


def spirits(s):
    for i in range(6):
        d = polar(i*tau/6,3.26,2.21)
        flight(s,lambda t:d*t+Z*sin(pi*t)*.88,20+2*i,39+2*i,.16,'dark',s.a,jets=4)


def pyramid(s):
    for j in range(4):
        p = polar(j*pi/2+pi/4,2.14)
        m = Mesh().shard(O,p,.088,s.c,3.14,.5,4)
        m.stroke(line(p,Z*3),s.h,.043,2.56)
        s.add('Pyramid · compression',m,5+j*2,49,O,[(5,.02),(20,1.),(34,(.14,.14,.96)),(49,.04)],[(5,0),(49,1.68)])
    bolt(s,Z*3,O,31,16,.092,5)


def polarity(s):
    for j in range(2):
        q = X*(2*j-1)*2.76+Z*.78
        spool(s,q,4,30,1.72,s.a if j else s.c,1.41)
        flight(s,lambda t:q.lerp(Z*.37,t)+Y*(1-2*j)*sin(pi*t),19,36,.31,'plasma',s.a if j else s.c,jets=6)
    spark(s,Z*.42,34,1.34)


def pulse(s):
    for j in range(4):
        f = 5+7*j
        q = polar(j*pi/2,2.3)
        sparks(s,q,f,1.24,33,17,s.a,inward=True)
        bolt(s,q,Z*1.88,f+6,17,.052,2)
    crest(s,O,32,3.08,26,s.a,'wild')


def crossing(s):
    for j in range(2):
        d = polar(j*pi/2+pi/4,2.96)
        bolt(s,-d+Z*.3,d+Z*.3,17+7*j,21,.054,5,noise=.038)
        for sign in (-1,1):
            spark(s,d*sign,21+j*7,.76)


def phantom(s):
    for i in range(6):
        p = polar(i*tau/6,2.79)
        q = p+Z*1.31
        m = Mesh().shard(O,Z*1.01,.21,s.h,1.8,.62)
        for k in (-1,1):
            m.shard(Z*.47,Z*.91+X*.31*k,.071,s.a,2.91)
        s.add('Wisp · lifted soul',m,7+2*i,54,[(8,p),(22,q),(41,Z*.89),(54,Z*2.91)])


def coin(s):
    m = Mesh()
    for i in range(3):
        m.stroke(arc(O,1.-.09*i,ax=X,ay=Z),s.h,.054,2.3,0)
    m.shard(-X*.73,X*.73,.54,s.c,2.53,.5,8)
    m.star(O,.73,s.h,4.,5,.21)
    s.add('Coin · tumble',m,7,57,[(7,Z*.18),(21,Z*2.68),(29,Z*2.86),(43,Z*.63),(57,Z*.15)],
          1.,[(7,(0,0,0)),(43,(tau*2,0,.41)),(57,(tau*2+pi/2,0,.47))])


def blades(s):
    for j in range(6):
        p = polar(j*tau/6,2.61,.53)
        m = Mesh().shard(-Z*.62,Z*.95,.151,s.h,2.51,.34)
        s.add('Sixth volley · orbit',m,15+2*j,57,[(14,Z*2.36),(34,p),(48,O)],1.,[(12,(0,0,0)),(46,(0,tau,1.38))])


def leap(s):
    for j in range(3):
        p = polar(j*2.4,1.26,.28)
        flight(s,lambda t:p*(1-t)+X*2.28*t+Z*2.67*sin(t*pi),11+3*j,36+3*j,.231,'crystal',jets=3)
        impact(s,p+X*1.4,34+j*3,.7,'flash',16)


def orbital(s):
    for j in range(3):
        q = polar(j*tau/3,2.46,.36)
        flight(s,lambda t:polar(j*tau/3+t*tau,2.46,1.16+t*.69),10+3*j,44+3*j,.26,'crystal',jets=5)
        crest(s,q,36+2*j,1.11,18,style='wild')


def recall(s):
    for j in range(5):
        p = polar(j*tau/5,3.27,.61)
        flight(s,lambda t:p*(1-t)+UP*(.46+sin(pi*t)),8+4*j,25+4*j,.186,'crystal',jets=4)
        sparks(s,p,11+j,1.69,31,19,s.a,inward=True)


EXTRAS = {
    'x1849':paint,'x1850':paint,'x1851':paint,'g0694':recall,'g0003':cinders,
    'g1062':consume,'x0394':skyfall,'x0427':chain_storm,'x0822':shards,
    'x1912':cinders,'x1671':consume,'x1922':leap,'x0612':debris,'x0817':current,
    'x1255':spirits,'g0583':pyramid,'g0869':polarity,'x0399':pulse,'x0403':skyfall,
    'x1661':crossing,'x1617':orbital,'x1715':pyramid,'x1940':skyfall,'x1913':current,
    'x1803':phantom,'x1150':crossing,'x1839':cinders,'x1818':coin,
    'g0519':blades,'g0688':recall,'g0309':orbital,'g0442':phantom,
    'g0443':spirits,'g0068':consume,'g0523':blades,'g1156':skyfall,'g1159':phantom,
    'g1268':current,'g1272':skyfall,'g1288':spirits,'g1289':consume,'g1290':pulse,
    'g1291':polarity,'g1147':crossing,'g1150':blades,'g0870':phantom,'g0696':pulse,
    'g0088':pulse,'g0530':orbital,'g1115':current,'g0677':chain_storm,
    'g1125':blades,'g0825':blades,'g0826':crossing,'g0836':orbital,'g0730':crossing,
    'g0409':cinders,'g1061':pulse,
}
