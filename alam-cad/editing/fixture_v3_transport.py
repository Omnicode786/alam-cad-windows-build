# SPDX-License-Identifier: GPL-3.0-or-later
"""Transport for the operator-launched placement QA fixture only. No generic public RPC tool."""
import ctypes as C
from ctypes import wintypes as W
import hashlib, json, os, re, shutil, subprocess, tempfile, uuid
from pathlib import Path

ITEM="41f58f26-69b2-4013-9ced-ce45d37609b2"
BOARD="placement_v3_fixture.kicad_pcb"
FIX=Path(__file__).resolve().parent/"fixtures/placement_v3"
FIX_DIGEST={
    BOARD:"83c6296e8b1e66799211d4742d142b7398aaf299ce5de78a4e07dd3a3049a6f5",
    "placement_v3_fixture.kicad_pro":"ca3d163bab055381827226140568f3bef7eaac187cebd76878e0b63e9e442356",
    "fp-lib-table":"efa6989930321371ff6f8bebd05e0fa8c628750c3ce8b9b309e52dea6e4c7b91",
    "ALAM_QA.pretty/ReviewMarker.kicad_mod":"7a9b56c12d78e31425dee976a1c3cecfec6037619e4da8853f4896a88fdab7d4"}
class Stop(Exception): pass
def need(ok,msg):
    if not ok: raise Stop(msg)
def digest(b):return hashlib.sha256(b).hexdigest()
def hashfile(p):
    h=hashlib.sha256()
    with p.open("rb") as fd:
        for block in iter(lambda:fd.read(1<<20),b""):h.update(block)
    return h.hexdigest()
def load(p):
    need(p.is_absolute() and p.is_file() and p.stat().st_size<8192,'invalid local operator settings')
    return json.loads(p.read_bytes())
def plain(p):
    need(p.is_absolute() and not str(p).startswith(("//","\\\\")) and p.resolve()==p,"local ordinary path required")
    return p
def config(path):
    c=load(plain(path)); need(set(c)=={"bin","pcbnew_sha256","kiface_sha256","nng_sha256","descriptor","descriptor_sha256"},"invalid pins")
    b=plain(Path(c["bin"])); d=plain(Path(c["descriptor"]))
    for p,key in [(b/"pcbnew.exe","pcbnew_sha256"),(b/"_pcbnew.dll","kiface_sha256"),(b/"nng.dll","nng_sha256"),(d,"descriptor_sha256")]:
        need(plain(p).is_file() and bool(re.fullmatch(r"[0-9a-f]{64}",c[key])) and hashfile(p)==c[key],"build or descriptor not pinned")
    return b,d
def fixture(root):
    for rel,sha in FIX_DIGEST.items():
        p=plain(root/rel)
        need(p.is_file() and p.stat().st_size<16384 and digest(p.read_bytes().replace(b"\r\n",b"\n"))==sha,"fixture differs")
