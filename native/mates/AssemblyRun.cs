using System;
using System.IO;
using System.Collections.Generic;
using System.Linq;
using Map=System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Native {
    // Common transaction for the real port and the offline fault-injection tests.
    // Never updates a component transform after insertion, including on reopen.
    internal sealed class AssemblyRun {
        readonly Recipe plan;
        readonly IAssemblyPort cad;
        readonly Action<string,object> record;
        readonly Dictionary<string,Instance> specs;
        readonly Dictionary<string,string[]> keys=new Dictionary<string,string[]>();
        readonly Dictionary<string,string[]> names=new Dictionary<string,string[]>();
        public string Stage="create";
        public AssemblyRun(Recipe p,IAssemblyPort port,Action<string,object> evidence){
            plan=p;cad=port;record=evidence;specs=p.Parts.ToDictionary(i=>i.Id);
        }
        static bool Near(double[] a,double[] b,double tol){
            return a.Length==b.Length && a.Zip(b,(x,y)=>Math.Abs(x-y)<=tol).All(ok=>ok);
        }
        // A bearing block seated against three independent base planes can
        // legitimately report FullyConstrained. Only count mates already built.
        bool Seated(string id,List<Step> active){
            double[] first=null,normal=null;
            foreach(var step in active){
                if(step.Kind!="coincident" && step.Kind!="distance")continue;
                var a=step.A;var b=step.B;
                if(b.Instance==plan.Base){a=step.B;b=step.A;}
                if(a.Instance!=plan.Base || b.Instance!=id)continue;
                var u=a.Direction;
                if(first==null){first=u;continue;}
                if(normal==null){
                    var n=new[]{first[1]*u[2]-first[2]*u[1],first[2]*u[0]-first[0]*u[2],first[0]*u[1]-first[1]*u[0]};
                    if(n.Sum(x=>x*x)>1e-12)normal=n;
                }else if(Math.Abs(normal[0]*u[0]+normal[1]*u[1]+normal[2]*u[2])>1e-6)return true;
            }
            return false;
        }
        State[] Inventory(List<Step> active){
            var rows=cad.Inventory();
            Job.Need(rows.Length==specs.Count && rows.Select(x=>x.Name).Distinct(StringComparer.OrdinalIgnoreCase).Count()==rows.Length,
                "missing, extra or duplicate component");
            var seen=new HashSet<string>();
            foreach(var row in rows){
                Job.Need(seen.Add(row.Id) && specs.ContainsKey(row.Id) && row.File==specs[row.Id].File &&
                    !string.IsNullOrWhiteSpace(row.Name) && !string.IsNullOrWhiteSpace(row.Config),"unexpected component or configuration");
                if(!names.ContainsKey(row.Id))names.Add(row.Id,new[]{row.Name,row.Config});
                var expected=names[row.Id];
                Job.Need(row.Name==expected[0] && row.Config==expected[1],"instance or configuration changed: "+row.Id);
                Job.Need(row.Fixed==(row.Id==plan.Base),"unexpected fixed state: "+row.Id);
                Job.Need(row.Constraint==2 || (row.Constraint==3 && (row.Fixed || Seated(row.Id,active))),"invalid constraint state or locked component: "+row.Id);
                Geometry.Rigid(row.Rotation);
                Job.Need(Near(row.Origin,specs[row.Id].Origin,1e-5) && Near(row.Rotation,specs[row.Id].Rotation,1e-6),
                    "component translation or rotation drift: "+row.Id);
            }
            return rows;
        }
        Face[] Catalog(string id){
            var rows=cad.Faces(id);
            var unique=new HashSet<string>();
            foreach(var f in rows){
                bool valid=f.Surface=="line"
                    ? plan.NeedsLines && !f.Area.HasValue && Job.Finite(f.Length) && f.Length>0
                    : f.Area.HasValue && Job.Finite(f.Area.Value) && f.Area.Value>0 &&
                        (f.Surface=="plane" || (f.Surface=="cam_path" && f.ExteriorRim) || (f.Surface=="cylinder" && Job.Finite(f.Radius) && f.Radius>0));
                Job.Need(valid && f.Instance==id && f.File==specs[id].File && !string.IsNullOrWhiteSpace(f.Key) &&
                    unique.Add(f.Key) && f.Point.Length==3 && f.Point.All(Job.Finite),
                    "invalid entity identity or geometry: "+id);
                Geometry.Unit(f.Direction);
                if(f.Surface=="cam_path"){
                    Job profile;
                    Job.Need(plan.Plates.TryGetValue(f.File,out profile) && profile.Cam!=null &&
                        Math.Abs(f.Area.Value/(profile.Cam.Length*profile.Depth)-1)<=1e-7,
                        "unexpected radial cam path or perimeter: "+id);
                }
            }
            return rows;
        }
        static Map Describe(Face f){
            var row=new Map{{"instance",f.Instance},{"file",f.File},{"key",f.Key},{"surface",f.Surface},
                {"point_mm",f.Point},{"direction",f.Direction}};
            if(f.Surface=="line")row.Add("length_mm",f.Length);
            else row.Add("area_mm2",f.Area);
            if(f.Surface=="cylinder")row.Add("radius_mm",f.Radius);
            return row;
        }
        Face[] Resolve(Step step,Dictionary<string,Face[]> catalog){
            var pair=new[]{step.A,step.B}.Select(s=>Geometry.Resolve(s,specs[s.Instance].File,
                catalog==null?Catalog(s.Instance):catalog[s.Instance])).ToArray();
            if(step.Kind=="cam_follower")Job.Need(pair.All(f=>f.ExteriorRim),"unverified exterior rim: "+step.Id);
            var current=pair.Select(f=>f.Key).ToArray();
            if(!keys.ContainsKey(step.Id))keys.Add(step.Id,current);
            Job.Need(keys[step.Id].SequenceEqual(current),"entity changed after rebuild: "+step.Id);
            return pair;
        }
        void Verify(Step s,Observed o){
            string[] expected=keys[s.Id];
            bool normal=o.First==s.A.Instance && o.Second==s.B.Instance && o.KeyA==expected[0] && o.KeyB==expected[1];
            bool swapped=o.First==s.B.Instance && o.Second==s.A.Instance && o.KeyA==expected[1] && o.KeyB==expected[0];
            Job.Need(o.Id==s.Id && o.Kind==s.Kind && o.Locked==(s.Kind=="concentric_locked") && (normal || swapped),
                "mate identity, geometry, type or lock mismatch: "+s.Id);
            if(s.Kind=="cam_follower"){
                Job.Need(normal && o.Alignment==2,"cam order or closest alignment mismatch: "+s.Id);
            }else if(s.Kind=="rack_pinion"){
                var rack=o as RackObserved;
                Job.Need(normal && rack!=null && rack.Reverse==s.Reverse && rack.PitchDiameter>0 &&
                    rack.PitchDiameter<=1e4 && Math.Abs(rack.PitchDiameter-s.PitchDiameter)<=1e-5,
                    "rack order, pitch diameter or reversal mismatch: "+s.Id);
            }else if(s.Kind=="gear" || s.Kind=="worm_gear"){
                Job.Need(normal && o.Reverse==s.Reverse && o.Numerator>0 && o.Denominator>0 &&
                    Math.Abs((o.Numerator/o.Denominator)/(s.Numerator/s.Denominator)-1)<=1e-8,
                    "gear order, ratio or reversal mismatch: "+s.Id);
            }else Job.Need(s.Alignment==o.Alignment,"alignment mismatch: "+s.Id);
            if(s.Kind=="distance"||s.Kind=="limit_distance"){
                Job.Need(normal && o.Flip==s.Flip && Math.Abs(o.Distance-s.Distance)<=1e-5,"distance mismatch: "+s.Id);
                if(s.Kind=="limit_distance")Job.Need(Math.Abs(s.Min-o.Min)<=1e-5 && Math.Abs(s.Max-o.Max)<=1e-5,
                    "travel limits mismatch: "+s.Id);
            }
        }
        void Inspect(int count,string label,bool verifyFaces){
            InspectSet(plan.Steps.Take(count).ToList(),label,verifyFaces);
        }
        void InspectSet(List<Step> steps,string label,bool verifyFaces){
            var states=Inventory(steps);
            var list=cad.List();
            Job.Need(list.Length==steps.Count,"unexpected mate count");
            var mates=list.ToDictionary(m=>m.Id);
            var surfaces=verifyFaces?specs.Keys.ToDictionary(k=>k,Catalog):null;
            foreach(var step in steps){
                Job.Need(mates.ContainsKey(step.Id),"missing mate: "+step.Id);
                Verify(step,mates[step.Id]);
                if(verifyFaces)Resolve(step,surfaces);
            }
            if(label!=null)record(label,new{schema=1,job_sha256=plan.Hash,instances=states,mates=list});
        }
        void EditCopy(string folder){
            Stage="open assembly copy";
            var editor=(IEditPort)cad;
            editor.OpenCopy(Path.Combine(folder,plan.Name+".SLDASM"),plan.Parts.ToArray(),plan.Base,plan.Names);
            Stage="inspect original";
            cad.Rebuild();
            var catalog=specs.Keys.ToDictionary(k=>k,Catalog);
            var current=new List<Step>(plan.Before);
            foreach(var s in current)Resolve(s,catalog);
            InspectSet(current,"original",true);
            Job.Need(names.All(kv=>plan.Names[kv.Key]==kv.Value[0]),"occurrence differs from baseline");
            record("catalog",new{schema=1,job_sha256=plan.Hash,faces=catalog.Values.SelectMany(row=>row).Select(Describe).ToArray()});
            var drop=plan.Before.Where(s=>!plan.Steps.Any(n=>Recipe.Same(n,s))).Reverse().ToArray();
            var add=plan.Steps.Where(s=>!plan.Before.Any(n=>Recipe.Same(n,s))).ToArray();
            // Resolve all new references before the first destructive change on the private copy.
            foreach(var s in drop)keys.Remove(s.Id);
            foreach(var s in plan.Steps)Resolve(s,catalog);
            var targetKeys=new Dictionary<string,string[]>(keys);
            foreach(var s in drop){keys.Remove(s.Id);Resolve(s,catalog);}
            var removed=new List<string>();
            foreach(var s in drop){
                Stage="remove "+s.Id;
                editor.RemoveMate(s.Id);current.Remove(s);removed.Add(s.Id);
                cad.Rebuild();InspectSet(current,null,true);
            }
            foreach(var s in add){
                Stage="create "+s.Id;
                keys[s.Id]=targetKeys[s.Id];
                var pair=Resolve(s,null);
                cad.Mate(s,pair[0],pair[1]);current.Add(s);
                cad.Rebuild();InspectSet(current,null,true);
            }
            record("changes",new{schema=1,job_sha256=plan.Hash,removed,created=add.Select(s=>s.Id).ToArray(),source_files=plan.EditFiles});
        }
        public int Execute(string folder,string relocated,Action transfer){
            if(plan.Editing)EditCopy(folder);
            else{
                cad.Create(folder);
                foreach(var body in plan.Parts.OrderByDescending(p=>p.Id==plan.Base)){
                    Stage="insert "+body.Id;cad.Insert(body,body.Id==plan.Base);
                }
                Stage="inventory";cad.Rebuild();Inspect(0,"inserted",false);
                var catalog=specs.Keys.ToDictionary(k=>k,Catalog);
                record("catalog",new{schema=1,job_sha256=plan.Hash,faces=catalog.Values.SelectMany(row=>row).Select(Describe).ToArray()});
                if(plan.Operation=="discover"){Stage="close discovery";cad.Close();return 0;}
                Stage="prebind";
                foreach(var s in plan.Steps)Resolve(s,catalog);
                int count=0;
                foreach(var s in plan.Steps){
                    Stage="mate "+s.Id;
                    var pair=Resolve(s,null);
                    cad.Mate(s,pair[0],pair[1]);
                    cad.Rebuild();Inspect(++count,null,false);
                }
            }
            int total=plan.Steps.Count;
            Stage="final inspection";cad.Rebuild();Inspect(total,"assembled",true);
            int before=cad.Interferences();Job.Need(before>=0,"invalid interference count");
            string file=plan.Name+".SLDASM";
            Stage="save";cad.Save(Path.Combine(folder,file));Inspect(total,"saved",true);
            Stage="close";cad.Close();
            Stage="relocate";transfer();
            Stage="relocated reopen";cad.Reopen(Path.Combine(relocated,file));
            Inspect(total,"reopened",true);
            Stage="reopened rebuild";cad.Rebuild();Inspect(total,"rebuilt",true);
            int after=cad.Interferences();
            Job.Need(before==after,"interference count changed");
            record("interference",new{schema=1,job_sha256=plan.Hash,initial=before,relocated=after,full_travel_checked=false});
            Stage="close relocated";cad.Close();
            Stage="finished";return before;
        }
    }
}
