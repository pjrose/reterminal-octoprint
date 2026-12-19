"""Rev E, Seeed 5-inch reTerminal with Pi-side B0282. Units mm.
Run python stand.py with CadQuery 2.7.0 and NumPy. The board dimensions are below.
Rear view, x right (USB-C), y up, z out of case.
Print one bridge and two identical feet. The check piece is optional.
"""
import cadquery as q
import numpy as np
import math, pathlib

ROOT=pathlib.Path(__file__).resolve().parent
OUT=ROOT/'kit'
OUT.mkdir(exist_ok=True)
# Measurements are in mm. Adjust SLOT for a measured PCB if necessary.
CASE_X = -62.95   # horizontal coordinate of the slit in the case
SLOT = 23.2       # nominal, from edge opposite the HDMI connector
BOARD_Y = 3.5     # nominal slit center is 11.5 mm above PCB bottom
L = CASE_X - SLOT
# Height from case rear plane to seat. Both use the same PCB and feet.
PROFILES={'Low-E':11.2, 'TallPlug-E':12.4}
HOLES = [(L+u,BOARD_Y+v) for u in (3.5,61.5) for v in (-11.5,11.5)]
PILOT=2.08   # tune on coupon for M2.5 thread-forming screw
BASE=3.2
M4=[(x,y) for x in [-61,61] for y in [37,-37]]+[(-40.864,-5.4),(40.864,-5.4)]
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
    f=f.faces('>Z or <Z').edges().chamfer(.72)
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
# The arms are one extrusion from the print bed. Only the last 2 mm
# of each PCB support are individual circular seats.
def plate():
    p=[(-68.0,44.,6.95),(-54.,44.,6.95),(-54.,16.,3.),
       (-34.5,16.,2.),(-34.5,-11.8,3.3),
       (34.5,-11.8,3.3),(34.5,1.4,5.8),(54.,1.4,5.6),
       (54.,44.,6.95),(68.,44.,6.95),(68.,-45.8,7.),
       (30.,-45.8,6.),(24.,-28.,6.),(-24.,-28.,6.),
       (-30.,-45.8,6.),(-68.,-45.8,7.)]
    f=rounded(p)
    # Carry both rails into the center M4 land, leaving one window.
    f=f.cut(cube(CASE_X-3.,0.,-1.,30.,28.,BASE+2.,1.5))
    return m4holes(f)
def adapter_support(height):
    x0=L-2.1
    x1=L+65.15
    # Top rail and return around the slot. Bottom rail widens immediately
    # below the HDMI jack and passes under the low corner of the PCB.
    p=[(x0,20.35,5.),(x1,20.35,3.5),(x1,12.12,1.95),
       (x0+11.,12.12,3.3),(x0+11.,-11.85,3.3),
       (-35.15,-11.85,1.7),(-35.15,-5.12,1.45),(x1,-5.12,1.7),
       (x1,-17.85,4.1),(x0,-17.85,5.2)]
    f=rounded(p,height-2.)
    # Leave the cover in place. Build up from the left of the cover at
    # 45 degrees under the lower jack-side screw.
    tool=q.Workplane('XZ',origin=(0,0,0)).polyline(
        [(-26.45,-1.),(-26.45,1.65),(-17.,11.10),(-17.,-1.)]).close().extrude(11.55)
    f=f.cut(tool)
    for x,y in HOLES:
        seat=cyl(x,y,height-2.45,2.85,2.45).faces('>Z').edges().chamfer(.12)
        f=f.union(seat)
    return f
def bridge(height):
    f=ledge(plate()).union(adapter_support(height))
    for x,y in HOLES:
        f=f.cut(cyl(x,y,height-5.2,PILOT/2,5.5))
        f=f.cut(cone(x,y,height-.30,PILOT/2,PILOT/2+.30,.30))
    return f.clean()
def check_piece(f):
    # Both left-hand M4 datums and all four adapter screws.
    return f.intersect(cube(-54.7,13.4,-1.,71.,63.2,17.)).clean()
if __name__=='__main__':
    for model,h in PROFILES.items():
        f=bridge(h)
        save(f,'Bridge-'+model)
        save(check_piece(f),'Check-'+model)
    save(foot(),'Foot-print-two')
