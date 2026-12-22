"""Stdlib, source-only branding compatibility and asset integrity checks (no GUI launch)."""
from pathlib import Path
import hashlib, json, re, struct, unittest, xml.etree.ElementTree as ET, zlib
ROOT=Path(__file__).resolve().parents[2]
HERE=Path(__file__).resolve().parent
A=json.loads((HERE/"art-sha256.json").read_text())
def grab(p):return (ROOT/p).read_text(encoding="utf-8")
def pngsize(blob):
    assert blob[:8]==b'\x89PNG\r\n\x1a\n' and len(blob)>=33
    i=8;dim=None;body=[];iend=False
    while i<len(blob):
        n=int.from_bytes(blob[i:i+4],"big");typ=blob[i+4:i+8];data=blob[i+8:i+8+n]
        assert len(data)==n and zlib.crc32(typ+data)&0xffffffff==int.from_bytes(blob[i+8+n:i+12+n],"big")
        if typ==b'IHDR':dim=struct.unpack('>II',data[:8])
        if typ==b'IDAT':body.append(data)
        if typ==b'IEND':iend=True
        i+=12+n
    assert i==len(blob) and dim and iend and body and zlib.decompress(b''.join(body))
    return dim
class Brand(unittest.TestCase):
    def test_generated_background_and_vector_lettering(self):
        self.assertEqual(hashlib.sha256((HERE/"pcb-macro-master.png").read_bytes()).hexdigest(),"8716923cebb72fd1c9774e73247ed632f0fe834be53a99f207aeea6bf6f05a78")
        for theme in ("light","dark"):
            root=ET.parse(ROOT/"resources/bitmaps_png/sources"/theme/"splash.svg").getroot()
            image=root.find("{http://www.w3.org/2000/svg}image")
            self.assertTrue(image.get("{http://www.w3.org/1999/xlink}href").startswith("data:image/jpeg;base64,"))
            self.assertGreaterEqual(len(root.findall(".//{http://www.w3.org/2000/svg}path")),8)
    def test_manifest(self):
        self.assertEqual(len(A),408)
        for p,h in A.items():
            with self.subTest(path=p):
                data=(ROOT/p).read_bytes()
                if p.endswith(('.svg','.xpm')): data=data.replace(b'\r\n',b'\n')
                self.assertEqual(hashlib.sha256(data).hexdigest(),h)
    def test_svg_sources(self):
        for p in A:
            if p.endswith('.svg'):
                r=ET.parse(ROOT/p).getroot()
                self.assertTrue(r.find('{http://www.w3.org/2000/svg}title').text.startswith('ALAM CAD'))
                self.assertTrue(r.get("viewBox"))
        expected=['eeschema','pcbnew','libedit','modedit','footprint_browser','gerbview','3d','pcm','pagelayout_editor','cvpcb','pcbcalculator']
        self.assertEqual(11,len({A['resources/bitmaps_png/sources/light/icon_'+f+'.svg'] for f in expected}))
    def test_pngs(self):
        for p in A:
            if p.endswith('.png'):
                with self.subTest(p=p):
                    wh=pngsize((ROOT/p).read_bytes());self.assertEqual(wh,(620,300) if 'splash' in p else (wh[0],wh[0]))
                    s=re.search(r'/hicolor/(\d+)x(\d+)/apps/',p)
                    if s:self.assertEqual(wh,tuple(map(int,s.groups())))
    def test_windows_icons(self):
        for p in A:
            if not p.endswith('.ico'):continue
            data=(ROOT/p).read_bytes();reserved,typ,count=struct.unpack_from('<HHH',data)
            self.assertEqual((reserved,typ,count),(0,1,7));sizes=set()
            for idx in range(count):
                w,h,_,_,_,_,n,offset=struct.unpack_from('<BBBBHHII',data,6+16*idx)
                wh=(w or 256,h or 256);self.assertEqual(pngsize(data[offset:offset+n]),wh);sizes.add(wh[0])
            self.assertEqual(sizes,{16,24,32,48,64,128,256})
    def test_macos_icons(self):
        for p in A:
            if not p.endswith('.icns'):continue
            blob=(ROOT/p).read_bytes();self.assertEqual(blob[:4],b'icns');self.assertEqual(int.from_bytes(blob[4:8],'big'),len(blob))
            i=8;seen=set()
            while i<len(blob):
                typ=blob[i:i+4];n=int.from_bytes(blob[i+4:i+8],'big');self.assertGreater(n,8);self.assertLessEqual(i+n,len(blob));self.assertNotIn(typ,seen);seen.add(typ);pngsize(blob[i+8:i+n]);i+=n
            self.assertEqual(len(seen),11)
    def test_linux_launcher_compatibility(self):
        r=ROOT/'resources/linux/launchers'
        for p,exe in [('kicad','kicad'),('pcbnew','pcbnew'),('eeschema','eeschema'),('gerbview','gerbview'),('pcbcalculator','pcb_calculator')]:
            s=(r/('org.kicad.'+p+'.desktop.in')).read_text()
            self.assertRegex(s,'(?m)^Name=ALAM CAD');self.assertRegex(s,'(?m)^Exec='+exe+r'(?:\s|$)')
            self.assertIn('Icon=@KICAD_',s)
        tree=ET.parse(ROOT/'resources/linux/metainfo/org.kicad.kicad.metainfo.xml.in')
        self.assertEqual(tree.findtext('name'),'ALAM CAD');self.assertEqual(tree.findtext('id'),'@KICAD_APP_NAME@')
        self.assertEqual(tree.findtext('project_license'),'GPL-3.0-or-later');self.assertIn('based on KiCad',''.join(tree.find('description').itertext()))
    def test_windows_resources_and_copyright(self):
        for p in ['resources/msw/kiwin32.rc','resources/msw/kiwin32-dll.rc']:
            t=grab(p);self.assertIn('"ProductName", "ALAM CAD"',t);self.assertIn('"LegalCopyright", "Copyright The KiCad Developers"',t)
        t=grab('resources/msw/kicad.rc');self.assertIn('RC_VER_ORIGINALFILENAME "kicad.exe"',t)
        self.assertIn('icon_kicad.ico',t);self.assertIn('fileicon_project.ico',t)
        self.assertIn('icon_kicad_16',grab('common/bitmap_info.cpp'));self.assertIn('BITMAP_ARCHIVE_PATH',grab('resources/bitmaps_png/CMakeLists.txt'))
    def test_bundle_display_names(self):
        for p in (ROOT/'resources/macos/plist').glob('*.Info.plist.in'):
            s=p.read_text();self.assertRegex(s,r'<key>CFBundleName</key>\s*<string>ALAM CAD');self.assertRegex(s,r'<key>CFBundleIdentifier</key>\s*<string>[^<]+</string>')
    def test_editor_title_and_attribution(self):
        for p,title in [('eeschema/sch_edit_frame.cpp','Schematic Editor'),('pcbnew/pcb_edit_frame.cpp','PCB Editor'),('gerbview/gerbview_frame.cpp','Gerber Viewer'),('eeschema/symbol_editor/symbol_edit_frame.cpp','Symbol Editor'),('pcbnew/footprint_edit_frame.cpp','Footprint Editor'),('3d-viewer/3d_viewer/eda_3d_viewer_frame.cpp','3D Viewer')]:
            self.assertIn(f'_HKI( "ALAM CAD {title}" )',grab(p))
        self.assertIn('independent open-source application based on KiCad',grab('common/dialog_about/AboutDialog_main.cpp'))
        self.assertIn('ALAM_CAD::AccentOn',grab('common/startwizard/startwizard.cpp'));self.assertIn('ALAM_CAD::AccentOn',grab('kicad/dialogs/panel_kicad_launcher.cpp'))
        self.assertIn('Set up optional Windows File Explorer previews',grab('common/model_preview_manager.cpp'))
    def test_navigation_and_shared_chrome(self):
        self.assertIn('"About ALAM CAD"', grab('common/tool/actions.cpp'))
        for p in ('eeschema/tools/backannotate.cpp','pcbnew/pcb_edit_frame.cpp'):
            self.assertIn('ALAM CAD project manager and create a project.', grab(p))
        for p in ('cpp','fbp'):
            self.assertIn('ALAM CAD or compatible KiCad settings', grab('common/dialogs/panel_startwizard_settings_base.'+p))
        s=grab('common/widgets/wx_aui_art_providers.cpp')
        for token in ('HCF_HIGHCONTRASTON','m_highlightColour = accent','wxAUI_DOCKART_ACTIVE_CAPTION_COLOUR','ALAM_CAD::AccentOn( active )'):
            self.assertIn(token,s)
    def test_accent_contrast(self):
        def linear(x):
            v=x/255;return v/12.92 if v<=0.04045 else ((v+0.055)/1.055)**2.4
        def rel(c):return sum(x*linear(y) for x,y in zip((.2126,.7152,.0722),c))
        for bg in range(256):
            lum=rel([bg]*3);d=(lum+.05)/(rel([9,98,64])+.05);l=(rel([111,234,173])+.05)/(lum+.05)
            ratio=max(d,l) if max(d,l)>=4.5 else ((lum+.05)/.05 if lum>=.179 else 1.05/(lum+.05))
            self.assertGreaterEqual(ratio,4.5)
        t=grab('include/alam_cad_branding.h');self.assertIn('darkContrast >= 4.5',t);self.assertIn('0.2126 * linear',t)
if __name__=="__main__":unittest.main(verbosity=2)
