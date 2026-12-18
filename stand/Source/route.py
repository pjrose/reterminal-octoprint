"""Side projection through the CSI slot. Coordinates = rear x, normal z (mm).
Z=0 is the case exterior. Source profiles are taken from Seeed's 2021-10-25 STEP.
Photographic estimates for B0282, not a certified FFC bend prescription.
"""
import math
import numpy as np
def bez(pts,n=50):
    u=np.linspace(0,1,n+1)[:,None];p=np.array(pts,float);k=len(pts)-1
    return sum(math.comb(k,i)*p[i]*(1-u)**(k-i)*u**i for i in range(k+1))
def combine(*pieces):
    a=np.concatenate(pieces)
    return a[np.r_[True, np.linalg.norm(np.diff(a,axis=0),axis=1)>1e-6]]
def arc(x,z,r,a,b,n=40):
    aa=np.radians(np.linspace(a,b,n+1))
    return np.array([x+r*np.cos(aa),z+r*np.sin(aa)]).T
def length(a):return np.linalg.norm(np.diff(a,axis=0),axis=1).sum()
def inside():
    return combine([[-27.86,-11.6],[-43.8,-11.6]],
       bez([[-43.8,-11.6],[-49,-11.6],[-52,-8.47],[-54.6,-6.18]]),
       bez([[-54.6,-6.18],[-55.7,-5.211],[-57.5,-5.43],[-57.5,-4.15]]),
       arc(-58.95,-4.15,1.45,0,90),[[-61.6,-2.7]],arc(-61.6,-1.35,1.35,-90,-180),[[-62.95,0.]])
# PCB right edge X, component side Z, external bend radius.
# Both reference runs assume 4 mm engagement at the board socket.
LOC={'Direct60':(-29.7,10.10,3.0),'Direct51':(-26.7,4.55,2.35)}
def full(mode):
    x,h,r=LOC[mode];z=h+.06-1.15;x0=-62.95
    return combine(inside(),[[x0,z-r]],arc(x0-r,z-r,r,0,90),[[x-43.6,z]])
