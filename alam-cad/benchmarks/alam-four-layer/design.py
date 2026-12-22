# SPDX-License-Identifier: GPL-3.0-or-later
"""Original CircuitDeck-16 functional fixture, declarative offline source generator.
Native CLI check/refill/export is separate; this program does not pretend to be a GUI edit.
"""
import argparse, hashlib, json, math, re, uuid
from collections import defaultdict
from pathlib import Path

STEM="CircuitDeck-16"
NS=uuid.UUID("bb6ad26a-90ca-4b7a-9b1a-7b9bc379157b")
uid=lambda key:str(uuid.uuid5(NS,key))
ROOT=uid("project")
q=lambda value:json.dumps(str(value),ensure_ascii=False)
fmt=lambda n:format(round(n,5),".5f").rstrip("0").rstrip(".") if round(n,5) else "0"
xy=lambda x,y:fmt(x)+" "+fmt(y)
F={"dip":"Package_DIP:DIP-16_W7.62mm","in":"Connector_PinHeader_2.54mm:PinHeader_2x08_P2.54mm_Vertical",
   "host":"Connector_PinHeader_2.54mm:PinHeader_2x05_P2.54mm_Vertical","r":"Resistor_SMD:R_0805_2012Metric",
   "c":"Capacitor_SMD:C_0805_2012Metric","hole":"MountingHole:MountingHole_3.2mm_M3"}
FAM={"dip":"Analog_ADC:MCP3208","in":"Connector_Generic:Conn_02x08_Odd_Even","host":"Connector_Generic:Conn_02x05_Odd_Even",
     "r":"Device:R","c":"Device:C","hole":"Mechanical:MountingHole","flag":"power:PWR_FLAG"}
MPN={"dip":"MCP3208-CI/P","in":"TSW-108-07-G-D","host":"TSW-105-07-G-D","47R":"RC0805FR-0747RL",
     "10k":"RC0805FR-0710KL","2.2n":"C0805C222J5GACTU","100n":"GRM21BR71H104KA01L","1u":"GRM21BR71C105KA01L"}
HOST={1:"3V3_IN",2:"GND",3:"SPI_SCLK",4:"SPI_MOSI",5:"DO_A",6:"CS_A_N",7:"DO_B",8:"CS_B_N",9:"VREF_EXT",10:"GND"}
SPINE={"3V3_IN":90.0,"VREF_EXT":93.0,"SPI_SCLK":96.0,"SPI_MOSI":99.0,"DO_A":102.0,"CS_A_N":105.0,"DO_B":108.0,"CS_B_N":111.0}
YB={"A":51.0,"B":89.0}
def text_file(path,data): path.write_text(data+"\n",encoding="utf8",newline="\n")
def block(text,kind,depth=1):
    return re.finditer(r"^"+"\t"*depth+r"\("+kind+r"(?=\s)[^\n]*\n.*?^"+"\t"*depth+r"\)",text,re.M|re.S)
