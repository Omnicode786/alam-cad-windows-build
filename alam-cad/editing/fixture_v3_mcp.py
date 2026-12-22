# SPDX-License-Identifier: GPL-3.0-or-later
"""Separate QA-only MCP stdio harness for a fixed fixture, not a production agent capability."""
import argparse, importlib.util, json, sqlite3, sys, time, uuid
from pathlib import Path

def sibling(name):
    spec=importlib.util.spec_from_file_location(name,Path(__file__).resolve().with_name(name+".py"))
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod
T=sibling("fixture_v3_transport")
START=(120000000,120000000,0); MOVED=(122000000,120000000,0); TURNED=(122000000,120000000,90)
def pose(f):
    return f.position.x_nm,f.position.y_nm,f.orientation.value_degrees
def typedpose(p):return p.position.x_nm,p.position.y_nm,p.degrees
def native_ok(r,n):
    T.need(r.status==n and r.item.value==T.ITEM and r.observed_revision>0,"native status "+str(r.status))
class Workflow:
    def __init__(self,ch):
        self.ch=ch; self.db=sqlite3.connect(ch.root/"placement-qa.sqlite",timeout=0.5,isolation_level=None)
        self.db.row_factory=sqlite3.Row;self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS receipt(op TEXT PRIMARY KEY,review TEXT UNIQUE NOT NULL,native TEXT NOT NULL,epoch TEXT NOT NULL,rev0 TEXT NOT NULL,pre TEXT NOT NULL,phase TEXT NOT NULL,t REAL NOT NULL,rev1 TEXT,post TEXT)")
    def state(self):
        c=self.ch; T.fixture(c.project); d=c.document()
        epoch=T.digest(c.token.encode()+b"\0"+T.wire(d))
        fp=c.read(d); ins=c.step("InspectReviewFootprintV3",d);native_ok(ins,1)
        T.need(typedpose(ins.before)==pose(fp)==typedpose(ins.destination),"inspect/readback mismatch")
        return d,epoch,T.digest(T.wire(fp)),pose(fp),ins.observed_revision,c.modified(d)
    def inspect(self):
        d,e,h,p,r,m=self.state()
        rows=self.db.execute("SELECT op,phase FROM receipt ORDER BY t").fetchall()
        return {"status":"inspected","item":T.ITEM,"pose_nm_degrees":list(p),"revision":r,
                "unsaved":m==2,"epoch_digest":e,"item_digest":h,"steps":[dict(x) for x in rows]}
    def preview(self,op):
        T.need(op in ("move","rotate"),"unknown fixed step")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            T.need(not self.db.execute("SELECT 1 FROM receipt WHERE op=? OR phase IN('in_flight','uncertain','preview')",(op,)).fetchone(),"step already pending/submitted; inspect receipt")
            d,e,h,p,rev,dirty=self.state()
            if op=="move":T.need(p==START and dirty==1,"not a fresh unchanged fixture")
            else:
                row=self.db.execute("SELECT * FROM receipt WHERE op='move' AND phase='verified'").fetchone()
                T.need(row and row["epoch"]==e and row["rev1"]==str(rev) and row["post"]==h and p==MOVED and dirty==2,"verified preceding move required")
            dest=MOVED if op=="move" else TURNED
            n=self.ch.step("PreviewReviewFootprintStepV3",d,rev,op);native_ok(n,2)
            T.need(n.observed_revision==rev and typedpose(n.before)==p and typedpose(n.destination)==dest,"unexpected native preview")
            token=n.proposal_id;T.need(str(uuid.UUID(token))==token,"invalid native proposal"); review=str(uuid.uuid4())
            self.db.execute("INSERT INTO receipt VALUES(?,?,?,?,?,?,?, ?,NULL,NULL)",(op,review,token,e,str(rev),h,"preview",time.time()))
            self.db.execute("COMMIT");return {"status":"preview","review_id":review,"before_nm_degrees":p,"after_nm_degrees":dest,"revision":rev}
        except BaseException:
            self.db.execute("ROLLBACK");raise
    def apply(self,rid):
        T.need(isinstance(rid,str) and len(rid)==36,"invalid review id")
        row=self.db.execute("SELECT * FROM receipt WHERE review=?",(rid,)).fetchone()
        T.need(row and row["phase"]=="preview","unknown/consumed review; do not retry")
        T.need(0<=time.time()-row["t"]<90,"preview expired; start a new disposable rehearsal")
        d,e,h,p,rev,dirty=self.state();op=row["op"]
        orig,dest,was_dirty=(START,MOVED,1) if op=="move" else (MOVED,TURNED,2)
        T.need((e,h,str(rev),p,dirty)==(row["epoch"],row["pre"],row["rev0"],orig,was_dirty),"stale preview")
        # Durable compare-and-swap BEFORE sending. Two callers can never dispatch this review twice.
        cur=self.db.execute("UPDATE receipt SET phase='in_flight' WHERE review=? AND phase='preview'",(rid,))
        T.need(cur.rowcount==1,"review already dispatched")
        try:
            n=self.ch.step("ApplyReviewFootprintStepV3",proposal=row["native"])
            if n.status in (4,5,6,7,8,9,11):
                # An unknown token is not proof that nothing happened elsewhere.
                phase="uncertain" if n.status==8 else "refused"
                self.db.execute("UPDATE receipt SET phase=? WHERE review=?",(phase,rid))
                return {"status":phase,"native_status":n.status,"retry":False}
            native_ok(n,3)
            T.need(n.proposal_id==row["native"] and n.observed_revision!=rev and typedpose(n.before)==orig and typedpose(n.destination)==dest,"unexpected native receipt")
            _,e2,h2,p2,r2,dirty2=self.state()
            T.need(e2==e and h2!=h and p2==dest and r2==n.observed_revision and dirty2==2,"native readback or dirty state differs")
            self.db.execute("UPDATE receipt SET phase='verified', rev1=?, post=? WHERE review=?",(str(r2),h2,rid))
            return {"status":"verified_unsaved","operation":op,"item":T.ITEM,"pose_nm_degrees":list(p2),"revision":r2,"retry":False}
        except BaseException:
            self.db.execute("UPDATE receipt SET phase='uncertain' WHERE review=? AND phase='in_flight'",(rid,));raise

