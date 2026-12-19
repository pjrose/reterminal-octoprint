"""Exterior ribbon path and adapter datum. Dimensions in mm, rear view.
The slot and mouth offsets were estimated from B0282 photographs. Change SLOT
if a caliper measurement is available. Board connectors face the lower Z side.
"""
import numpy as np
from math import pi, sin, cos
CASE_X = -62.95
SLOT = 23.2       # from the PCB end opposite the HDMI jack
MOUTH = 39.6      # from the same edge
ENGAGE = 4.0      # estimated ribbon insertion
BOARD_Y = 3.5     # slot is 11.5 from bottom with jack in, pointing right
L = CASE_X-SLOT
import os
H = float(os.getenv('PCB_SEAT','11.2'))          # case surface to standoff seats
HOLES = [(L+u,BOARD_Y+v) for u in (3.5,61.5) for v in (-11.5,11.5)]
SEAT_Z=H+0.06-1.15     # pad and estimated latch offset
END_X=L+MOUTH+ENGAGE
TURN = 4.5
def length(a):
    return float(np.linalg.norm(np.diff(a,axis=0),axis=1).sum())
def arc(x,z,r,a,b,n=32):
    t=np.linspace(a,b,n+1)
    return np.c_[x+r*np.cos(t),z+r*np.sin(t)]
def external():
    return np.vstack(([CASE_X,0.],arc(CASE_X+TURN,SEAT_Z-TURN,TURN,pi,pi/2,36),[END_X,SEAT_Z]))
