"""reTerminal desktop stand C / units mm / CadQuery 2.7 and numpy.
Run python stand.py. Pick one bridge according to your actual ribbon.
Print two identical feet with the large undrilled side on the bed.
X right, Y up, Z back from the rear case face in the assembly.
"""
import cadquery as q
import numpy as np
import math, pathlib, sys, json
from route import LOC, full, length, inside
ROOT=pathlib.Path(__file__).resolve().parent
OUT=ROOT/'kit'
OUT.mkdir(exist_ok=True)
PILOT=2.08   # tune on coupon for M2.5 thread-forming screw
BASE=3.2
M4=[(x,y) for x in [-61,61] for y in [37,-37]]+[(-40.864,-5.4),(40.864,-5.4)]
Y=-3.5
def pcblocs(L):return [(x,y) for x in (L-61.5,L-3.5) for y in (8.,-15.)]
def cyl(x,y,z,r,h):
    return q.Workplane('XY',origin=(x,y,z)).circle(r).extrude(h)
def cube(x,y,z,w,h,d,rad=0):
    a=q.Workplane('XY',origin=(x,y,z)).box(w,h,d,centered=(True,True,False))
    if rad>0:a=a.edges('|Z').fillet(rad)
    return a
def cone(x,y,z,r1,r2,h): return q.Workplane('XY').add(q.Solid.makeCone(r1,r2,h,(x,y,z)))
def rounded(points,h=BASE,z=0):
    # Tangent-arc polygon. Each vertex specifies a desired radius. Reduce it
    # locally if the two tangent setbacks exceed the length of an edge.
    P=np.array([p[:2] for p in points],float)
    def unit(v):return v/np.linalg.norm(v,axis=1)[:,None]
    u=unit(np.roll(P,1,0)-P); v=unit(np.roll(P,-1,0)-P)
    ang=np.arccos(np.clip((u*v).sum(1),-1,1))/2
    r=np.array([p[2] for p in points],float)
    t=r/np.tan(ang)
    d=np.linalg.norm(np.roll(P,-1,0)-P,axis=1)
    m=np.minimum(1,(d-.12)/(t+np.roll(t,-1)))
    t*=np.minimum(m,np.roll(m,1))
    r=t*np.tan(ang)
    mid=P+unit(u+v)*(r*(1/np.sin(ang)-1))[:,None]
    A=P+u*t[:,None]; B=P+v*t[:,None]
    w=q.Workplane('XY',origin=(0,0,z)).moveTo(*B[-1])
    for a,b,c in zip(A,mid,B):w=w.lineTo(*a).threePointArc(tuple(b),tuple(c))
    return w.close().extrude(h)
def m4holes(f):
    for x,y in M4:
        f=f.cut(cyl(x,y,-.2,2.34,BASE+.4))
        f=f.cut(cone(x,y,BASE-.38,2.34,2.72,.38))
    return f
def save(f,name):
    a=f.val()
    assert a.isValid() and len(a.Solids())==1, name
    b=a.BoundingBox()
    print(name,'envelope',*(round(v,3) for v in (b.xlen,b.ylen,b.zlen)),'vol cc',round(a.Volume()/1e3,3),flush=True)
    q.exporters.export(a,str(OUT/(name+'.step')))
    a.exportStl(str(OUT/(name+'.stl')),tolerance=.018,angularTolerance=.105,relative=False)
# Both lower lands use 2 transverse nut pockets. Side of feet prints at Z=0.
ANGLE=63.
LEVEL=55.5
C=math.cos(math.radians(ANGLE)); S=math.sin(math.radians(ANGLE))
LEG=43.0
W=16.0
LAND=5.2
ROWS=(-29.,-40.)
def yz(y,z):
    return (y*C+z*S,LEVEL+y*S-z*C)
def rear(u,v):
    return (u*C+(v-LEVEL)*S,u*S-(v-LEVEL)*C)
def foot():
    # 2D profile: rearward offset, height from desk
    def at(y,z,r):return (*yz(y,z),r)
    pts=[at(-23.2,LAND,1.3),at(-23.2,18.,3.5),
         (*yz((9.-LEVEL+18.*C)/S,18.),9.0),
         (71.,8.4,3.8),(71.,0,2.1),(57.,0,.85),(55.,1.35,1.2),(-11.5,1.35,1.3),
         (-14.,0,1.),(-29.,0,2.1),(-29.,7.9,3.4),(*yz((9.-LEVEL+LAND*C)/S,LAND),1.4)]
    f=rounded(pts,W)
    # Slender pass-through, fully radiused ends
    f=f.cut(q.Workplane('XY',origin=(31.,5.03,-.25)).slot2D(48.,2.65,-.36).extrude(W+1))
    f=f.faces('>Z or <Z').edges().chamfer(.72)
    # place local XY = (U,V), Z = X + W/2. Map y,z axes into XY.
    # Matrix from (X,Y,Z) to (u,v,print Z) has determinant -1.
    for y in ROWS:
        # pilot for M3 machine fastener, lying parallel to the bed
        a=yz(y,LAND-.5)
        f=f.cut(q.Solid.makeCylinder(1.82,11.9,(a[0],a[1],W/2),(S,-C,0)))
        # nut trap slot: slide M3 hex into the open side, flats across Y
        poly=[yz(y+d,z) for d,z in [(-2.94,10.05),(2.94,10.05),(2.94,12.99),(-2.94,12.99)]]
        trap=q.Workplane('XY',origin=(0,0,W/2-3.34)).polyline(poly).close().extrude(W)
        f=f.cut(trap)
    return f.clean()