def launch(cfg):
    need(os.name=="nt","Windows editor required")
    b,_=config(cfg); fixture(FIX)
    root=Path(tempfile.mkdtemp(prefix="ALAM-native-placement-v3-")).resolve()
    project=root/"fixture"; project.mkdir()
    for rel in FIX_DIGEST:
        p=project/rel;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(FIX/rel,p)
    fixture(project)
    temp=root/"ipc"; temp.mkdir(); profile=root/"config"; profile.mkdir(); version=profile/"11.0";version.mkdir()
    (version/"kicad_common.json").write_text(json.dumps({"api":{"enable_server":True}}),encoding="utf-8")
    env=dict(os.environ,TEMP=str(temp),TMP=str(temp),KICAD_CONFIG_HOME=str(profile),
             ALAM_CAD_V3_REVIEW_BOARD=str(project/BOARD),ALAM_CAD_V3_REVIEW_FOOTPRINT=ITEM)
    env.pop("KICAD_API_SOCKET",None);env.pop("KICAD_API_TOKEN",None)
    p=subprocess.Popen([str(b/"pcbnew.exe"),str(project/BOARD)],cwd=project,env=env,
                       stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    binding=root/"binding.json";binding.write_text(json.dumps({"pid":p.pid,"client":"alam-placement-qa-"+uuid.uuid4().hex}),encoding="ascii")
    return binding
def proc(p,pid):
    k=C.WinDLL("kernel32",use_last_error=True)
    k.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD];k.OpenProcess.restype=W.HANDLE
    k.QueryFullProcessImageNameW.argtypes=[W.HANDLE,W.DWORD,W.LPWSTR,C.POINTER(W.DWORD)]
    k.CloseHandle.argtypes=[W.HANDLE]
    h=k.OpenProcess(0x1000,False,pid);need(h,"bound editor process not running")
    try:
        out=C.create_unicode_buffer(32768);n=W.DWORD(len(out))
        need(k.QueryFullProcessImageNameW(h,0,out,C.byref(n)) and Path(out.value).resolve()==p,"editor image mismatch")
    finally:k.CloseHandle(h)
