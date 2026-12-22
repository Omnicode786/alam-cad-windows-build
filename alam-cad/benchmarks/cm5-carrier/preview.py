# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional presentation preview, *not* clearance metrology or the native 3D viewer.
Input is the trusted, embedded-buffer GLB written by this benchmark, not arbitrary assets.
Usage: python preview.py path/to/review-exports/assembly-subset.glb out.png
Dependencies (optional): NumPy, Pillow. Native exports do not depend on either.
"""
import argparse, json, struct
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def geometry(b):
    n, = struct.unpack_from("<I", b, 12)
    doc = json.loads(b[20:20+n])
    data = b[28+n:]
    def acc(i):
        ac = doc["accessors"][i]
        bv = doc["bufferViews"][ac["bufferView"]]
        dtype = {5121:"u1", 5123:"<u2", 5125:"<u4", 5126:"<f4"}[ac["componentType"]]
        width = {"SCALAR":1, "VEC3":3}[ac["type"]]
        stride = bv.get("byteStride", width*np.dtype(dtype).itemsize)
        return np.ndarray((ac["count"], width), dtype, data,
                          bv.get("byteOffset",0)+ac.get("byteOffset",0), (stride, np.dtype(dtype).itemsize))
    tri, rgb = [], []
    def visit(idx, parent):
        node = doc["nodes"][idx]
        if "matrix" in node:
            local = np.array(node["matrix"]).reshape(4,4).T
        else:
            x,y,z,w = node.get("rotation", [0,0,0,1])
            rotation = np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
                                 [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                                 [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])
            local = np.eye(4)
            local[:3,:3] = rotation@np.diag(node.get("scale",[1,1,1]))
            local[:3,3] = node.get("translation",[0,0,0])
        tr = parent@local
        if "mesh" in node:
            for pr in doc["meshes"][node["mesh"]]["primitives"]:
                if pr.get("mode",4)!=4:
                    continue  # This surface preview deliberately omits wire/point primitives.
                pos = acc(pr["attributes"]["POSITION"])@tr[:3,:3].T+tr[:3,3]
                t = pos[acc(pr["indices"]).reshape(-1,3)]
                matdef = doc["materials"][pr["material"]] if "material" in pr else {}
                mat = matdef.get("pbrMetallicRoughness",{}).get("baseColorFactor",[1,1,1,1])[:3]
                tri.append(t)
                rgb.append(np.tile(np.asarray(mat), (len(t),1)))
        for j in node.get("children",[]):
            visit(j,tr)
    for root in doc["scenes"][doc.get("scene",0)]["nodes"]:
        visit(root,np.eye(4))
    return np.concatenate(tri), np.concatenate(rgb)


def render(glb, dest):
    ts, material = geometry(glb.read_bytes())
    im = Image.new("RGB",(1560,980), "#f3f2ed")
    draw=ImageDraw.Draw(im)
    def label(x,y,s,size=21,fill="#212d31"):
        try:
            font=ImageFont.truetype("DejaVuSans.ttf",size)
        except OSError:
            try:
                font=ImageFont.truetype("arial.ttf",size)
            except OSError:
                font=ImageFont.load_default()
        draw.text((x,y),s,font=font,fill=fill)
    label(58,39,"ALAM CAD   /   ENGINEERING REGRESSION",24)
    label(55,83,"CM5 sensor-bus ECO",56)
    label(58,162,"Six-layer carrier  |  Native GLB geometry  |  Selected connector models only",24)
    normal=np.cross(ts[:,1]-ts[:,0],ts[:,2]-ts[:,0])
    normal/=np.maximum(np.linalg.norm(normal,axis=1)[:,None],1e-13)
    for camera, tag, xlo, xhi in [([0.55,1.02,0.70],"01  /  OBLIQUE",52,917),
                                  ([0.0,1,0.002],"02  /  OVERHEAD",962,1517)]:
        c=np.array(camera,dtype=float); c/=np.linalg.norm(c)
        up=np.array([0.,1.,0.])
        rt=np.cross(up,c); rt/=np.linalg.norm(rt)
        vt=np.cross(c,rt)
        xy=np.stack([ts@rt, -ts@vt],-1)
        lo,hi=xy.min(axis=(0,1)),xy.max(axis=(0,1))
        scale=min((xhi-xlo-24)/(hi[0]-lo[0]),500/(hi[1]-lo[1]))
        xy=(xy-(hi+lo)/2)*scale + np.array([(xlo+xhi)/2,510])
        light=np.array([-.5,.91,.25]); light/=np.linalg.norm(light)
        lum=.42+.58*np.abs(normal@light)
        col=np.clip(255*np.power(np.maximum(material,0),1/2.2)*lum[:,None],0,255).astype(np.uint8)
        for i in np.argsort((ts@c).mean(axis=1),kind="stable"):
            draw.polygon([tuple(v) for v in xy[i]],fill=tuple(int(v) for v in col[i]))
        label(xlo,779,tag,22)
    draw.line((54,841,1506,841),fill="#b1bab6",width=2)
    label(58,866,"PCB: CM5 MINIMA by Pierluigi Colangeli, adapted for KiCad. Derived QA fixture, not fabrication approval.",19)
    label(58,904,"Preview shows the board body plus a subset of project-local parts; missing components are not unpopulated BOM positions.",18)
    im.save(dest)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("glb",type=Path)
    parser.add_argument("png",type=Path)
    args=parser.parse_args()
    if args.png.exists():
        raise SystemExit("Choose a new PNG path")
    render(args.glb,args.png)
