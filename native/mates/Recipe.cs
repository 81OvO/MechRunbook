using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using Map=System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Native {
    // Same strict JSON decoder, naming rules, plate geometry and byte limits as SwJob.
    internal sealed class Recipe {
        public string Name,Base,Operation,Hash,Source;
        public int Mobility;
        public readonly Dictionary<string,string> EditFiles=new Dictionary<string,string>();
        public readonly Dictionary<string,string> Names=new Dictionary<string,string>();
        public readonly List<Step> Before=new List<Step>();
        public bool Editing {get{return EditFiles.Count!=0;}}
        public bool NeedsLines {get;private set;}
        public readonly Dictionary<string,Job> CamDisks=new Dictionary<string,Job>();
        internal static bool Same(Step a,Step b){return a.Id==b.Id && Job.Json(a)==Job.Json(b);}
        void ReadEdit(object raw){
            Job.Need(Operation=="assemble","cannot edit a discovery");
            var edit=Job.Obj(raw,"files","names","before");
            var names=Job.Obj(edit["names"],Parts.Select(p=>p.Id).ToArray());
            var seen=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach(var part in Parts){
                var name=names[part.Id] as string;
                Job.Need(name!=null && Regex.IsMatch(name,@"\A"+Regex.Escape(Path.GetFileNameWithoutExtension(part.File))+@"-[1-9][0-9]{0,8}\z") &&
                    seen.Add(name),"invalid named occurrence: "+part.Id);
                Names.Add(part.Id,name);
            }
            var files=Job.Obj(edit["files"],Files.Concat(new[]{Name+".SLDASM"}).ToArray());
            foreach(var kv in files){
                string hash=kv.Value as string;
                Job.Need(hash!=null && Regex.IsMatch(hash,@"\A[a-f0-9]{64}\z") &&
                   (!Imports.ContainsKey(kv.Key)||Imports[kv.Key]==hash),"wrong edit input digest");
                EditFiles.Add(kv.Key,hash);
            }
            var ids=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach(var value in Job.ArrayOf(edit["before"],1,512)){
                var s=ReadStep(value);
                Job.Need(ids.Add(s.Id) && !Steps.Any(n=>n.Id!=s.Id && StringComparer.OrdinalIgnoreCase.Equals(n.Id,s.Id)),
                    "ambiguous original mate id");
                Before.Add(s);
            }
            Job.Need(Before.Count!=Steps.Count || Before.Any(s=>!Steps.Any(n=>Same(s,n))),"unchanged edit");
        }
        public readonly List<Instance> Parts=new List<Instance>();
        public readonly List<Step> Steps=new List<Step>();
        public readonly Dictionary<string,string> Imports=new Dictionary<string,string>();
        public readonly Dictionary<string,Job> Plates=new Dictionary<string,Job>();
        public IEnumerable<string> Files {get{return Imports.Keys.Concat(Plates.Keys);}}
        static string Part(object x){
            string file=Job.Id(x,true);
            Job.Need(file.EndsWith(".SLDPRT",StringComparison.Ordinal),"expected .SLDPRT");
            Job.Id(Path.GetFileNameWithoutExtension(file));return file;
        }
        static double[] Vector(object value,int count,double bound){
            return Job.ArrayOf(value,count,count).Select(x=>Job.Num(x,-bound,bound)).ToArray();
        }
        static bool Flag(object x){
            Job.Need(Equals(x,0)||Equals(x,1),"expected flag 0 or 1");
            return Equals(x,1);
        }
        static double Positive(object value,double upper){
            double n=Job.Num(value,0,upper);
            Job.Need(n>0,"positive value required");return n;
        }
        static Map ObjectValue(object value){
            Job.Need(value is Map,"expected object");return (Map)value;
        }
        SurfaceRef ReadRef(object value,string shape){
            var d=ObjectValue(value);
            var fields=new List<string>{"instance","surface","point_mm","direction"};
            if(shape=="cylinder")fields.Add("radius_mm");
            if(shape=="line")fields.Add("length_mm");
            else if(shape!="cam_path" && d.ContainsKey("area_mm2"))fields.Add("area_mm2");
            Job.Obj(d,fields.ToArray());
            var r=new SurfaceRef{Instance=Job.Id(d["instance"]),Surface=shape,
                Point=Vector(d["point_mm"],3,1e5),Direction=Vector(d["direction"],3,2)};
            Job.Need(Equals(d["surface"],shape)&&Parts.Any(i=>i.Id==r.Instance),"wrong surface or unknown instance");
            Geometry.Unit(r.Direction);
            if(shape=="cylinder")r.Radius=Positive(d["radius_mm"],1e5);
            if(shape=="line")r.Length=Positive(d["length_mm"],1e5);
            if(d.ContainsKey("area_mm2"))r.Area=Positive(d["area_mm2"],1e12);
            return r;
        }
        Step ReadStep(object value){
            var d=ObjectValue(value);
            var s=new Step{Id=Job.Id(d["id"]),Kind=d["kind"] as string};
            var fields=new List<string>{"id","kind","a","b"};
            string shape="plane";
            switch(s.Kind){
                case "gear":case "worm_gear":
                    fields.AddRange(new[]{"numerator","denominator","reverse"});
                    shape="cylinder";break;
                case "rack_pinion":
                    fields.AddRange(new[]{"pitch_diameter_mm","reverse"});
                    shape="line";break;
                case "cam_follower":case "concentric":case "concentric_locked":shape="cylinder";break;
                case "parallel":case "coincident":break;
                case "distance":case "limit_distance":
                    fields.AddRange(new[]{"distance_mm","flip"});
                    if(s.Kind=="limit_distance")fields.AddRange(new[]{"min_mm","max_mm"});
                    break;
                default:throw new InvalidDataException("unsupported mate kind");
            }
            if(s.Kind!="gear" && s.Kind!="worm_gear" && s.Kind!="rack_pinion" && s.Kind!="cam_follower")fields.Add("alignment");
            Job.Obj(d,fields.ToArray());
            bool path=s.Kind=="cam_follower" && Equals(ObjectValue(d["a"])["surface"],"cam_path");
            s.A=ReadRef(d["a"],path?"cam_path":shape);
            s.B=ReadRef(d["b"],s.Kind=="rack_pinion"?"cylinder":shape);
            Job.Need(s.A.Instance!=s.B.Instance,"self mate");
            if(s.Kind=="cam_follower"){
                s.Alignment=2;
                foreach(var side in new[]{s.A,s.B}){
                    var body=Parts.Single(i=>i.Id==side.Instance);
                    Job plate;
                    Job.Need(body.Id!=Base && Plates.TryGetValue(body.File,out plate) &&
                        (side.Surface=="cam_path"?plate.Cam!=null:plate.Disk),
                        "expected a movable cam with a matching rim and a generated disk roller: "+s.Id);
                    CamDisks[body.Id]=Plates[body.File];
                }
            }else if(s.Kind=="rack_pinion"){
                s.PitchDiameter=Positive(d["pitch_diameter_mm"],1e4);
                Job.Need(s.PitchDiameter*.001>0,"pitch diameter underflows native length units");
                s.Reverse=Flag(d["reverse"]);
            }else if(s.Kind=="gear" || s.Kind=="worm_gear"){
                if(s.Kind=="worm_gear")Job.Need(d["numerator"] is int && d["denominator"] is int,
                    "integer worm starts and wheel teeth required: "+s.Id);
                s.Numerator=Positive(d["numerator"],1e6);s.Denominator=Positive(d["denominator"],1e6);
                s.Reverse=Flag(d["reverse"]);
                Job.Need(Job.Finite(s.Numerator/s.Denominator) && s.Numerator/s.Denominator>0,"invalid gear ratio");
            }else{
                Job.Need(Equals(d["alignment"],"aligned")||Equals(d["alignment"],"opposed"),"invalid alignment");
                s.Alignment=Equals(d["alignment"],"aligned")?0:1;
            }
            if(fields.Contains("flip")){
                s.Distance=Positive(d["distance_mm"],1e5);s.Flip=Flag(d["flip"]);
                if(s.Kind=="limit_distance"){
                    s.Min=Job.Num(d["min_mm"],0,1e5);s.Max=Positive(d["max_mm"],1e5);
                    Job.Need(s.Min<s.Max && s.Min<=s.Distance && s.Distance<=s.Max,"invalid initial travel");
                }
            }
            return s;
        }
        internal static Recipe Load(string raw){
            string path=Job.Local(raw);Job.Regular(path,false);
            Job.Need(Path.GetFileName(path)=="job.json","expected job.json");
            string text,hash;
            using(var file=File.OpenRead(path)){
                Job.Need(file.Length>0&&file.Length<=1048576,"job size must be 1..1048576");
                hash=Job.Sha(file);file.Position=0;
                using(var reader=new StreamReader(file,Job.Utf8,false))text=reader.ReadToEnd();
            }
            var d=ObjectValue(StrictJson.Parse(text));
            var fields=new List<string>{"schema","operation","name","base","parts","instances","mates"};
            if(d.ContainsKey("edit"))fields.Add("edit");
            Job.Obj(d,fields.ToArray());
            var r=new Recipe{Name=Job.Id(d["name"]),Operation=d["operation"] as string,Base=Job.Id(d["base"]),
                Hash=hash,Source=Path.GetDirectoryName(path)};
            bool discovery=r.Operation=="discover";
            Job.Need(Equals(d["schema"],1)&&(discovery||r.Operation=="assemble"),"unknown mate job");
            var files=new HashSet<string>(StringComparer.OrdinalIgnoreCase){r.Name+".SLDPRT"};
            foreach(var item in Job.ArrayOf(d["parts"],1,192)){
                var part=ObjectValue(item);
                bool plate=part.ContainsKey("plate");
                Job.Obj(part,"file",plate?"plate":"sha256");
                string name=Part(part["file"]);
                Job.Need(files.Add(name),"ambiguous part name");
                if(plate){
                    var spec=ObjectValue(part["plate"]);
                    spec.Add("name",Path.GetFileNameWithoutExtension(name));
                    r.Plates.Add(name,Job.Decode(Job.Json(new{schema=1,operation="part",part=spec}),true));
                }else{
                    string digest=part["sha256"] as string;
                    Job.Need(digest!=null&&Regex.IsMatch(digest,@"\A[a-f0-9]{64}\z"),"expected lower-case SHA-256");
                    r.Imports.Add(name,digest);
                }
            }
            var ids=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach(var item in Job.ArrayOf(d["instances"],discovery?1:2,192)){
                var i=Job.Obj(item,"id","file","origin_mm","rotation");
                var p=new Instance{Id=Job.Id(i["id"]),File=Part(i["file"]),
                    Origin=Vector(i["origin_mm"],3,1e5),Rotation=Vector(i["rotation"],9,2)};
                Job.Need(ids.Add(p.Id)&&r.Files.Contains(p.File),"unknown file or duplicate instance");
                Geometry.Rigid(p.Rotation);r.Parts.Add(p);
            }
            Job.Need(r.Parts.Any(p=>p.Id==r.Base)&&r.Files.All(f=>r.Parts.Any(p=>p.File==f)),"missing base or unused part");
            ids.Clear();
            foreach(var item in Job.ArrayOf(d["mates"],discovery?0:1,discovery?0:512)){
                var step=r.ReadStep(item);
                Job.Need(ids.Add(step.Id),"duplicate mate id");
                r.Steps.Add(step);
            }
            if(d.ContainsKey("edit"))r.ReadEdit(d["edit"]);
            r.NeedsLines=discovery || r.Steps.Concat(r.Before).Any(s=>s.Kind=="rack_pinion");
            // Generated stock can be checked before launching the native application.
            foreach(var p in r.Parts.Where(i=>r.Plates.ContainsKey(i.File))){
                var faces=Geometry.PlateFaces(p.Id,p.File,r.Plates[p.File],r.NeedsLines);
                foreach(var step in r.Steps.Concat(r.Before)){
                    var side=step.A.Instance==p.Id?step.A:step.B.Instance==p.Id?step.B:null;
                    if(side==null)continue;
                    var face=Geometry.Resolve(side,p.File,faces);
                    Job.Need(step.Kind!="cam_follower" || face.ExteriorRim,"cam requires exterior rims: "+step.Id);
                }
            }
            if(r.Before.Any(s=>s.Kind=="cam_follower" || s.Kind=="worm_gear"))Geometry.CheckDesign(r,r.Before);
            if(!discovery)r.Mobility=Geometry.CheckDesign(r,r.Steps);
            if(r.Imports.Count>0 || r.Editing){
                var check=new Job{Operation="assemble"};
                foreach(var pair in r.Editing?r.EditFiles:r.Imports)check.Files.Add(pair.Key,pair.Value);
                check.CheckModels(Path.Combine(r.Source,"model"));
            }
            return r;
        }
    }
}
