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
        State[] Inventory(){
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
                Job.Need(row.Constraint==2 || (row.Fixed && row.Constraint==3),"invalid constraint state or locked component: "+row.Id);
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
                Job.Need(f.Instance==id && f.File==specs[id].File && !string.IsNullOrWhiteSpace(f.Key) &&
                    unique.Add(f.Key) && f.Point.Length==3 && f.Point.All(Job.Finite) &&
                    f.Area.HasValue && Job.Finite(f.Area.Value) && f.Area.Value>0 &&
                    (f.Surface=="plane" || (f.Surface=="cylinder" && Job.Finite(f.Radius) && f.Radius>0)),
                    "invalid face identity or geometry: "+id);
                Geometry.Unit(f.Direction);
            }
            return rows;
        }
        static Map Describe(Face f){
            var row=new Map{{"instance",f.Instance},{"file",f.File},{"key",f.Key},{"surface",f.Surface},
                {"point_mm",f.Point},{"direction",f.Direction},{"area_mm2",f.Area}};
            if(f.Surface=="cylinder")row.Add("radius_mm",f.Radius);
            return row;
        }
        Face[] Resolve(Step step,Dictionary<string,Face[]> catalog){
            var pair=new[]{step.A,step.B}.Select(s=>Geometry.Resolve(s,specs[s.Instance].File,
                catalog==null?Catalog(s.Instance):catalog[s.Instance])).ToArray();
            var current=pair.Select(f=>f.Key).ToArray();
            if(!keys.ContainsKey(step.Id))keys.Add(step.Id,current);
            Job.Need(keys[step.Id].SequenceEqual(current),"entity changed after rebuild: "+step.Id);
            return pair;
        }
        void Verify(Step s,Observed o){
            string[] expected=keys[s.Id];
            bool normal=o.First==s.A.Instance && o.Second==s.B.Instance && o.KeyA==expected[0] && o.KeyB==expected[1];
            bool swapped=o.First==s.B.Instance && o.Second==s.A.Instance && o.KeyA==expected[1] && o.KeyB==expected[0];
            Job.Need(o.Id==s.Id && o.Kind==s.Kind && !o.Locked && (normal || swapped),
                "mate identity, geometry, type or lock mismatch: "+s.Id);
            if(s.Kind=="gear"){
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
            var states=Inventory();
            var list=cad.List();
            Job.Need(list.Length==count,"unexpected mate count");
            var mates=list.ToDictionary(m=>m.Id);
            var surfaces=verifyFaces?specs.Keys.ToDictionary(k=>k,Catalog):null;
            foreach(var step in plan.Steps.Take(count)){
                Job.Need(mates.ContainsKey(step.Id),"missing mate: "+step.Id);
                Verify(step,mates[step.Id]);
                if(verifyFaces)Resolve(step,surfaces);
            }
            if(label!=null)record(label,new{schema=1,job_sha256=plan.Hash,instances=states,mates=list});
        }
        public int Execute(string folder,string relocated,Action transfer){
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
            Stage="final inspection";cad.Rebuild();Inspect(count,"assembled",true);
            int before=cad.Interferences();Job.Need(before>=0,"invalid interference count");
            string file=plan.Name+".SLDASM";
            Stage="save";cad.Save(Path.Combine(folder,file));Inspect(count,"saved",true);
            Stage="close";cad.Close();
            Stage="relocate";transfer();
            Stage="relocated reopen";cad.Reopen(Path.Combine(relocated,file));
            Inspect(count,"reopened",true);
            Stage="reopened rebuild";cad.Rebuild();Inspect(count,"rebuilt",true);
            int after=cad.Interferences();
            Job.Need(before==after,"interference count changed");
            record("interference",new{schema=1,job_sha256=plan.Hash,initial=before,relocated=after,full_travel_checked=false});
            Stage="close relocated";cad.Close();
            Stage="finished";return before;
        }
    }
}
