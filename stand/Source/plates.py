from pathlib import Path
import trimesh as tr
import zipfile as z
import xml.etree.ElementTree as et
p=Path(__file__).resolve().parent/'kit'
parts={}
for src in p.glob('*.stl'):
    a=tr.load_mesh(src)
    assert a.is_volume and a.is_watertight and a.body_count==1 and a.is_winding_consistent
    print(src.name, 'cc',round(a.volume/1000,4),'mm',a.extents.round(3),'one shell, watertight, outward, triangles',len(a.faces))
    parts[src.stem]=a
def plate(name,placement):
    dest=p/(name+'.3mf')
    ns='http://schemas.microsoft.com/3dmanufacturing/core/2015/02'
    items=[]; resources=[]; bb=[]
    for j,(nm,x,y) in enumerate(placement,1):
        a=parts[nm]; tx,ty=[x,y]-a.bounds.mean(axis=0)[:2]
        span=a.bounds[:,:2]+[tx,ty]
        assert (span[0]>5).all() and (span[1]<[245,205]).all()
        for o in bb:assert ((span[1]+4<o[0])|(o[1]+4<span[0])).any()
        bb.append(span)
        vs=''.join('<vertex x="%.7f" y="%.7f" z="%.7f"/>'%tuple(v) for v in a.vertices)
        fs=''.join('<triangle v1="%d" v2="%d" v3="%d"/>'%tuple(v) for v in a.faces)
        label=nm if not nm.startswith('Foot') else 'Runner '+str(j-1)
        resources.append(f'<object id="{j}" type="model" name="{label}"><mesh><vertices>{vs}</vertices><triangles>{fs}</triangles></mesh></object>')
        items.append(f'<item objectid="{j}" transform="1 0 0 0 1 0 0 0 1 {tx:.5f} {ty:.5f} 0"/>')
    with z.ZipFile(dest,'w',compression=z.ZIP_DEFLATED) as f:
        f.writestr('[Content_Types].xml','''<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>''')
        f.writestr('_rels/.rels','''<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>''')
        f.writestr('3D/3dmodel.model',f'''<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xml:lang="en-US" xmlns="{ns}"><metadata name="Title">{name}</metadata><resources>{"".join(resources)}</resources><build>{"".join(items)}</build></model>''')
    with z.ZipFile(dest) as f:
        assert not f.testzip()
        for n in f.namelist():et.fromstring(f.read(n))
    scene=tr.load(dest,force='scene')
    print(dest.name,len(scene.geometry),scene.bounds.round(2))
    assert len(scene.geometry)==len(placement)
    assert all(a.is_volume and a.is_watertight for a in scene.geometry.values())

for model, y in (('Direct60', 128), ('Direct51', 128), ('Aligned39', 130)):
    bridge = 'Bridge-' + model
    check = 'Check-' + model
    if bridge not in parts and check not in parts:
        continue
    plate('Stand-' + model, [(bridge, 125, y), ('Foot-print-two', 70, 54),
                             ('Foot-print-two', 180, 54)])
    plate(check, [(check, 125, 105)])
    if model == 'Aligned39':
        plate(bridge, [(bridge, 125, 105)])