def manifest():
    p={}
    def add(ref,sheet,family,value,nets,sc,bc,part):
        p[ref]=dict(sheet=sheet,family=family,value=value,pins={str(i):v for i,v in nets.items()},sc=sc,bc=bc,mpn=part)
    add("J1","main","host","SPI_HOST_3V3",HOST,(76.2,63.5),(121,75),MPN["host"])
    add("C50","main","c","1u",{1:"3V3_IN",2:"GND"},(165.1,58.42),(118,71),MPN["1u"])
    add("C51","main","c","1u",{1:"VREF_EXT",2:"GND"},(193.04,58.42),(118,89),MPN["1u"])
    for j,net in enumerate(("3V3_IN","VREF_EXT","GND"),1):
        add("#FLG0"+str(j),"main","flag","PWR_FLAG",{1:net},(147.32+33.02*j,109.22),None,"")
    for i,loc in enumerate(((42,39),(128,39),(42,113),(128,113)),1):
        add("H"+str(i),"main","hole","MountingHole",{},(142.24+i*27.94,171.45),loc,"")
    for index,bank in enumerate(("A","B")):
        y=YB[bank]
        sig=lambda i:f"{bank}{i}_ADC"
        raw=lambda i:f"{bank}{i}_IN"
        add("J"+str(index+2),bank,"in",bank+"_ANALOG_INPUTS",
            {p:("GND" if p%2 else raw((p-2)//2)) for p in range(1,17)},(35.56,119.38),(47,y),MPN["in"])
        d={1+i:sig(i) for i in range(8)}
        d.update({9:"GND",10:"CS_"+bank+"_N",11:"SPI_MOSI",12:"DO_"+bank,13:"SPI_SCLK",14:"GND",15:"VREF_EXT",16:"3V3_IN"})
        add("U"+str(index+1),bank,"dip","MCP3208-CI/P",d,(318.77,96.52),(75,y),MPN["dip"])
        for i in range(8):
            n=100*(index+1)+i+1
            x=101.60+(i//4)*93.98
            sy=61.0+(i%4)*35.56
            sy=round(sy/1.27)*1.27
            add("R"+str(n),bank,"r","47R",{1:raw(i),2:sig(i)},(x,sy),(57,y+i*2.54),MPN["47R"])
            add("C"+str(n),bank,"c","2.2n",{1:sig(i),2:"GND"},(x+20.32,sy+7.62),(64+i%2*4,y+i*2.54+1.27),MPN["2.2n"])
        for j,(net,py) in enumerate((("3V3_IN",y),("VREF_EXT",y+2.54)),1):
            add("C"+str(10*(index+1)+j),bank,"c","100n",{1:net,2:"GND"},
                (284.48+j*27.94,157.48),(86.60,py),MPN["100n"])
        add("R"+str(10*(index+1)),bank,"r","10k",{1:"CS_"+bank+"_N",2:"3V3_IN"},(281.94,190.5),(86.60,y+15.24-1.27),MPN["10k"])
    return p

def load_symbols(share):
    out={}
    for fam,key in FAM.items():
        lib,name=key.split(":")
        source=(share/"symbols"/(lib+".kicad_sym")).read_text("utf8")
        m=re.search(r'^\t\(symbol "'+re.escape(name)+r'"\n.*?^\t\)',source,re.M|re.S)
        if not m: raise ValueError(key)
        body=m[0].replace('(symbol "'+name+'"','(symbol "'+key+'"',1)
        pins={}
        for p in block(body,"pin",3):
            part=p[0]
            x,y,angle=map(float,re.search(r"\(at ([-\d.]+) ([-\d.]+) (\d+)\)",part).groups())
            num=re.search(r'\(number "([^"]+)"',part)[1]
            pins[num]=(x,-y,angle)
        out[fam]=body,pins
    return out

def sheet_uuid(sheet): return uid("sheet:"+sheet)
def sch_write(dest,parts,syms,sheet):
    serial=[]
    def u(): serial.append(None);return q(uid(f"sch:{sheet}:{len(serial)}"))
    items=[]
    def notes(s,x,y,size=1.5):
        items.append(f'(text {q(s)} (at {xy(x,y)} 0)(effects(font(size {size} {size}))(justify left bottom))(uuid {u()}))')
    def wire(a,b):
        if math.dist(a,b)<0.00001:return
        items.append(f'(wire(pts(xy {xy(*a)})(xy {xy(*b)}))(stroke(width 0)(type default))(uuid {u()}))')
    def label(net,pt,direction):
        items.append(f'(global_label {q(net)} (shape bidirectional)(at {xy(*pt)} {direction})(effects(font(size 1 1))(justify {"right" if direction in (180,270) else "left"}))(uuid {u()}))')
    sheetpath="/"+ROOT+("" if sheet=="main" else "/"+sheet_uuid(sheet))
    uses=set()
    for ref,c in parts.items():
        if c["sheet"]!=sheet:continue
        f=c["family"];uses.add(f)
        x,y=c["sc"]; inp=c["pins"]; geometry=syms[f][1]; rot=90 if f=="r" else 0
        pos={}
        for k,(dx,dy,a) in geometry.items():
            # KiCad schematic instance uses counterclockwise rotation in model coordinates.
            rx,ry=(dy,-dx) if rot==90 else (dx,dy)
            angle=int((a+rot)%360); pos[k]=(x+rx,y+ry,angle)
        if set(inp)!=set(geometry):raise ValueError((ref,inp,geometry))
        path=q(sheetpath)
        def prop(k,v,xx,yy,hide=False):
            return f'(property {q(k)} {q(v)} (at {xy(xx,yy)} 0)'+('(hide yes)' if hide else '')+'(effects(font(size 1.05 1.05))))'
        fx,fy={"dip":(0,-19),"in":(0,-16),"host":(0,-11),"flag":(0,-6),"hole":(0,-5),"c":(4.7,-1.4),"r":(0,-4)}[f]
        props=prop("Reference",ref,x+fx,y+fy,f=="flag")+prop("Value",c["value"],x+fx,y+fy+1.65,f=="flag")
        props+=prop("Footprint",F.get(f,""),x,y,True)+prop("Datasheet","",x,y,True)+prop("MPN",c["mpn"],x,y,True)
        pins="".join(f'(pin {q(k)}(uuid {q(uid(ref+":pin:"+k))}))' for k in pos)
        items.append(f'(symbol(lib_id {q(FAM[f])})(at {xy(x,y)} {rot})(unit 1)(in_bom {"no" if f in ("flag","hole") else "yes"})(on_board {"no" if f=="flag" else "yes"})(in_pos_files {"no" if f in ("hole","flag") else "yes"})(dnp no)(uuid {q(uid(ref))}){props}{pins}(instances(project {q(STEM)}(path {path}(reference {q(ref)})(unit 1)))))')
        for k,(px,py,a) in pos.items():
            if f=="c" and int(ref[1:])>=100:
                # Show the actual tee at the filtered node inside each channel cell.
                if k=="1":continue
            if f=="r" and int(ref[1:])>=100 and k=="2":
                j=(x+20.32,y);end=(x+27.94,y)
                wire((px,py),j);wire(j,end);label(inp[k],end,0)
                cap=parts["C"+ref[1:]]; ox,oy,_=syms["c"][1]["1"]; wire(j,(cap["sc"][0]+ox,cap["sc"][1]+oy))
                items.append(f'(junction(at {xy(*j)})(diameter 0)(color 0 0 0 0)(uuid {u()}))');continue
            # For stacked ground header pins, individual labels are explicit, no hidden pin aliases.
            dx,dy={0:(-1,0),180:(1,0),90:(0,1),270:(0,-1)}[a]
            if f=="flag": dx,dy=0,1
            end=(px+dx*5.08,py+dy*5.08)
            wire((px,py),end);label(inp[k],end,180 if dx<0 else 0)
    if sheet=="main":
        notes("CIRCUITDECK-16   /   16-CHANNEL SPI ACQUISITION",35.56,25.4,3)
        notes("J1: host-supplied 3.3 V logic and external 2.5 V reference. Grounds common. No 5 V inputs.",35.56,33.02)
        notes("Independent ADC data outputs; two active-low bank selects. Chip-select pull-ups keep converters idle.",35.56,40.64)
        for j,bank in enumerate(("A","B")):
            xx,yy=35.56+j*81.28,139.7
            items.append(f'(sheet(at {xy(xx,yy)})(size 60.96 20.32)(stroke(width 0.2)(type solid))(fill(color 0 0 0 0))(uuid {q(sheet_uuid(bank))})(property "Sheetname" "Bank_{bank}" (at {xy(xx,yy-1.27)} 0)(effects(font(size 1.27 1.27))(justify left bottom)))(property "Sheetfile" "Bank_{bank}.kicad_sch"(at {xy(xx,yy+21.59)} 0)(effects(font(size 1.27 1.27))(justify left top)))(instances(project {q(STEM)}(path "/{ROOT}"(page "{j+2}")))))')
    else:
        notes("ANALOG BANK "+sheet+"   /   EIGHT CONDITIONED INPUTS",22.86,22.86,3)
        notes("Each input: 47 ohm series isolation, 2.2 nF shunt sampling reservoir. External anti-alias filtering is application-specific.",22.86,30.48)
        notes("U: 12-bit successive-approximation ADC. CS high standby. 250 kHz initial SPI target; verify acquisition and INL on hardware.",22.86,38.1)
    root=ROOT if sheet=="main" else uid("page:"+sheet)
    lib="\n".join(syms[f][0] for f in sorted(uses))
    data=f'(kicad_sch(version 20250114)(generator eeschema)(uuid "{root}")(paper "A3")(title_block(title "CircuitDeck-16")(rev "A")(company "CubeIT")(comment 1 "Muzammil Alam | ALAM CAD"))(lib_symbols\n{lib}\n)'+"\n".join(items)
    if sheet=="main":data+='(sheet_instances(path "/"(page "1")))'
    return text_file(dest/((STEM if sheet=="main" else "Bank_"+sheet)+".kicad_sch"), data+')')

def pcb_write(dest,parts,share):
    names=sorted({n for c in parts.values() for n in c["pins"].values()})
    ni={name:i+1 for i,name in enumerate(names)}
    pads={}; features=[]; route=[]; sp=defaultdict(list)
    decl=["(0 \"F.Cu\" signal)","(4 \"In1.Cu\" power)","(6 \"In2.Cu\" power)","(2 \"B.Cu\" signal)",
          '(9 "F.Adhes" user "F.Adhesive")','(11 "B.Adhes" user "B.Adhesive")','(13 "F.Paste" user)','(15 "B.Paste" user)',
          '(5 "F.SilkS" user "F.Silkscreen")','(7 "B.SilkS" user "B.Silkscreen")','(1 "F.Mask" user)','(3 "B.Mask" user)',
          '(17 "Dwgs.User" user "User.Drawings")','(19 "Cmts.User" user "User.Comments")','(21 "Eco1.User" user "User.Eco1")',
          '(23 "Eco2.User" user "User.Eco2")','(25 "Edge.Cuts" user)','(27 "Margin" user)','(31 "F.CrtYd" user "F.Courtyard")',
          '(29 "B.CrtYd" user "B.Courtyard")','(35 "F.Fab" user)','(33 "B.Fab" user)']
    stack=[]
    for layer,ty,t in [("F.Cu","copper",.035),("dielectric 1","prepreg",.2104),("In1.Cu","copper",.0152),
                       ("dielectric 2","core",1.065),("In2.Cu","copper",.0152),("dielectric 3","7628 prepreg",.2104),("B.Cu","copper",.035)]:
        d=f'(layer {q(layer)}(type {q(ty)})(thickness {t})'
        if ty!="copper":d+='(material "7628 FR4")' if "prepreg" in ty else '(material "FR4")'
        stack.append(d+')')
    for ref,c in parts.items():
        f=c['family']
        if f=="flag":continue
        lib,name=F[f].split(":")
        text=(share/"footprints"/(lib+".pretty")/(name+".kicad_mod")).read_text("utf8")
        text=text.replace('(footprint '+q(name),'(footprint '+q(F[f]),1)
        text=re.sub(r'(?m)^\t\((?:version|generator|generator_version) [^\n]+\)\n',"",text)
        path=("/"+sheet_uuid(c["sheet"]) if c["sheet"]!="main" else "")+"/"+uid(ref)
        xx,yy=c["bc"]
        text=text.replace('(layer "F.Cu")', f'(layer "F.Cu")(uuid "{uid("pcb:"+ref)}")(at {xy(xx,yy)})(path {q(path)})(sheetname {q("/" if c["sheet"]=="main" else "/Bank_"+c["sheet"]+"/")})(sheetfile {q((STEM if c["sheet"]=="main" else "Bank_"+c["sheet"])+".kicad_sch")})',1)
        text=text.replace('(property "Reference" "REF**"','(property "Reference" '+q(ref),1)
        text=text.replace('(property "Reference" '+q(ref)+'\n','(property "Reference" '+q(ref)+'\n\t\t(hide yes)\n',1)
        text=re.sub(r'\(property "Value" "[^"]*"',lambda _: '(property "Value" '+q(c["value"]), text,count=1)
        attr=""
        if f=="hole":
            # Upstream mechanical library already carries board_only/exclude flags; keep it schematic linked.
            text=text.replace(" board_only","")
            if 'exclude_from_bom' not in text: attr="(attr exclude_from_pos_files exclude_from_bom)"
        tail=[]
        for i, m in enumerate(block(text,'pad')):
            b=m[0]
            num=re.search(r'\(pad "([^"]*)"',b)[1]
            pa=re.search(r'\(at ([-\d.]+) ([-\d.]+)',b)
            u=q(uid(f"{ref}:pad:{num}:{i}"))
            nt=c["pins"].get(num)
            extra=f' (uuid {u})'+(f' (net {ni[nt]} {q(nt)})' if nt else '')
            if num:pads[ref,num]=(xx+float(pa[1]),yy+float(pa[2]))
            tail.append((m.start(),m.end(),b[:-1]+extra+")"))
        for a,b,v in reversed(tail):text=text[:a]+v+text[b:]
        # Stable IDs for library graphic primitives, including reference/value fields.
        for kind in ('fp_line','fp_arc','fp_circle','fp_rect','fp_poly','fp_text','property'):
            tail=[]
            for j,m in enumerate(block(text,kind)):
                if "(uuid " not in m[0]:
                    tail.append((m.start(),m.end(),m[0][:-1]+f' (uuid "{uid(f"{ref}:{kind}:{j}")}"))'))
            for a,b,v in reversed(tail):text=text[:a]+v+text[b:]
        mpn=f'(property "MPN" {q(c["mpn"])}(at 0 0)(layer "F.Fab")(hide yes)(uuid "{uid(ref+":mpn")}")(effects(font(size 1 1)(thickness 0.15))))'
        features.append(text.rstrip()[:-1]+attr+mpn+")")
    def part(ref,n): return pads[ref,str(n)]
    def trace(net,layer,pts,width=None):
        width=width or (.4 if net in ("3V3_IN","GND","VREF_EXT") else .24)
        for a,b in zip(pts,pts[1:]):
            if math.dist(a,b)<1e-5:continue
            ii=uid(f"track:{len(route)}:{net}")
            route.append(f'(segment(start {xy(*a)})(end {xy(*b)})(width {width})(layer {q(layer)})(net {ni[net]})(uuid "{ii}"))')
    def via(net,pt):
        route.append(f'(via(at {xy(*pt)})(size 0.7)(drill 0.35)(layers "F.Cu" "B.Cu")(net {ni[net]})(uuid "{uid(f"via:{len(route)}:{net}")}"))')
    def trunk(net,y):sp[net].append(y)
    def silk(txt,x,y,size=1.0):
        features.append(f'(gr_text {q(txt)}(at {xy(x,y)})(layer "F.SilkS")(uuid "{uid("silk:"+txt+":"+xy(x,y))}")(effects(font(size {size} {size})(thickness {max(.15,round(size*.15,2))}))))')
    for ib,b in enumerate(("A","B")):
        y=YB[b]; u="U"+str(ib+1); jref="J"+str(ib+2)
        for i in range(8):
            num=100*(ib+1)+i+1; r="R"+str(num);c="C"+str(num)
            net=f"{b}{i}_ADC"; iy=y+2.54*i
            trace(f"{b}{i}_IN","F.Cu",[part(jref,2*i+2),part(r,1)])
            x=part(c,1)[0]
            trace(net,"F.Cu",[part(r,2),(x,iy),part(u,i+1)])
            trace(net,"F.Cu",[(x,iy),part(c,1)])
            gp=part(c,2);gv=(gp[0]+1.25,gp[1])
            trace("GND","F.Cu",[gp,gv]);via("GND",gv)
            silk(f"{b}{i}",44.35,iy,.9)
        for k,net in parts[u]["pins"].items():
            if int(k)<9 or net=="GND":continue
            p=part(u,k); v=(SPINE[net],p[1]);trace(net,"B.Cu",[p,v]);via(net,v);trunk(net,v[1])
        for ix,pin in enumerate((16,15),1):
            c=f"C{10*(ib+1)+ix}";net=parts[u]["pins"][str(pin)]
            trace(net,"F.Cu",[part(u,pin),part(c,1)])
            gp=part(c,2);gv=(gp[0]+1.2,gp[1]+1.05);trace("GND","F.Cu",[gp,gv]);via("GND",gv)
        r="R"+str(10*(ib+1));cp=part(u,10);rp=part(r,1)
        trace("CS_"+b+"_N","F.Cu",[cp,(rp[0]-1.27,cp[1]),rp])
        p=part(r,2);v=(SPINE["3V3_IN"],p[1]);trace("3V3_IN","F.Cu",[p,v]);via("3V3_IN",v);trunk("3V3_IN",v[1])
        silk("BANK "+b+"   /   INPUTS",52,y-5.0,1.1);silk(u+"  MCP3208",78.7,y-4.0,1)
        silk("G   S",48.3,y+20.1,.9)
    for k,n in HOST.items():
        if n=="GND":continue
        p=part("J1",k)
        if k%2:
            v=(SPINE[n],p[1]);trace(n,"B.Cu",[p,v])
        else:
            yp=p[1]+1.27; edge=(127.3,yp)
            trace(n,"F.Cu",[p,(126.03,p[1]),edge]);via(n,edge)
            v=(SPINE[n],yp);trace(n,"B.Cu",[edge,v])
        via(n,v);trunk(n,v[1])
    for ref,net,pin in [("C50","3V3_IN",1),("C51","VREF_EXT",9)]:
        pp=part("J1",pin);cp=part(ref,1)
        trace(net,"F.Cu",[pp,(cp[0],pp[1]),cp])
        gp=part(ref,2);gv=(gp[0]+1.30,gp[1]);trace("GND","F.Cu",[gp,gv]);via("GND",gv)
    for n,ys in sp.items():
        trace(n,"In2.Cu",[(SPINE[n],y) for y in sorted(set(ys))])
    # Keep branding independent and addressable by UUID for native editor QA.
    silk("ALAM CAD",66,40.5,2.6);silk("CIRCUITDECK-16",103,40.5,2.4)
    silk("Muzammil Alam",75,112,1.45);silk("CubeIT",99,112,1.45)
    silk("DUAL 12-BIT ADC   |   REV A",104,45.5,1)
    silk("J1   SPI HOST",123,65.3,1);silk("3V3 / 2V5 REF",122,91.9,.9)
    silk("INPUT RANGE: 0 TO VREF",58,80,1)
    for j,t in enumerate(("J1  /  HOST PINOUT   (TOP VIEW)","1  3V3_IN     |    2  GND","3  SCLK       |    4  MOSI","5  DO_A       |    6  CS_A_N","7  DO_B       |    8  CS_B_N","9  VREF_EXT   |   10  GND")):
        silk(t,106,69+1.72*j,.85)
    features.append(f'(gr_rect(start 38 35)(end 132 117)(stroke(width 0.05)(type default))(fill none)(layer "Edge.Cuts")(uuid "{uid("edge")}"))')
    ground=f'(zone(net {ni["GND"]})(net_name "GND")(layer "In1.Cu")(uuid "{uid("ground-plane")}")(hatch edge 0.5)(connect_pads yes(clearance 0.25))(min_thickness 0.25)(fill yes(thermal_gap 0.4)(thermal_bridge_width 0.4))(polygon(pts(xy 38.4 35.4)(xy 131.6 35.4)(xy 131.6 116.6)(xy 38.4 116.6))))'
    header='(kicad_pcb(version 20250513)(generator pcbnew)(general(thickness 1.6))(paper "A4")(title_block(title "CircuitDeck-16")(rev "A")(company "CubeIT")(comment 1 "Muzammil Alam | ALAM CAD"))'
    header+='(layers'+" ".join(decl)+')(setup(stackup'+" ".join(stack)+')(pad_to_mask_clearance 0))'
    nets='(net 0 "")'+' '.join(f'(net {i} {q(net)})' for net,i in ni.items())
    text_file(dest/(STEM+".kicad_pcb"),header+nets+"\n"+"\n".join(features+route+[ground,ground.replace('(layer "In1.Cu")','(layer "In2.Cu")').replace(uid("ground-plane"),uid("mixed-plane")),ground.replace('(layer "In1.Cu")','(layer "B.Cu")').replace(uid("ground-plane"),uid("back-plane"))])+")")
    return {"new_design":"CircuitDeck-16","pcb_nets":len(ni),"placed_footprints":len(parts)-3,
            "branding_text_kiid":uid("silk:ALAM CAD:"+xy(66,40.5)),"hole_H1_kiid":uid("pcb:H1")}

def generate(share,dest):
    if dest.exists():raise ValueError("Output must be new")
    dest.mkdir(parents=True)
    parts=manifest(); syms=load_symbols(share)
    rules={"min_clearance":.2,"min_copper_edge_clearance":.35,"min_hole_clearance":.25,"min_hole_to_hole":.28,
           "min_track_width":.23,"min_through_hole_diameter":.30,"min_via_annular_width":.15,
           "min_via_diameter":.65,"min_text_height":.85,"min_text_thickness":.13,"min_silk_clearance":.12}
    project={"meta":{"filename":STEM+".kicad_pro","version":3},"erc":{"rule_severities":{k:"warning" for k in ("single_global_label","four_way_junction","simulation_model_issue","footprint_filter")}},"board":{"design_settings":{"rules":rules,"rule_severities":{k:"warning" for k in ("missing_courtyard","track_not_centered_on_via","tuning_profile_track_geometries","footprint_filters_mismatch","footprint_type_mismatch")}}}}
    text_file(dest/(STEM+".kicad_pro"),json.dumps(project,indent=2))
    # Project-local mapping also works in the human editor; inherited global lookup is not required.
    for kind,ids,vr,ext in (("fp",F.values(),"FOOTPRINT",".pretty"),("sym",FAM.values(),"SYMBOL",".kicad_sym")):
        libs=sorted({f.split(":")[0] for f in ids});var="KICAD11_"+vr+"_DIR"
        entries=[f'  (lib (name "{n}")(type "KiCad")(uri "${{{var}}}/{n}{ext}")(options "")(descr ""))' for n in libs]
        text_file(dest/(kind+"-lib-table"),"("+kind+"_lib_table\n  (version 7)\n"+"\n".join(entries)+"\n)")
    for s in ("main","A","B"):sch_write(dest,parts,syms,s)
    stats=pcb_write(dest,parts,share)
    text_file(dest/(STEM+".kicad_dru"),"""(version 1)
(rule "Signal width floor" (constraint track_width (min 0.23mm)))
(rule "Power and reference width floor" (condition "A.NetName == '3V3_IN' || A.NetName == 'VREF_EXT' || A.NetName == 'GND'") (constraint track_width (min 0.38mm)))
""")
    text_file(dest/"design-intent.json",json.dumps({"metadata":stats,"parts":parts},indent=2))
    return stats


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--share",required=True,type=Path)
    ap.add_argument("--out",required=True,type=Path)
    a=ap.parse_args();print(json.dumps(generate(a.share.resolve(),a.out.resolve()),indent=2))
