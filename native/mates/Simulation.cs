using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

namespace MechRunbook.Native {
    // No interop, native files or launch paths. Solid geometry is independently
    // reconstructed from plate dimensions, never from the requested selectors.
    internal sealed class Simulation : IAssemblyPort,IEditPort {
        readonly Recipe r;
        readonly string fault;
        readonly List<State> states=new List<State>();
        readonly List<Observed> mates=new List<Observed>();
        int phase;
        Simulation(Recipe plan,string mode){r=plan;fault=mode;}
        public void OpenCopy(string path,Instance[] parts,string ground,Dictionary<string,string> names){
            Create(path);
            foreach(var i in parts){
                Insert(i,i.Id==ground);states.Last().Name=names[i.Id];
            }
            foreach(var s in r.Before){
                var a=states.Single(i=>i.Id==s.A.Instance);var b=states.Single(i=>i.Id==s.B.Instance);
                Mate(s,Geometry.Resolve(s.A,a.File,Faces(a.Id)),Geometry.Resolve(s.B,b.File,Faces(b.Id)));
            }
            if(fault=="source_mate")mates[0].KeyB="wrong";
            if(fault=="source_occurrence")states[0].Name="other-15";
        }
        public void RemoveMate(string id){
            int i=mates.FindIndex(s=>s.Id==id);
            Job.Need(i>=0,"missing deletion target");
            if(fault!="skipped_removal")mates.RemoveAt(i);
        }
        public void Create(string folder){Job.Need(phase==0,"already started");phase=1;}
        public void Insert(Instance i,bool ground){
            states.Add(new State{Id=i.Id,Name=i.Id+"-1",File=i.File,Config="Default",Fixed=ground,Constraint=ground?3:2,
                Origin=(double[])i.Origin.Clone(),Rotation=(double[])i.Rotation.Clone()});
        }
        public State[] Inventory(){return states.ToArray();}
        public Face[] Faces(string id){
            var file=states.Single(p=>p.Id==id).File;
            Job part=r.Plates[file];
            var faces=Geometry.PlateFaces(id,file,part,r.NeedsLines);
            if(phase==4)foreach(var edge in faces.Where(f=>f.Surface=="line")){
                switch(fault){
                    case "edge_reversed":
                        edge.Point=Geometry.EndPoint(edge);
                        edge.Direction=edge.Direction.Select(x=>-x).ToArray();break;
                    case "edge_identity":edge.Key+="changed";break;
                    case "edge_length":edge.Length+=.001;break;
                    case "edge_endpoint":
                        edge.Point=edge.Point.Zip(edge.Direction,(x,n)=>x+.001*n).ToArray();break;
                }
            }
            if(phase==4 && fault=="cam_path_missing")faces.RemoveAll(f=>f.Surface=="cam_path");
            if(fault=="ambiguous" || (phase==4 && fault=="cam_path_split" && faces.Any(f=>f.Surface=="cam_path"))){
                var other=faces.Where(f=>fault=="ambiguous" || f.Surface=="cam_path").Select(f=>new Face{Instance=id,File=file,Key="second"+f.Key,Surface=f.Surface,Point=f.Point,
                    Direction=f.Direction,Radius=f.Radius,Area=f.Area,Length=f.Length,ExteriorRim=f.ExteriorRim}).ToArray();
                faces.AddRange(other);
            }
            if(fault=="lost_identity"&&phase==4)foreach(var f in faces)f.Key+="changed";
            return faces.ToArray();
        }
        public void Mate(Step s,Face a,Face b){
            Job.Need(phase==1,"mate outside transaction");
            if(s.Kind=="rack_pinion"){
                mates.Add(new RackObserved{Id=s.Id,Kind=s.Kind,KeyA=a.Key,KeyB=b.Key,First=a.Instance,Second=b.Instance,
                    PitchDiameter=s.PitchDiameter,Reverse=s.Reverse});
            }else{
                bool locked=s.Kind=="concentric_locked" || (fault=="lock" && s.Kind=="concentric");
                mates.Add(new Observed{Id=s.Id,Kind=s.Kind,KeyA=a.Key,KeyB=b.Key,First=a.Instance,Second=b.Instance,
                    Alignment=s.Alignment,Locked=locked,Distance=s.Distance,Flip=s.Flip,
                    Min=s.Min,Max=s.Max,Numerator=s.Numerator,Denominator=s.Denominator,Reverse=s.Reverse});
            }
        }
        public Observed[] List(){return mates.ToArray();}
        public void Rebuild(){Job.Need(phase==1||phase==4,"rebuild outside transaction");}
        public int Interferences(){return fault=="interference"?1:0;}
        public void Save(string path){Job.Need(phase==1&&mates.Count==r.Steps.Count,"early save");phase=2;}
        public void Close(){
            Job.Need(phase==2||phase==4||(phase==1&&r.Operation=="discover"),"unexpected close");
            phase=phase==2?3:5;
        }
        public void Reopen(string path){
            Job.Need(phase==6,"copy must precede reopen");phase=4;
            var p=states[1];
            switch(fault){
                case "wrong_instance":mates[0].First=mates[0].Second;break;
                case "wrong_face":mates[0].KeyA="foreign";break;
                case "missing_mate":mates.RemoveAt(0);break;
                case "missing_part":states.RemoveAt(1);break;
                case "overconstrained":p.Constraint=4;break;
                case "fixed_follower":p.Fixed=true;break;
                case "config":p.Config="Unexpected";break;
                case "reference":p.File="Foreign.SLDPRT";break;
                case "translation":p.Origin[2]+=.01;break;
                case "rotation":for(int i=0;i<6;i++)p.Rotation[i]*=-1;break;
                case "lost_lock":mates.First(x=>x.Kind=="concentric_locked").Locked=false;break;
                case "rack_pitch":mates.OfType<RackObserved>().First().PitchDiameter+=.01;break;
                case "rack_reverse":mates.OfType<RackObserved>().First().Reverse^=true;break;
                case "cam_alignment":mates.First(x=>x.Kind=="cam_follower").Alignment=0;break;
                case "worm_reverse":mates.First(x=>x.Kind=="worm_gear").Reverse^=true;break;
                case "worm_ratio":mates.First(x=>x.Kind=="worm_gear").Denominator+=1;break;
                case "cam_order":case "rack_order":case "worm_order":{
                    var o=mates.First(x=>x.Kind==(fault=="cam_order"?"cam_follower":fault=="worm_order"?"worm_gear":"rack_pinion"));
                    string id=o.First,key=o.KeyA;
                    o.First=o.Second;o.Second=id;o.KeyA=o.KeyB;o.KeyB=key;break;}
                case "gear":mates.First(x=>x.Kind=="gear").Reverse^=true;break;
                case "limits":mates.First(x=>x.Kind=="limit_distance").Max+=1;break;
            }
        }
        internal static string[] Test(Recipe plan){
            Job.Need(plan.Imports.Count==0,"simulation only for generated plates");
            var faults=new List<string>{"baseline"};
            if(plan.Operation=="assemble"){
                faults.AddRange(new[]{"ambiguous","lost_identity","wrong_instance","wrong_face","missing_mate","missing_part",
                    "overconstrained","fixed_follower","config","reference","translation","rotation","interference"});
                if(plan.Steps.Any(s=>s.Kind=="concentric"))faults.Add("lock");
                if(plan.Steps.Any(s=>s.Kind=="concentric_locked"))faults.Add("lost_lock");
                if(plan.Steps.Any(s=>s.Kind=="rack_pinion"))faults.AddRange(new[]{"edge_reversed","edge_identity",
                    "edge_length","edge_endpoint","rack_pitch","rack_reverse","rack_order"});
                if(plan.Steps.Any(s=>s.Kind=="cam_follower"))faults.AddRange(new[]{"cam_order","cam_alignment"});
                if(plan.Steps.Any(s=>s.Kind=="gear"))faults.Add("gear");
                if(plan.Steps.Any(s=>s.Kind=="worm_gear"))faults.AddRange(new[]{"worm_reverse","worm_ratio","worm_order"});
                if(plan.Steps.Any(s=>s.A.Surface=="cam_path"))faults.AddRange(new[]{"cam_path_missing","cam_path_split"});
                if(plan.Steps.Any(s=>s.Kind=="limit_distance"))faults.Add("limits");
            }
            if(plan.Editing){
                faults.AddRange(new[]{"source_mate","source_occurrence"});
                if(plan.Before.Any(s=>!plan.Steps.Any(n=>Recipe.Same(n,s))))faults.Add("skipped_removal");
            }
            foreach(string fault in faults){
                var mock=new Simulation(plan,fault);
                var run=new AssemblyRun(plan,mock,(k,v)=>{});
                bool reject=fault!="baseline"&&fault!="interference"&&fault!="edge_reversed";
                int hits;
                try{
                    hits=run.Execute("source","copy",delegate{Job.Need(mock.phase==3,"close before transfer");mock.phase=6;});
                }catch(InvalidDataException){if(reject)continue;throw;}
                Job.Need(!reject && mock.phase==5 && hits==(fault=="interference"?1:0),"uncaught simulated defect: "+fault);
            }
            return faults.ToArray();
        }
    }
}