NAMES=("fixture_inspect","fixture_preview_move","fixture_preview_rotate","fixture_request_review")
def server(flow=None):
    import mcp.types as types
    from mcp.server import Server
    empty={"type":"object","properties":{},"additionalProperties":False}
    schema={"type":"object","properties":{"review_id":{"type":"string","format":"uuid"}},"required":["review_id"],"additionalProperties":False}
    desc=("Inspect one enrolled footprint and local receipt phases. No edits.",
          "Preview just a +2 mm X move of the enrolled disposable marker.",
          "Preview just a +90 degree rotation after the verified move.",
          "Display native default-No review; if approved, apply that one reviewed step once. Never saves.")
    async def listing(_ctx,_params):
        return types.ListToolsResult(tools=[types.Tool(name=k,description=d,input_schema=schema if i==3 else empty,
          annotations=types.ToolAnnotations(read_only_hint=i==0,destructive_hint=i==3,open_world_hint=False)) for i,(k,d) in enumerate(zip(NAMES,desc))])
    async def call(_ctx,p):
        def output(x,error=False):return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(x))],structured_content=x,is_error=error)
        args={} if p.arguments is None else p.arguments
        if p.name not in NAMES or not isinstance(args,dict) or set(args)!=( {"review_id"} if p.name==NAMES[3] else set() ):
            return output({"status":"invalid_arguments"},True)
        if flow is None:return output({"status":"no_bound_fixture","write_dispatched":False},True)
        try:
            if p.name==NAMES[0]:out=flow.inspect()
            elif p.name==NAMES[1]:out=flow.preview("move")
            elif p.name==NAMES[2]:out=flow.preview("rotate")
            else:out=flow.apply(args["review_id"])
            return output(out,out["status"] in ("refused","uncertain"))
        except T.Stop as exc:
            return output({"status":"stopped","reason":str(exc),"retry":False},True)
        except Exception:
            return output({"status":"stopped","reason":"QA host could not establish the postcondition; check receipt, do not retry","retry":False},True)
    return Server("alam-placement-qa",version="0.1.0",on_list_tools=listing,on_call_tool=call)
def receipts(binding):
    # This command never contacts an editor or restarts a native operation.
    b=T.plain(binding);T.need(b.name=="binding.json" and b.parent.name.startswith("ALAM-native-placement-v3-")
        and b.parent.parent==Path(__import__("tempfile").gettempdir()).resolve(),"unexpected binding directory")
    db=b.parent/"placement-qa.sqlite";T.need(db.is_file(),"no recorded session")
    conn=sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)
    try:
        return [{"operation":r[0],"phase":r[1],"base_revision":r[2],"verified_revision":r[3]} for r in
                conn.execute("SELECT op,phase,rev0,rev1 FROM receipt ORDER BY t")]
    finally:conn.close()
def main():
    p=argparse.ArgumentParser();p.add_argument("mode",choices=("launch","serve","receipts"));p.add_argument("--config",type=Path);p.add_argument("--binding",type=Path)
    a=p.parse_args()
    if a.mode=="receipts":
        T.need(a.binding is not None and a.config is None,"binding only");print(json.dumps(receipts(a.binding)));return
    if a.mode=="launch":
        T.need(a.config is not None and a.binding is None,"explicit local launch configuration required")
        print(T.launch(a.config));return
    import anyio
    from mcp.server.stdio import stdio_server
    T.need(bool(a.config)==bool(a.binding),"both local configuration and binding required")
    ch=T.Channel(a.config,a.binding) if a.config else None
    async def run():
        srv=server(Workflow(ch) if ch else None)
        async with stdio_server() as (r,w):await srv.run(r,w,srv.create_initialization_options())
    try:anyio.run(run)
    finally:
        if ch:ch.close() # Never terminate or discard an editor that has unsaved work.
if __name__=="__main__":main()
