using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Web.Script.Serialization;
using D = System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Live {
    // This project does not reference any vendor interop or include a CAD host.
    static class CadCheck {
        static readonly List<string> passed=new List<string>();
        static readonly JavaScriptSerializer formatter=new JavaScriptSerializer();
        static D body;
        static readonly string testKey=new string('c',64);
        static void Test(string name,bool ok) {
            if (!ok) throw new Exception(name);
            passed.Add(name);
        }
        static void Reject(string name,Action action) {
            try { action(); }
            catch (InvalidDataException) { passed.Add(name); return; }
            catch (TimeoutException) { passed.Add(name); return; }
            throw new Exception("Unexpected success: "+name);
        }
        static D Copy(D input) {
            return (D)formatter.DeserializeObject(formatter.Serialize(input));
        }
        static void Invalid(string name,Action<D> mutation,string op="inspect") {
            var b=Copy(body); mutation(b);
            Reject(name,delegate { using(new CopyPlan(op,b)) {} });
        }
        static D Side(string instance) { return new D{{"instance",instance},{"face",testKey}}; }
        static D Add(string name) {
            return new D{{"op","add"},{"name",name},{"kind","coincident"},{"alignment",1},{"a",Side("Base-1")},{"b",Side("Pin-1")}};
        }
        static void Binding() {
            var bytes=new byte[]{1,2,3};
            string face=CadInput.Local("Pin","Default",testKey,bytes);
            Test("occurrence",CadInput.Qualified("Pin-1",face)!=CadInput.Qualified("Pin-2",face));
            Test("part digest",face!=CadInput.Local("Pin","Default",new string('e',64),bytes));
            Test("configuration",face!=CadInput.Local("Pin","Trimmed",testKey,bytes));
            Test("part identity",face!=CadInput.Local("Axle","Default",testKey,bytes));
            Reject("empty persistent ID",()=>CadInput.Local("Pin","Default",testKey,new byte[0]));
            var cache=new CadCache();
            var identities=new object[]{new object(),new object()};
            cache.Store("a",identities,cache.Version);
            var token=cache.Token;
            Test("same model",cache.Same("a",identities));
            cache.Require(token);
            Test("different open object",!cache.Same("a",new[]{identities[0],new object()}));
            Reject("token from prior model",()=>cache.Require(token));
            cache.Store("a",identities,cache.Version);
            Test("stamp",!cache.Same("b",identities));
            long start=cache.Version;
            cache.Drop();
            Reject("change during query",()=>cache.Store("a",identities,start));
            cache.Store("a",identities,cache.Version);
            Test("switch away and back",cache.Token!=token);
            var request=new D{{"token",cache.Token},{"faces",new[]{Side("a"),Side("b")}}};
            Test("batch selection",CadInput.Faces(Copy(request)).Length==2);
            request["faces"]=new[]{Side("a"),Side("a")};
            Reject("duplicate selection",()=>CadInput.Faces(request));
        }
        static void CopyFaceKeys() {
            string other=new string('d',64);
            var row=new D{{"surface","plane"},{"direction",new double[]{0,0,-1}},
                {"point_mm",new double[]{2,3,4}},{"area_mm2",31.5}};
            Func<string> key=()=>CadFaceKey.Copy("Part","Default","Top",testKey,other,row,4,1);
            string plane=key();
            row["point_mm"]=new double[]{5,6,4};
            Test("same oriented support plane",key()==plane);
            row["direction"]=new double[]{0,0,1};
            Test("plane orientation",key()!=plane);
            row["direction"]=new double[]{0,0,-1};
            row["point_mm"]=new double[]{5,6,4.01};
            Test("plane location",key()!=plane);
            row["surface"]="cylinder";row["radius_mm"]=3.5;
            row["direction"]=new double[]{0.6,0,0.8};
            row["point_mm"]=new double[]{1,2,3};
            string bore=key();
            row["direction"]=new double[]{-0.6,0,-0.8};
            row["point_mm"]=new double[]{4,2,7};
            Test("reversed displaced axis",key()==bore);
            row["point_mm"]=new double[]{4,2.01,7};
            Test("parallel offset axis",key()!=bore);
            row["point_mm"]=new double[]{4,2,7};
            row["radius_mm"]=3.6;
            Test("cylinder radius",key()!=bore);
            row["radius_mm"]=3.5;
            Test("assembly hash binding",bore!=CadFaceKey.Copy("Part","Default","Top",other,other,row,4,1));
            Test("part hash binding",bore!=CadFaceKey.Copy("Part","Default","Top",testKey,testKey,row,4,1));
            Test("topology binding",bore!=CadFaceKey.Copy("Part","Default","Top",testKey,other,row,4,2));
            Test("copy configuration",bore!=CadFaceKey.Copy("Part","Alt","Top",testKey,other,row,4,1));
            Test("copy occurrence",CadInput.Qualified("Part-1",bore)!=CadInput.Qualified("Part-2",bore));
            var first=new Dictionary<string,byte[]>();var next=new Dictionary<string,byte[]>();
            CadFaceKey.Insert(first,bore,new byte[]{1});
            CadFaceKey.Insert(next,key(),new byte[]{2});
            Test("per-open native references",next[bore][0]==2 && first[bore][0]==1);
            Reject("ambiguous face",()=>CadFaceKey.Insert(next,bore,new byte[]{3}));
            Reject("missing native ID",()=>CadFaceKey.Insert(first,plane,null));
            row["direction"]=new double[]{0,0,0};
            Reject("degenerate axis",()=>key());
            row["direction"]=new double[]{1,0,0};
            row["area_mm2"]=Double.NaN;
            Reject("nonfinite face area",()=>key());
        }
        static void Actions() {
            var b=Copy(body);
            var delete=new D{{"op","delete"},{"name","Old"}};
            var replace=new D{{"op","replace"},{"instance","Pin-1"},{"file","Spare.SLDPRT"}};
            b["actions"]=new[]{delete,replace,Add("One"),Add("Two"),Add("Three")};
            b["rebuild_every"]=2;
            var parsed=Copy(b);
            using(var plan=new CopyPlan("edit",parsed)) {
                int rebuilds=0;
                var steps=new List<string>();
                var run=new CadRun(()=>false);
                var reply=run.Record(()=>CadAction.Dispatch(plan.Actions,plan.Interval,run,
                    item=>steps.Add(item.Name),()=>{++rebuilds; run.Call("ForceRebuild3");}));
                Test("order",String.Join(",",steps)=="Old,Pin-1,One,Two,Three");
                Test("rebuild boundaries",rebuilds==4 && (int)((D)reply["metrics"])["rebuilds"]==4);
                Test("per-item receipt",((List<D>)reply["steps"]).All(s=>(string)s["status"]=="OK"));
                var stopped=new CadRun(()=>false);
                var failure=stopped.Record(()=>CadAction.Dispatch(plan.Actions,plan.Interval,stopped,
                    item=>{if (item.Op=="replace") throw new InvalidDataException("fault");},()=>{}));
                Test("stop on failure",(string)failure["status"]=="ERROR" && ((List<D>)failure["steps"]).Count==2);
                bool done=false;
                var cancelled=new CadRun(()=>done);
                var timeout=cancelled.Record(()=>CadAction.Dispatch(plan.Actions,plan.Interval,cancelled,
                    item=>{done=true;},()=>{throw new Exception("rebuilt after timeout");}));
                Test("cancel before solve",(string)timeout["status"]=="ERROR" && (string)timeout["error_type"]=="TimeoutException");
            }
            Invalid("batch deletion",d=>d["actions"]=new[]{delete},"batch");
            Invalid("batch replacement",d=>d["actions"]=new[]{replace},"batch");
            Invalid("edit in inspect",d=>d["actions"]=new[]{Add("A")});
            Invalid("missing replacement",d=>{replace["file"]="Absent.SLDPRT"; d["actions"]=new[]{replace};},"edit");
            Invalid("unknown action",d=>d["actions"]=new[]{new D{{"op","force"}}},"edit");
            Invalid("interval zero",d=>{d["actions"]=new[]{Add("A")};d["rebuild_every"]=0;},"batch");
            Invalid("same instance",d=>{var a=Add("A");a["a"]=a["b"];d["actions"]=new[]{a};},"batch");
            Invalid("alignment boolean",d=>{var a=Add("A");a["alignment"]=true;d["actions"]=new[]{a};},"batch");
            Invalid("bad distance",d=>{var a=Add("A");a["kind"]="distance";a["distance_mm"]=-2;a["flip"]=true;d["actions"]=new[]{a};},"batch");
            Invalid("extra field",d=>{var a=Add("A");a["overwrite"]=true;d["actions"]=new[]{a};},"edit");
        }
        static void Transactions(string root) {
            var files=(D)body["files"];
            string source=Path.GetDirectoryName((string)body["source"]), destination=(string)body["out"];
            var run=new CadRun(()=>false);
            Invalid("traversal",d=>((D)d["files"])[@"..\Pin.SLDPRT"]=testKey);
            Invalid("stream",d=>((D)d["files"])["Pin:evil.SLDPRT"]=testKey);
            Invalid("ambiguous file",d=>((D)d["files"])["pin.sldprt"]=testKey);
            Invalid("remote output",d=>d["out"]=@"\\invalid\share\new");
            Invalid("in source",d=>d["out"]=Path.Combine(source,"new"));
            Invalid("existing output",d=>d["out"]=root);
            Invalid("missing entry",d=>((D)d["files"]).Remove("Machine.SLDASM"));
            Invalid("bad digest",d=>((D)d["files"])["Pin.SLDPRT"]="abc");
            var changed=Copy(body);
            ((D)changed["files"])["Pin.SLDPRT"]=testKey;
            using(var wrong=new CopyPlan("inspect",changed)) Reject("source digest changed",()=>wrong.Stage(run));
            using(var plan=new CopyPlan("inspect",body)) {
                plan.Stage(run);
                bool blocked=false;
                try { using(File.OpenWrite((string)body["source"])) {} }
                catch(IOException) { blocked=true; }
                Test("locked original",blocked);
                var checkedFiles=plan.Verify(run,false);
                File.AppendAllText(Path.Combine(plan.Folder,"Pin.SLDPRT"),"unexpected");
                Reject("tampered part",()=>plan.Commit(run,checkedFiles));
            }
            using(var plan=new CopyPlan("inspect",body)) {
                plan.Stage(run);
                var verified=plan.Verify(run,false);
                File.WriteAllText(Path.Combine(plan.Folder,"extraneous.txt"),"unexpected");
                Reject("extra file",()=>plan.Commit(run,verified));
            }
            using(var plan=new CopyPlan("inspect",body)) {
                plan.Stage(run);
                var verified=plan.Verify(run,false);
                Reject("timeout before publish",()=>plan.Commit(new CadRun(()=>true),verified));
            }
            Test("failed operations not published",!Directory.Exists(destination));
            var b=Copy(body);
            b["actions"]=new[]{Add("Seat")};
            using(var plan=new CopyPlan("edit",b)) {
                plan.Stage(run);
                File.AppendAllText(plan.AssemblyPath,"edited fixture bytes");
                var verified=plan.Verify(run,true);
                plan.Relocate(run);
                Test("moved pending set",File.Exists(plan.AssemblyPath) && !Directory.Exists(destination));
                plan.Commit(run,verified);
            }
            Test("atomic publication",(bool)run.Result["committed"] && Directory.Exists(destination));
            Invalid("no overwrite",d=>{});
            foreach(var pair in files)
                using(var f=File.OpenRead(Path.Combine(source,pair.Key)))
                    Test("original preserved "+pair.Key, CadInput.Sha(f)==(string)pair.Value);
        }
        static int Main(string[] args) {
            string root=Path.GetFullPath(args.Single()), folder=Path.Combine(root,"input");
            if (Directory.Exists(root)) throw new Exception("Fresh test directory required");
            Directory.CreateDirectory(folder);
            var files=new D();
            foreach(string file in new[]{"Machine.SLDASM","Pin.SLDPRT","Spare.SLDPRT"}) {
                string path=Path.Combine(folder,file);
                File.WriteAllText(path,"NOT A CAD MODEL. Text fixture for transaction tests: "+file);
                using(var stream=File.OpenRead(path)) files[file]=CadInput.Sha(stream);
            }
            body=new D{{"source",Path.Combine(folder,"Machine.SLDASM")},{"out",Path.Combine(root,"output")},{"files",files}};
            Binding();
            CopyFaceKeys();
            Actions();
            Transactions(root);
            Console.WriteLine(formatter.Serialize(new D{{"status","OK"},{"cad_started",false},
                {"scope","contract, schedule and filesystem only"},{"count",passed.Count},{"checks",passed}}));
            return 0;
        }
    }
}
