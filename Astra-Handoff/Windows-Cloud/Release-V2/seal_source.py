"""Write the release recipe lock to a NEW CI staging directory using an already committed source checkout.

Never calls a network API, trusts a mutable branch name, modifies a source checkout, or pushes.
"""
import argparse, json, pathlib, re, subprocess
REPO='https://github.com/Omnicode786/alam-cad-windows-build.git'
BRANCH='alam-cad-v2'
BASE='1f667ac525d6b29f66e28f75daefec7ee619c571'
REQUIRED=('CMakeLists.txt','LICENSE.README','include/alam_cad_branding.h','pcbnew/render_job_raster.h',
          'resources/alam-brand/verify.py','Astra-Handoff/ALAM-CAD-BRANDING-V2-FILES.json',
          'Astra-Handoff/Windows-Cloud/model-packs/provision.py','Astra-Handoff/Windows-Cloud/model-packs/official-models.json',
          'Astra-Handoff/Windows-Cloud/model-packs/official-cm5.json','Astra-Handoff/Windows-Cloud/model-packs/README.md',
          'alam-cad/mcp_stdio/server.py','alam-cad/mcp_stdio/requirements-win-py312.lock','Astra-Handoff/CAPABILITY-REGISTER.json',
          '3d-viewer/3d_rendering/raytracing/render_3d_raytrace_ram.h','common/jobs/job_export_pcb_3d.cpp',
          'qa/tests/common/test_job_export_pcb_3d.cpp','pcbnew/exporters/gerber_jobfile_writer.cpp',
          'alam-cad/editing/native_silk_v2.cpp','alam-cad/editing/fixture_v3_transport.py',
          'alam-cad/editing/placement_policy_v3.h','alam-cad/agent_workflow/policy.py',
          'alam-cad/agent_workflow/test_policy.py','alam-cad/benchmarks/alam-four-layer/check.py',
          'alam-cad/benchmarks/alam-four-layer/project/CircuitDeck-16.kicad_pcb',
          'alam-cad/mcp_stdio/model_coverage.py','resources/alam-brand/pcb-macro-master.png')
def one(repo,*args):
    return subprocess.check_output(['git','-C',str(repo),*args])
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',required=True,type=pathlib.Path,help='reviewed Git object database containing exact integrated source commit')
    p.add_argument('--commit',required=True,help='40-character full hex SHA of reviewed complete public source snapshot, not a branch')
    p.add_argument('--output',required=True,type=pathlib.Path,help='new file, not an existing template/lock');a=p.parse_args()
    if not re.fullmatch('[0-9a-f]{40}',a.commit) or a.commit==40*'0':p.error('full reviewed nonzero SHA required')
    if one(a.source,'cat-file','-t',a.commit).strip()!=b'commit':p.error('not a source commit')
    tree=one(a.source,'rev-parse',a.commit+'^{tree}').decode().strip()
    for path in REQUIRED:
        if one(a.source,'cat-file','-t',a.commit+':'+path).strip()!=b'blob':raise ValueError(path)
    tracked=set(one(a.source,'ls-tree','-r','--name-only',a.commit).decode().splitlines())
    if len(tracked)<21000:raise ValueError('Not the complete source')
    for f in sorted(tracked):
        if (f.startswith('alam-cad/') and (f.endswith(('.db','.db-wal','.db-shm','.sqlite','.sqlite3','.pyc','.pem','.pfx','.env')) or
                any(x in f.split('/') for x in ['__pycache__','.venv','journals']))):
            raise ValueError('Private/generated runtime material must not be staged: '+f)
    doc={'schema':1,'repo':REPO,'branch':BRANCH,'upstream':BASE,'commit':a.commit,'tree':tree,
         'source_files':len(tracked)}
    with a.output.open('x',encoding='utf8',newline='\n') as fp:json.dump(doc,fp,indent=2);fp.write('\n')
    print('Sealed full source',a.commit,'tree',tree,'tracked paths',len(tracked))
if __name__=='__main__':main()
