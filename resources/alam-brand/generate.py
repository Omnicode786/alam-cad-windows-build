# SPDX-License-Identifier: GPL-3.0-or-later
"""Bake original ALAM CAD UI artwork; normal application builds use the committed images.
Maintainer only: python <this-file> (PySide6 or PyQt5 and Pillow). No network, fonts or GUI.
"""
from io import BytesIO
import base64, hashlib, json, os, re, sys
from pathlib import Path
from PIL import Image, ImageOps
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
try:
    from PySide6 import QtCore, QtGui, QtSvg
except ImportError:
    from PyQt5 import QtCore, QtGui, QtSvg

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
ART=ROOT/"resources/bitmaps_png"
ICO=ART/"icons"
PALETTE={"forest":"#073528","deep":"#062D24","edge":"#21865F","mint":"#9DF4C5","leaf":"#52DF93","paper":"#F1FFF5"}
MARK="""<rect x="2.5" y="2.5" width="91" height="91" rx="23" fill="#073528"/>
 <rect x="4.5" y="4.5" width="87" height="87" rx="21" fill="none" stroke="#21865F" stroke-width="2"/>
 <path d="M19 70 42 24 Q44 19 49 19 Q54 19 56 24 L77 70" fill="none" stroke="#9DF4C5" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/>
 <path d="M31 54 H47 L54 62 H67" fill="none" stroke="#52DF93" stroke-width="5.5" stroke-linecap="round" stroke-linejoin="round"/>
 <circle cx="19" cy="70" r="6.1" fill="#9DF4C5"/><circle cx="19" cy="70" r="2.5" fill="#073528"/>
 <circle cx="77" cy="70" r="6.1" fill="#9DF4C5"/><circle cx="77" cy="70" r="2.5" fill="#073528"/>"""
NIGHT='<circle cx="77" cy="20" r="4" fill="#52DF93"/>'
def wrapper(body,w,h,label):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}"><title>{label}</title>{body}</svg>\n'
def mark(night=False): return wrapper(MARK+(NIGHT if night else ""),96,96,"ALAM CAD"+(" nightly" if night else ""))
# Draw lettering from authored strokes rather than depending on a system, web, or redistributed font.
GLYPHS={"A":"M0 31 11 1 H14 L25 31 M5.5 20 H19.5","L":"M2 1 V31 H23","M":"M1 31 V2 L13 18 25 2 V31","C":"M23 4 Q18 0 12 1 Q1 2 1 15.5 Q1 30 12 31 Q17 32 23 27","D":"M2 1 H10 Q24 2 24 16 Q24 30 10 31 H2 Z"}
def nameplate():
    x=0;out=[]
    for c in "ALAM CAD":
        if c==" ":x+=13;continue
        out.append(f'<path transform="translate({x} 0)" d="{GLYPHS[c]}"/>');x+=33
    return '<g fill="none" stroke="#F1FFF5" stroke-width="4" stroke-linejoin="round" stroke-linecap="round">'+"".join(out)+'</g>'
def splash(dark=False):
    # Generated decorative macro texture only; schematic, copper and component data are never sourced here.
    with Image.open(HERE/"pcb-macro-master.png") as im:
        im=ImageOps.fit(im.convert("RGB"),(1240,600),method=Image.Resampling.LANCZOS)
        im=Image.blend(im,Image.new("RGB",im.size,"#06271F"),0.43 if dark else 0.19)
        out=BytesIO();im.save(out,"JPEG",quality=88,subsampling=0,optimize=True)
    url="data:image/jpeg;base64,"+base64.b64encode(out.getvalue()).decode("ascii")
    body=f'<image xmlns:xlink="http://www.w3.org/1999/xlink" width="620" height="300" xlink:href="{url}"/>'
    body+=f'<g transform="translate(63 94) scale(1.17)">{MARK}</g><g transform="translate(196 124) scale(1.53)">{nameplate()}</g>'
    body+='<path d="M198 188 H511" stroke="#257B56" stroke-width="2"/><circle cx="520" cy="188" r="3" fill="#52DF93"/>'
    return wrapper(body,620,300,"ALAM CAD")
def raster(svg,size):
    # Render at high resolution, then antialias with a filtered downsample for tiny embedded icons.
    w,h=size;factor=4 if max(w,h)<=256 else 1
    image=QtGui.QImage(w*factor,h*factor,QtGui.QImage.Format_ARGB32_Premultiplied)
    image.fill(0);painter=QtGui.QPainter(image);renderer=QtSvg.QSvgRenderer(QtCore.QByteArray(svg.encode()))
    if not renderer.isValid():raise ValueError("invalid logo SVG")
    renderer.render(painter);painter.end()
    buf=QtCore.QBuffer();buf.open(QtCore.QIODevice.WriteOnly);image.save(buf,"PNG");buf.close()
    with Image.open(BytesIO(bytes(buf.data()))) as src:
        return src.convert("RGBA").resize((w,h),Image.Resampling.LANCZOS)
