"""Rev D bridge for the reTerminal and Pi-side B0282. Dimensions in mm.
Viewed from behind, +x points toward USB-C, +y up, +z out of the case.
"""
import cadquery as q

from stand import (BASE, PILOT, cone, cube, cyl, foot, ledge, m4holes,
                   rounded, save)

# Measurements are in mm. Adjust SLOT for a measured PCB if necessary.
CASE_X = -62.95   # horizontal coordinate of the slit in the case
SLOT = 23.2       # nominal, from edge opposite the HDMI connector
BOARD_Y = 3.5     # nominal slit center is 11.5 mm above PCB bottom
L = CASE_X - SLOT
H = 15.2          # from case rear plane to four printed seats
HOLES = [(L+u,BOARD_Y+v) for u in (3.5,61.5) for v in (-11.5,11.5)]

# Simplified bridge. Both the top and bottom left mounting rails are
# integral to the backbone. The center of the camera mount is open.
def backbone():
    a,b=L+3.5,L+61.5
    lo,hi=BOARD_Y-11.5,BOARD_Y+11.5
    p=[(a-6.1,hi+6,6.),(-67.2,hi+6,4.),(-67.2,43.25,6.2),
       (-54.9,43.25,6.1),(-51,hi+6,4.),(-48.5,9.1,2.6),
       (b-7.,9.1,3.),(b-5.9,hi+6,3.8),(b+6.,hi+6.,5.9),
       (b+6.,1.2,5.),(-27.2,1.2,2.),(-27.2,-11.8,2.6),
       (30.8,-11.8,3.),(35.4,-8.5,3.5),(35.4,.8,4.),
       (48.1,3.9,4.5),(55.,43.25,6.),(67.55,43.25,6.),
       (61.,3.,7.),(61.,-10.,6.5),(68.35,-45.6,6.),
       (30.5,-45.6,5.8),(24.5,-27.4,4.8),(-24.5,-27.4,4.8),
       (-30.5,-45.6,5.8),(-68.35,-45.6,6.),(-62.8,-18.2,3.8),
       (a-6.1,-18.2,6.)]
    f=rounded(p)
    # Full clearance for a straight ribbon and the small service bow.
    f=f.cut(cube(CASE_X,0,-1.,26.,23.,BASE+2.,3.6))
    f=f.faces('>Z').edges().chamfer(.40)
    return m4holes(f)
def tower(x,y):
    # Small contact annulus keeps the jack, pads and latch clear. Restrict
    # the jack-end neck to 6 mm diameter through the full jack depth.
    z0=BASE+1.6
    v=cyl(x,y,0,5.9,BASE).union(cone(x,y,BASE,5.9,4.8,1.6))
    z1=H-(8.5 if x>L+32.5 else 4.6)
    v=v.union(cyl(x,y,z0,4.8,z1-z0)).union(cone(x,y,z1,4.8,3.,1.6))
    v=v.union(cyl(x,y,z1+1.6,3.,H-z1-1.6).faces('>Z').edges().chamfer(.19))
    return v
def bridge():
    f=backbone()
    a,b=L+3.5,L+61.5
    for x,y in HOLES:f=f.union(tower(x,y))
    # Stiffen the extension and carry the jack loads back to the left M4.
    for x,y,w,d,h in [(a,3.5,4.4,26.,10.),(-71.,14.85,24.,4.2,7.8),
                      (-71.,-14.45,27.,4.2,7.8),(a,-10.9,5.,8.5,7.8),
                      (b-4.75,-8.55,13.,5.9,9.4)]:
        f=f.union(cube(x,y,BASE-.6,w,d,h-BASE+.6,1.95).faces('>Z').edges().chamfer(.4))
    # Taper the inner corner up and over the removable rear expansion cap.
    # This slope is supported from the left as each layer is printed.
    relief=q.Workplane('XZ',origin=(0,1.15,0)).polyline(
        [(-27.2,-1.),(-27.2,2.15),(-13.0,16.35),(-13.,-1.)]).close().extrude(12.95)
    f=f.cut(relief)
    # Keep the broad roots of both jack-side posts away from the plug.
    f=f.cut(cube(b+7.7,BOARD_Y,BASE,8.,36.,H))
    f=ledge(f)
    for x,y in HOLES:
        f=f.cut(cyl(x,y,H-6.2,PILOT/2,6.5))
        f=f.cut(cone(x,y,H-.32,PILOT/2,PILOT/2+.32,.32))
    return f.clean()
def check_piece(f):
    # Index on the left middle M4 and upper corner. Keep all four bosses.
    return f.intersect(cube(-53.6,13.9,-1.,71.8,59.2,H+2)).clean()
if __name__=='__main__':
    f=bridge()
    save(f,'Bridge-Aligned39')
    save(check_piece(f),'Check-Aligned39')
    save(foot(),'Foot-print-two')