def wire(m):return m.SerializeToString(deterministic=True)
class Channel:
    def __init__(self,cfg,binding):
        need(os.name=="nt","Windows editor required")
        from google.protobuf import descriptor_pb2, descriptor_pool
        self.bin,d=config(cfg); self.root=plain(binding).parent
        need(binding.name=="binding.json" and self.root.name.startswith("ALAM-native-placement-v3-")
             and self.root.parent==Path(tempfile.gettempdir()).resolve(),"unexpected binding directory")
        c=load(binding); self.pid=c["pid"]; self.client=c["client"]
        need(type(self.pid) is int and 0<self.pid<=4294967295 and re.fullmatch(r"alam-placement-qa-[0-9a-f]{32}",self.client),"bad binding")
        proc(self.bin/"pcbnew.exe",self.pid); self.project=self.root/"fixture";fixture(self.project)
        self.pool=descriptor_pool.DescriptorPool();need(d.stat().st_size<4000000,"descriptor too large")
        for f in descriptor_pb2.FileDescriptorSet.FromString(d.read_bytes()).file:self.pool.Add(f)
        self.M("kiapi.board.commands.ReviewFootprintResultV3")
        self.token="";self.s=C.c_uint32();self.closed=False
        i=C.c_int; u=C.c_uint32; z=C.c_size_t; p=C.c_void_p; s=C.c_char_p; u64=C.c_uint64
        self.n=C.CDLL(str(self.bin/"nng.dll"),winmode=0x100|0x800)
        specs=[("nng_req0_open",i,[C.POINTER(u)]),("nng_close",i,[u]),("nng_socket_set_ms",i,[u,s,i]),
               ("nng_socket_set_size",i,[u,s,z]),("nng_dial",i,[u,s,p,i]),("nng_send",i,[u,p,z,i]),
               ("nng_recvmsg",i,[u,C.POINTER(p),i]),("nng_msg_get_pipe",u,[p]),("nng_pipe_get_uint64",i,[u,s,C.POINTER(u64)]),
               ("nng_msg_body",p,[p]),("nng_msg_len",z,[p]),("nng_msg_free",None,[p])]
        for name,ret,args in specs:
            fn=getattr(self.n,name);fn.restype=ret;fn.argtypes=args
        need(self.n.nng_req0_open(C.byref(self.s))==0,"IPC socket unavailable")
        try:
            for key,v in [(b"send-timeout",2000),(b"recv-timeout",95000),(b"req:resend-time",-1)]:
                need(self.n.nng_socket_set_ms(self.s,key,v)==0,"IPC timeout/replay protection unavailable")
            need(self.n.nng_socket_set_size(self.s,b"recv-size-max",262144)==0,"IPC response limit unavailable")
            addr="ipc://"+str(self.root/"ipc"/"kicad"/"api.sock")
            need(self.n.nng_dial(self.s,addr.encode(),None,0)==0,"isolated IPC endpoint unavailable")
            self.document()
        except BaseException:self.close();raise
    def close(self):
        if not self.closed:self.n.nng_close(self.s);self.closed=True
    def M(self,name):
        from google.protobuf import message_factory
        return message_factory.GetMessageClass(self.pool.FindMessageTypeByName(name))()
    def rpc(self,q,result):
        need(not self.closed,"transport closed");proc(self.bin/"pcbnew.exe",self.pid)
        e=self.M("kiapi.common.ApiRequest");e.header.client_name=self.client;e.header.kicad_token=self.token;e.message.Pack(q)
        raw=wire(e); ptr=C.c_void_p()
        if self.n.nng_send(self.s,raw,len(raw),0) or self.n.nng_recvmsg(self.s,C.byref(ptr),0):
            self.close();raise Stop("transport uncertain; no retry")
        try:
            peer=C.c_uint64();need(self.n.nng_pipe_get_uint64(self.n.nng_msg_get_pipe(ptr),b"ipc:peer-pid",C.byref(peer))==0 and peer.value==self.pid,"wrong native peer")
            n=self.n.nng_msg_len(ptr);need(0<n<=262144,"invalid native length")
            r=self.M("kiapi.common.ApiResponse");r.ParseFromString(C.string_at(self.n.nng_msg_body(ptr),n))
        finally:self.n.nng_msg_free(ptr)
        need(r.header.kicad_token and (not self.token or self.token==r.header.kicad_token),"editor epoch mismatch")
        self.token=r.header.kicad_token;need(r.status.status==1,"native refusal "+str(r.status.status))
        out=self.M(result);need(r.message.Unpack(out),"wrong native response");return out
    def document(self):
        common="kiapi.common.commands."
        q=self.M(common+"GetOpenDocuments");q.type=3
        docs=self.rpc(q,common+"GetOpenDocumentsResponse").documents;need(len(docs)==1,"isolated PCB count mismatch")
        d=docs[0];need(d.type==3 and d.WhichOneof("identifier")=="board_filename" and d.board_filename==BOARD
             and d.project.name=="placement_v3_fixture" and plain(Path(d.project.path))==self.project,"native document mismatch")
        return d
    def read(self,d):
        common="kiapi.common.commands."
        q=self.M(common+"GetItemsById");q.header.document.CopyFrom(d);q.items.add(value=ITEM)
        r=self.rpc(q,common+"GetItemsResponse");fp=self.M("kiapi.board.types.FootprintInstance")
        need(r.status==1 and len(r.items)==1 and r.items[0].Unpack(fp) and fp.id.value==ITEM and fp.parent.value,"footprint identity mismatch")
        return fp
    def modified(self,d):
        q=self.M("kiapi.common.commands.GetDocumentModifiedState");q.document.CopyFrom(d)
        return self.rpc(q,"kiapi.common.commands.GetDocumentModifiedStateResponse").state
    def step(self,kind,d=None,revision=None,op=None,proposal=None):
        need(kind in ("InspectReviewFootprintV3","PreviewReviewFootprintStepV3","ApplyReviewFootprintStepV3"),"unsupported command")
        q=self.M("kiapi.board.commands."+kind)
        if kind!="ApplyReviewFootprintStepV3":q.board.CopyFrom(d);q.item.value=ITEM
        if kind=="PreviewReviewFootprintStepV3":
            q.expected_revision=revision
            if op=="move":q.destination.x_nm=122000000;q.destination.y_nm=120000000
            elif op=="rotate":q.turn=1
            else:raise Stop("unsupported step")
        if kind=="ApplyReviewFootprintStepV3":q.proposal_id=proposal
        return self.rpc(q,"kiapi.board.commands.ReviewFootprintResultV3")
