"""Run after plates.py in the same directory to check exported geometry."""
from pathlib import Path
import numpy as np
import trimesh as tr
p=Path(__file__).resolve().parent/'kit'
def bores(m,z,r,centers):
    paths=m.section(plane_normal=[0,0,1],plane_origin=[0,0,z]).discrete
    for pt in centers:
        err=min(np.max(np.abs(np.linalg.norm(ps[:,:2]-pt,axis=1)-r)) for ps in paths)
        assert err<.012,(pt,err)
def as_mesh(n):
    t=tr.load_mesh(p/(n+'.stl'))
    assert t.is_volume and t.is_watertight and t.body_count==1
    return t
feet=as_mesh('Foot-print-two')
for version,h in [('Low-E',11.2),('TallPlug-E',12.4)]:
    full=as_mesh('Bridge-'+version)
    gauge=as_mesh('Check-'+version)
    board=[(x,y) for x in (-82.65,-24.65) for y in (-8,15)]
    m4=[(x,y) for x in [-61.,61.] for y in [-37.,37.]]+[(-40.864,-5.4),(40.864,-5.4)]
    for m in [full,gauge]:
        assert abs(m.bounds[1,2]-h)<.001
        for z in [h-.45,h-2.85,h-5.17]:
            bores(m,z,1.04,board)
        # A vertical probe through each hole should stop at the blind floor.
        origins=np.array([[x,y,h+.1] for x,y in board])
        hit,ids,_=m.ray.intersects_location(origins,np.tile([0,0,-1.],(4,1)),multiple_hits=False)
        assert len(set(ids))==4 and np.allclose(hit[:,2],h-5.2,atol=1e-4)
        bores(m,1.,2.34,m4 if m is full else [(-61.,37.),(-40.864,-5.4)])
        # Flat down-facing faces above the bed must only be foot head recesses.
        for fac in m.facets:
            if m.face_normals[fac[0],2]<-.709 and m.triangles_center[fac[0],2]>.01:
                assert abs(m.triangles_center[fac[0],2]-2.36)<.001, m.triangles_center[fac[0]]
    bores(full,3.9,1.8,[(x,y) for x in (-43.,43.) for y in (-29.,-40.)])
    for kind,parts in [('Bridge',[full]),('Check',[gauge]),('Stand',[full,feet,feet])]:
        for directory in [p, p.parents[1] / 'PrusaSlicer' / 'RevE']:
            sc=tr.load(directory/(kind+'-'+version+'.3mf'),force='scene')
            import_parts=sc.dump()
            assert len(import_parts)==len(parts)
            for src,mesh in zip(sorted(parts,key=lambda a:a.volume),sorted(import_parts,key=lambda a:a.volume)):
                assert mesh.body_count==1 and mesh.is_volume and mesh.is_watertight
                assert abs(src.volume-mesh.volume)<.5
                if directory == p:
                    assert len(mesh.faces)==len(src.faces)
                assert np.allclose(src.extents,mesh.extents)
                assert np.all(mesh.bounds[0,:2]>5) and np.all(mesh.bounds[1,:2]<[245,205]) and abs(mesh.bounds[0,2])<1e-5
            print(directory.name,kind,version,'validated',len(parts),'part(s)')
    print(version,'passed. Bridge volume in cc',round(full.volume/1000,2))