def as_foot(obj,x):
    # Rotation only. Local +Z maps to -X so the open traps face left.
    sh=obj.val() if hasattr(obj,'val') else obj
    return sh.rotate((0,0,0),(0,1,0),-90).rotate((0,0,0),(1,0,0),ANGLE-90.).translate((x+W/2,-LEVEL*S,LEVEL*C))
def ledge(f):
    for x in (-LEG,LEG):
        pad=cube(x,-34.05,BASE-.35,18.6,22.86,LAND-BASE+.35,2.5)
        f=f.union(pad.faces('>Z').edges().chamfer(.55))
        for y in ROWS:
            f=f.cut(cyl(x,y,-.15,1.8,LAND+.4))
            f=f.cut(cyl(x,y,-.1,3.47,2.46))
    return f
def blank(mode):
    x,h,r=LOC[mode];a=x-61.5;b=x-3.5
    p=[(-68.35,42.75,5.55),(-55.5,42.75,5.48),(-49.9,15.75,5.2),
       (b+6.7,15.75,6.5),(b+6.7,1.35,6.25),(-35.1,1.35,3.2),
       (-35.1,-7.8,4),(-30.2,-11.55,3.3),(27.,-11.55,4.6),(35.,-8.3,4),(35.45,.1,4.1),
       (47.5,3.65,5),(55.55,42.75,5.46),(68.35,42.75,5.52),
       (59.5,4.,6),(59.5,-10.6,5.5),(68.55,-45.55,6.9),
       (31.2,-45.55,6.3),(21.,-36.35,6.5),(-21.,-36.35,6.5),
       (-31.2,-45.55,6.3),(-68.55,-45.55,6.9),
       (-62.6,-23.5,4.45),(a-5.65,-22.5,5.3),(a-5.65,15.75,5.3),(-63.5,15.75,4.5)]
    f=rounded(p)
    # Cut completely through the plug side. Top and bottom bands support the board.
    # Both tie eyes are beyond the full 24 mm maximum boot section.
    for sign in (1,-1):
        yc=Y+sign*16.55
        tab=cube(a-6.55,yc,0,20.,7.78,BASE,3.6)
        f=f.union(tab)
        f=f.cut(q.Workplane('XY',origin=(a-11.45,yc,-1)).slot2D(4.65,2.48,0).extrude(6))
    f=f.cut(rounded([(a-23.,-11.82,1.),(a+11,-11.82,1.65),(a+14,-12.1,1.1),
                       (-47.15,-12.1,2.4),(-47.15,11.82,2.7),(a+14,11.82,2.1),
                       (a+10,4.82,2.4),(a-23,4.82,1.)],6,-1))
    for xx,y,d,ang in [(-59.5,27.,11.,103.),(58.65,26.,13.,78.),(51.6,-5,13.8,86.)]:
        f=f.cut(q.Workplane('XY',origin=(xx,y,-1)).slot2D(d,3.25,ang).extrude(6))
    f=f.cut(rounded([(-29.,-20.8,4.5),(29.,-20.8,4.5),(18.8,-31.15,4.2),(-18.8,-31.15,4.2)],6,-1))
    for xx in [-30.1,30.1]:
        f=f.cut(q.Workplane('XY',origin=(xx,-30.2,-1)).slot2D(11.4,3.1,48 if xx<0 else 132).extrude(6))
    f=f.faces('>Z').edges().chamfer(.32)
    f=m4holes(f)
    if mode=='Direct51':
        # Shallow relief for the covered left center fastener
        f=f.cut(cyl(-40.864,-5.4,1.99,4.42,3.0))
    return f
def ribs(mode):
    x,h,r=LOC[mode];a=x-61.5;b=x-3.5
    f=ledge(blank(mode))
    for xx,y in pcblocs(x):
        # The roots are relieved on the PCB component side for solder/HDMI clearance.
        v=cyl(xx,y,0,6.4,BASE)
        if h>6:
            v=v.union(cone(xx,y,BASE,6.4,5.25,1.4)).union(cyl(xx,y,BASE+1.4,5.25,h-BASE-3.05))
        v=v.union(cyl(xx,y,h-1.68 if h>6 else BASE,3.05,1.68 if h>6 else h-BASE).faces('>Z').edges().chamfer(.18))
        if xx==a:
            v=v.cut(cube(a,Y,-1,16.0,16.64,h+3))
        elif y<0:
            v=v.cut(cube(xx,0,-1,18.,23.10,h+3))
        f=f.union(v)
    if h>6:
        for yy in (13.8,-18.71):
            f=f.union(cube((a+b)/2,yy,BASE-.38,61.4,3.62,4.52,1.66).faces('>Z').edges().chamfer(.45))
        f=f.union(cube(b-3.9,8,BASE-.38,16,6.3,4.52,2.9).faces('>Z').edges().chamfer(.42))
    for xx,y in pcblocs(x):
        floor=h-5.8 if h>6 else .48
        f=f.cut(cyl(xx,y,floor,PILOT*.5,h-floor+.5))
        f=f.cut(cone(xx,y,h-.27,PILOT*.5,PILOT*.5+.27,.27))
    # Undercut for up to a 24 mm molded boot at the shell lip
    f=f.cut(cube(a-15.79,Y,-1,23.0,24.95,h+2))
    return f.clean()
def gauge(m,frame):
    # Index at the upper left corner and the covered middle insert.
    a=LOC[m][0]-61.5
    l=a-4.16; rr=-22.55
    cutter=cube((l+rr)/2,11.05,-1,rr-l,65.3,18)
    return frame.intersect(cutter).clean()
if __name__=='__main__':
    for m in sys.argv[1:] or ['Foot','Direct60','Direct51']:
        if m=='Foot':save(foot(),'Foot-print-two')
        else:
            f=ribs(m)
            save(f,'Bridge-'+m)
            save(gauge(m,f),'Check-'+m)
            print('flex run mm',length(full(m)))