made={}
def put(p,data):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data);made[p.relative_to(ROOT).as_posix()]=hashlib.sha256(data).hexdigest()
def png(p,im):
    f=BytesIO();im.save(f,"PNG",compress_level=9);put(p,f.getvalue())
def xpm(im,var):
    # A compact palette. Keep transparent pixels explicit, and never silently rasterize against white.
    flat=Image.new("RGB",im.size,"#073528");flat.paste(im,mask=im.getchannel("A"))
    pal=flat.quantize(48,method=Image.Quantize.MEDIANCUT,dither=Image.Dither.NONE)
    chars="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuv"
    used=pal.getpalette();items=[]
    for i in range(48):items.append('"'+chars[i]+' c #'+"".join(f"{v:02x}" for v in used[i*3:i*3+3])+'",')
    body=['/* XPM */',f'static char const *{var}[] = {{',f'"{im.width} {im.height} 49 1",','". c None",',*items]
    for y in range(im.height):
        row="".join(chars[pal.getpixel((x,y))] if im.getpixel((x,y))[3]>=128 else "." for x in range(im.width))
        body.append('"'+row+'"'+("," if y+1<im.height else ""))
    return ("\n".join(body)+"\n};\n").encode()
# Tool glyphs preserve visual differentiation in the launcher while sharing one visual identity.
TOOLS={
"eeschema":("Schematic Editor",'<path d="M14 48 H28 L33 36 40 60 47 36 54 60 61 36 68 48 H81"/>'),
"pcbnew":("PCB Editor",'<path d="M22 66 V53 L42 33 H73 M34 73 V63 L51 46 H72"/><circle cx="22" cy="68" r="5"/><circle cx="75" cy="33" r="5"/><circle cx="75" cy="46" r="4"/>'),
"gerbview":("Gerber Viewer",'<path d="M20 40 49 26 77 40 49 54 Z M20 51 49 65 77 51 M20 62 49 76 77 62"/>'),
"3d":("3D Viewer",'<path d="M23 36 48 22 74 36 V62 L48 77 23 62 Z M23 36 48 50 74 36 M48 50 V77"/>'),
"libedit":("Symbol Editor",'<rect x="29" y="30" width="39" height="40" rx="3"/><path d="M18 39 H29 M18 50 H29 M18 61 H29 M68 39 H79 M68 50 H79 M68 61 H79 M39 41 V59 L57 50 Z"/>'),
"modedit":("Footprint Editor",'<rect x="31" y="33" width="35" height="34" rx="4"/><path d="M36 24 V30 M48 24 V30 M60 24 V30 M36 70 V77 M48 70 V77 M60 70 V77 M22 40 H28 M22 52 H28 M22 63 H28 M69 40 H76 M69 52 H76 M69 63 H76"/>'),
"footprint_browser":("Footprint Browser",'<circle cx="42" cy="44" r="19"/><path d="M56 58 74 76 M35 38 H40 M46 38 H51 M35 48 H40 M46 48 H51"/>'),
"cvpcb":("Footprint Assignment",'<path d="M18 35 H36 V55 H18 Z M15 41 H19 M15 49 H19 M36 41 H40 M36 49 H40 M50 54 H70 V73 H50 Z M48 59 H52 M48 68 H52 M69 59 H73 M69 68 H73 M42 35 H56 L65 44 M59 45 H66 V38"/>'),
"pagelayout_editor":("Drawing Sheet Editor",'<path d="M28 23 H58 L70 35 V75 H28 Z M58 23 V36 H69 M35 61 H64 M46 61 V69 M53 65 H63"/>'),
"pcbcalculator":("Calculator Tools",'<rect x="27" y="21" width="43" height="57" rx="5"/><path d="M35 32 H62 V42 H35 Z M37 53 H41 M52 53 H57 M37 64 H41 M52 64 H57"/>'),
"pcm":("Package Manager",'<path d="M23 37 48 25 74 37 V65 L48 77 23 65 Z M23 37 48 49 74 37 M48 49 V77 M35 31 61 43 V52"/>')
}
def tool_svg(name):
    title,shape=TOOLS[name]
    body='<rect x="2.5" y="2.5" width="91" height="91" rx="23" fill="#073528"/><rect x="4.5" y="4.5" width="87" height="87" rx="21" fill="none" stroke="#21865F" stroke-width="2"/>'
    body+='<path d="M62 14 H75 L81 20" fill="none" stroke="#52DF93" stroke-width="2.7" stroke-linecap="round"/><circle cx="82" cy="21" r="2.8" fill="#52DF93"/>'
    body+='<g fill="none" stroke="#9DF4C5" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round">'+shape+'</g>'
    return wrapper(body,96,96,"ALAM CAD "+title)
