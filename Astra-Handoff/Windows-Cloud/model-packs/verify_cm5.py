"""Read-only installed CLI smoke of the exact stock CM5 project in private scratch.
The input directory is a trusted source fixture, not arbitrary untrusted projects.
"""
import argparse, collections, hashlib, json, os
from pathlib import Path
import re, shutil, struct, subprocess

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--source',type=Path, required=True)
    ap.add_argument('--cli',type=Path, required=True)
    ap.add_argument('--root',type=Path, required=True)
    ap.add_argument('--out',type=Path, required=True)
    a=ap.parse_args();source=a.source.resolve();cli=a.cli.resolve(strict=True);models=a.root.resolve(strict=True)
    w=a.out.absolute();w.mkdir(exist_ok=False);fixture=w/'project';fixture.mkdir()
    board=source/'CM5_MINIMA_3.kicad_pcb'; raw=board.read_bytes(); text=raw.decode()
    digest=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\x00'+raw).hexdigest()
    # Pinned Git blob uses LF, even on Windows autocrlf checkouts.
    canonical=raw.replace(b'\r\n',b'\n')
    git_sha=hashlib.sha1(b'blob '+str(len(canonical)).encode()+b'\x00'+canonical).hexdigest()
    if git_sha!='9fd87f0c83559df127877617699efcb1449265ee':
        raise ValueError('Use the official pinned cm5_minima fixture, not a user/ECO board')
    shutil.copyfile(board,fixture/board.name)
    pro=board.with_suffix('.kicad_pro');shutil.copyfile(pro,fixture/pro.name)
    expected=collections.defaultdict(list); labelsets=collections.defaultdict(set); no_decl=[]; rows=[]
    for x in re.split(r'(?m)^\t\(footprint ',text.replace('\r\n','\n'))[1:]:
        body=x.split('\n\t)',1)[0];ref=re.search(r'\(property "Reference" "([^"]+)"',body)[1]
        ms=re.findall(r'\(model\s+"([^"]+)"(.*?)\n\t\t\)',body,re.S)
        if not ms:no_decl.append(ref)
        for n,c in ms:
            hidden='(hide yes)' in c
            if re.match(r'\$\{KICAD[89]_3DMODEL_DIR}/',n):
                rel=n.split('/',1)[1];kind='official'; present=(models/rel).is_file(); label=rel
            elif n.startswith('$'+'{KIPRJMOD}/'):
                rel=n.split('/',1)[1];kind='project';label=rel
                src=source/rel
                if src.resolve(strict=True).parent.is_relative_to(source) and (fixture/rel).resolve().is_relative_to(fixture):
                    (fixture/rel).parent.mkdir(exist_ok=True,parents=True)
                    if not (fixture/rel).exists(): shutil.copyfile(src,fixture/rel)
                else:raise ValueError('Path escaping fixture')
                present=(fixture/rel).is_file()
            else:
                kind='third-party-env' if n.startswith('$') else 'foreign-absolute'
                present=False;label=n.split('/')[-1]  # never dereference external or original absolute paths
            labelsets[kind].add(label)
            expected[kind].append((ref,hidden,present));rows.append((kind,ref,label,hidden,present))
    assert len(rows)==77
    env=os.environ.copy()
    for k in ('HOME','USERPROFILE','APPDATA','LOCALAPPDATA','KICAD_CONFIG_HOME','KICAD_CACHE_HOME','KICAD_DOCUMENTS_HOME'):
        z=w/k.lower();z.mkdir();env[k]=str(z)
    env.update(KICAD11_3DMODEL_DIR=str(models),KICAD_3RD_PARTY=str(w/'no-external-parts'),KICAD9_3RD_PARTY=str(w/'no-external-parts'))
    p=w/'assembled.glb'
    rc=subprocess.run([str(cli),'pcb','export','glb','--subst-models','-o',str(p),str(fixture/board.name)],cwd=fixture,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=240)
    if rc.returncode: raise RuntimeError(rc.stdout.decode(errors='replace')[-1000:])
    raw=p.read_bytes();magic,ver,sz,jlen,tag=struct.unpack_from('<4sIII4s',raw)
    assert (magic,ver,sz,tag)==(b'glTF',2,len(raw),b'JSON')
    g=json.loads(raw[20:20+jlen]);nodes=[n['name'] for n in g['nodes'] if 'name' in n]
    known={ref for _,ref,_,_,_ in rows}; refs=sorted(set(nodes)&known)
    # Count visible geometry-bearing component placement nodes in the scene, not just file declarations or logs.
    scene=g['scenes'][g.get('scene',0)]['nodes'];reachable=set()
    def traverse(i):
        if i in reachable:return
        reachable.add(i)
        for kid in g['nodes'][i].get('children',[]):traverse(kid)
    for i in scene:traverse(i)
    def geometry(i):
        n=g['nodes'][i]
        if 'mesh' in n and any('POSITION' in prim.get('attributes',{}) and g['accessors'][prim['attributes']['POSITION']]['count']>0 for prim in g['meshes'][n['mesh']]['primitives']):return True
        return any(geometry(c) for c in n.get('children',[]))
    geometry_refs=sorted({g['nodes'][i].get('name') for i in reachable if g['nodes'][i].get('name') in known and geometry(i)})
    summary={k:{'declarations':len(v),'unique_paths':len(labelsets[k]),
                 'visible_declarations':sum(not h for _,h,_ in v),'exact_files_present':sum(present for _,_,present in v),
                 'geometry_ref_names':sorted({ref for ref,hidden,present in v if not hidden and ref in geometry_refs})} for k,v in expected.items()}
    info={'board_git_blob':git_sha,'total_footprints':112,'no_declaration':len(no_decl),'total_declarations':len(rows),'categories':summary,
          'glb_bytes':len(raw),'glb_meshes':len(g['meshes']),'glb_total_nodes':len(g['nodes']),'reachable_component_ref_nodes_with_geometry':len(geometry_refs),
          'loaded_designators':geometry_refs,'unproven_visible_designators':sorted({ref for _,ref,_,hidden,_ in rows if not hidden}-set(geometry_refs)),
          'not_a_claim':'Distinct footprint reference can have several declared models; one rendered node does not prove every model for that ref.'}
    (w/'model-coverage.json').write_text(json.dumps(info,indent=2)+'\n',encoding='utf8')
    print(json.dumps({k:v for k,v in info.items() if k not in ('loaded_designators','categories')}))
if __name__=='__main__':main()