def native_icns(v):
    chunks=[]
    for typ,side in [("icp4",16),("icp5",32),("icp6",64),("ic07",128),("ic08",256),("ic09",512),("ic10",1024),("ic11",32),("ic12",64),("ic13",256),("ic14",512)]:
        f=BytesIO();raster(v,(side,side)).save(f,"PNG",compress_level=9);data=f.getvalue()
        chunks.append(typ.encode()+(len(data)+8).to_bytes(4,"big")+data)
    b=b"".join(chunks)
    return b"icns"+(len(b)+8).to_bytes(4,"big")+b
def bake_tools():
    mac={"pcbnew":"pcbnew/pcbnew.icns","eeschema":"eeschema/eeschema.icns","modedit":"pcbnew/fpedit.icns","libedit":"eeschema/libedit.icns","gerbview":"gerbview/gerbview.icns","pcbcalculator":"pcb_calculator/pcb_calculator.icns","pagelayout_editor":"pagelayout_editor/pagelayout_editor.icns","cvpcb":"cvpcb/cvpcb.icns"}
    for name in TOOLS:
        v=tool_svg(name)
        images=[*(ART/"png").glob("icon_"+name+"_*.png")]
        for p in images:
            with Image.open(p) as f: wh=f.size
            png(p,raster(v,wh))
        for theme in ("dark","light"):
            for p in (ART/"sources"/theme).glob("icon_"+name+"*.svg"):put(p,v.encode())
        p=ICO/("icon_"+name+".ico")
        if p.exists():
            f=BytesIO();raster(v,(256,256)).save(f,"ICO",sizes=[(i,i) for i in (16,24,32,48,64,128,256)]);put(p,f.getvalue())
        for pack in ("icons","icons-nightly"):
            tree=ROOT/"resources/linux"/pack/"hicolor"
            for p in tree.glob("*/apps/"+name+".png"):
                dim=int(p.parents[1].name.split("x")[0]);png(p,raster(v,(dim,dim)))
            p=tree/"scalable/apps"/(name+".svg")
            if p.is_file():put(p,v.encode())
        if name in mac:put(ROOT/mac[name],native_icns(v))

def main():
    app=QtGui.QGuiApplication.instance() or QtGui.QGuiApplication(["alam-art"])
    if sys.argv[1:] == ["--splash-only"]:
        made.update(json.loads((HERE/"art-sha256.json").read_text("utf8")))
        for theme,filename in [("light","splash"),("dark","splash_dark")]:
            v=splash(theme=="dark");put(ART/"sources"/theme/"splash.svg",v.encode());png(ART/"png"/(filename+".png"),raster(v,(620,300)))
        (HERE/"art-sha256.json").write_text(json.dumps(dict(sorted(made.items())),indent=2)+"\n",encoding="utf-8")
        return
    for n in (False,True):
        rep="icon_kicad_nightly" if n else "icon_kicad"
        v=mark(n)
        if not n:put(HERE/"mark.svg",v.encode())
        for d in ("dark","light"):
            for src in (ART/"sources"/d).glob(rep+"*.svg"):
                if "nightly" in src.name and not n:continue
                put(src,v.encode())
        for p in (ART/"png").glob(rep+"*.png"):
            if "nightly" in p.name and not n:continue
            with Image.open(p) as f: wh=f.size
            png(p,raster(v,wh))
        base=raster(v,(256,256));io=BytesIO();base.save(io,"ICO",sizes=[(i,i) for i in (16,24,32,48,64,128,256)])
        put(ICO/(rep+".ico"),io.getvalue())
        lin=ROOT/"resources/linux"/("icons-nightly" if n else "icons")/"hicolor"
        for p in lin.glob("*/apps/kicad.png"):
            size=int(p.parents[1].name.split("x")[0]);png(p,raster(v,(size,size)))
        put(lin/"scalable/apps/kicad.svg",v.encode())
    for suffix,size in [("",128),("_64",64)]:
        im=raster(mark(),(size,size));name="icon_kicad"+suffix;png(ICO/(name+".png"),im);put(ICO/(name+".xpm"),xpm(im,name))
    for theme,filename in [("light","splash"),("dark","splash_dark")]:
        v=splash(theme=="dark");put(ART/"sources"/theme/"splash.svg",v.encode());png(ART/"png"/(filename+".png"),raster(v,(620,300)))
    put(ROOT/"kicad/kicad.icns",native_icns(mark()))
    bake_tools()
    (HERE/"art-sha256.json").write_text(json.dumps(dict(sorted(made.items())),indent=2)+"\n",encoding="utf-8")
    print(f"{len(made)} branded assets")
if __name__=="__main__":main()
