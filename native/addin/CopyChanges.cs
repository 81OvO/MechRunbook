using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using SolidWorks.Interop.sldworks;
using D = System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Live {
    // Track only detached observations across solve boundaries. A new graph
    // rebinds the exact part, configuration, occurrence and faces for each step.
    internal sealed class CopyChanges {
        readonly CadRun run;
        readonly Func<CadModel> graph;
        readonly Action<CadModel> beforeReplace;
        readonly Action<bool> rebind;
        readonly Dictionary<string,string> geometry;
        readonly Dictionary<string,D> instances;
        readonly Dictionary<string,D> mates;
        readonly Dictionary<string,string> aliases;
        readonly string configuration;
        readonly HashSet<string> replaced=new HashSet<string>();
        internal CopyChanges(CadRun run,Func<CadModel> graph,Action<CadModel> prepare,Action<bool> rebind,D before) {
            beforeReplace=prepare;
            if(prepare!=null)geometry=((D[])before["parts"]).ToDictionary(p=>(string)p["file"],RebindPolicy.Geometry);
            this.run=run; this.graph=graph; this.rebind=rebind;
            configuration=(string)before["configuration"];
            instances=((D[])before["instances"]).ToDictionary(i=>(string)i["instance"]);
            aliases=instances.Keys.ToDictionary(k=>k);
            mates=((List<D>)before["mates"]).ToDictionary(m=>(string)m["name"],StringComparer.OrdinalIgnoreCase);
            CadInput.Check(instances.Count>0,"Empty assembly");
        }
        internal void Audit(D model,bool reopen) {
            CadInput.Check((string)model["configuration"]==configuration && (int)model["needs_rebuild"]==0,
                "Configuration changed or pending rebuild");
            if(geometry!=null) {
                var parts=(D[])model["parts"];
                CadInput.Check(parts.Length==geometry.Count &&
                    parts.All(p=>geometry[(string)p["file"]]==RebindPolicy.Geometry(p)),
                    "Replacement part geometry changed on rebuild, save or reopen");
            }
            var rows=(D[])model["instances"];
            CadInput.Check(rows.Length==instances.Count,"Unexpected component count");
            foreach(var actual in rows) {
                var expected=instances[(string)actual["instance"]];
                CadInput.Check(new[]{"id","file","fixed","configuration","hidden"}.All(k=>Equals(expected[k],actual[k])),
                    "Unrequested component change");
                if (reopen)
                    CadInput.Check(Equals(actual["constrained"],expected["constrained"]) &&
                        ((double[])actual["transform"]).Zip((double[])expected["transform"],(x,y)=>Math.Abs(x-y)).All(v=>v<1e-8),
                        "Pose or constraint status changed after save/reopen");
                else instances[(string)actual["instance"]]=actual;
            }
            var observed=(List<D>)model["mates"];
            CadInput.Check(observed.Count==mates.Count && observed.All(m=>CadModel.Json(m)==CadModel.Json(mates[(string)m["name"]])),
                "Unexpected mate, lost definition or reference drift");
        }
        internal static void WriteGuard(CadModel model) {
            model.Active();
            CadInput.Check(!model.Doc.IsOpenedReadOnly() && model.Assembly!=null && model.Doc.IsEditingSelf(),
                           "Expected active writable working assembly");
        }
        void Delete(CadModel model,CadAction item) {
            D expected;
            CadInput.Check(mates.TryGetValue(item.Name,out expected) && (string)expected["name"]==item.Name,
                "Mate not found: "+item.Name);
            var target=model.MateGroup().Single(f=>f.Name==item.Name);
            CadInput.Check(CadModel.Json(model.ReadMate(target,true))==CadModel.Json(expected) &&
                CadModel.Items((object)target.GetChildren()).Length==0,"Mate changed or has dependents");
            var sm=(ISelectionMgr)model.Doc.SelectionManager;
            CadInput.Check(target.Select2(false,0) && sm.GetSelectedObjectCount2(-1)==1,
                "Could not select mate");
            var selected=sm.GetSelectedObject6(1,-1);
            var feature=selected as IFeature;
            CadInput.Check(feature!=null ? feature.Name==item.Name && feature.GetID()==target.GetID() &&
                feature.GetSpecificFeature2() is IMate2 : selected is IMate2 && model.Same(selected,(object)target.GetSpecificFeature2()),
                "Mate selection mismatch");
            WriteGuard(model);
            run.Call("DeleteSelection2");
            CadInput.Check(((IModelDocExtension)model.Doc.Extension).DeleteSelection2(0),"Mate deletion failed");
            mates.Remove(item.Name);
        }
        void Replace(CadModel model,CadAction item) {
            var c=model.Components[item.Name];
            var before=instances[item.Name];
            CadInput.Check(replaced.Add(item.Name) && aliases[item.Name]==item.Name &&
                !c.IsPatternInstance() && (string)before["file"]!=item.File &&
                CadModel.Items((object)c.GetMates()).Length==0 &&
                !mates.Values.Any(m=>((List<D>)m["sides"]).Any(s=>(string)s["instance"]==item.Name)),
                "Replace a non-pattern occurrence once, deleting its mates explicitly first");
            var sm=(ISelectionMgr)model.Doc.SelectionManager;
            CadInput.Check(c.Select4(false,null,false) && sm.GetSelectedObjectCount2(-1)==1,"Component selection failed");
            model.Own(item.Name,sm.GetSelectedObject6(1,-1) as IComponent2);
            var part=model.Parts[item.File];
            string path=part.GetPathName(), configuration=CadModel.Config(part);
            WriteGuard(model);
            beforeReplace(model);
            WriteGuard(model);
            model.Own(item.Name,sm.GetSelectedObject6(1,-1) as IComponent2);
            CadInput.Check(sm.GetSelectedObjectCount2(-1)==1,"Replacement selection drift");
            run.Call("ReplaceComponents2");
            // Select just this top-level occurrence. No automatic mate repair.
            bool changed=false;
            try { changed=model.Assembly.ReplaceComponents2(path,configuration,false,1,false); }
            finally { rebind(changed); }
            CadInput.Check(changed,"Replacement failed");
            var after=graph();
            var others=instances.Keys.Where(k=>k!=item.Name).ToArray();
            CadInput.Check(others.All(k=>after.States.ContainsKey(k)) && after.States.Count==instances.Count,
                           "Unexpected replacement scope");
            var updated=after.States.Single(p=>!others.Contains(p.Key));
            CadInput.Check((string)updated.Value["file"]==item.File && (string)updated.Value["configuration"]==configuration &&
                Equals(updated.Value["fixed"],before["fixed"]) && Equals(updated.Value["hidden"],before["hidden"]) &&
                (!aliases.ContainsKey(updated.Key) || updated.Key==item.Name),"Replacement binding mismatch");
            aliases[item.Name]=updated.Key;
            instances.Remove(item.Name);
            instances.Add(updated.Key,updated.Value);
        }
        object Side(CadModel model,D side,int ordinal,out D expected) {
            string original=(string)side["instance"], name=aliases[original], key=(string)side["face"];
            string actual=model.ResolveAlias(name,original,key);
            expected=new D{{"instance",name},{"face",actual}};
            return model.Pick(name,actual,ordinal);
        }
        void Add(CadModel model,CadAction item) {
            CadInput.Check(!mates.ContainsKey(item.Name),"Duplicate mate name");
            D a,b;
            object first=Side(model,item.A,1,out a), second=Side(model,item.B,2,out b);
            var pair=new[]{new DispatchWrapper(first),new DispatchWrapper(second)};
            var assembly=model.Assembly;
            var surfaces=pair.Select(p=>(ISurface)((IFace2)p.WrappedObject).GetSurface()).ToArray();
            CadInput.Check(surfaces.All(s=>item.Kind=="concentric"?s.IsCylinder():s.IsPlane()),
                "Expected two cylinders for concentric or two planes for the other mate types");
            object data;
            int type;
            run.Guard();
            run.Call("CreateMateData");
            switch (item.Kind) {
            case "coincident": {
                type=0;
                var d=(ICoincidentMateFeatureData)assembly.CreateMateData(type);
                d.EntitiesToMate=pair; d.MateAlignment=item.Alignment; data=d; break;
            }
            case "concentric": {
                type=1;
                var d=(IConcentricMateFeatureData)assembly.CreateMateData(type);
                d.EntitiesToMate=pair; d.MateAlignment=item.Alignment; d.LockRotation=false; data=d; break;
            }
            case "parallel": {
                type=3;
                var d=(IParallelMateFeatureData)assembly.CreateMateData(type);
                d.EntitiesToMate=pair; d.MateAlignment=item.Alignment; data=d; break;
            }
            case "distance": {
                type=5;
                var d=(IDistanceMateFeatureData)assembly.CreateMateData(type);
                d.EntitiesToMate=pair; d.MateAlignment=item.Alignment; d.IsAdvancedMate=false;
                d.FlipDimension=item.Flip; d.Distance=item.Distance*0.001; data=d; break;
            }
            default: throw new InvalidDataException("Unsupported mate type");
            }
            WriteGuard(model);
            run.Call("CreateMate");
            var f=assembly.CreateMate(data) as IFeature;
            CadInput.Check(f!=null,"CreateMate returned no feature");
            WriteGuard(model);
            f.Name=item.Name;
            var read=model.ReadMate(f,true);
            CadInput.Check((string)read["name"]==item.Name && (int)read["type"]==type &&
                (int)read["alignment"]==item.Alignment &&
                CadModel.Json(read["sides"])==CadModel.Json(new[]{a,b}) &&
                (type!=1 || !(bool)read["locked"]) &&
                (type!=5 || (Math.Abs((double)read["distance_mm"]-item.Distance)<=1e-5 && (bool)read["flip"]==item.Flip)),
                "New mate readback mismatch");
            mates.Add(item.Name,read);
        }
        internal void Apply(CadAction item) {
            var model=graph();
            WriteGuard(model);
            model.Doc.ClearSelection2(true);
            try {
                switch(item.Op) {
                case "delete": Delete(model,item); break;
                case "replace": Replace(model,item); break;
                case "add": Add(model,item); break;
                default: throw new InvalidDataException("Unknown operation");
                }
            } finally { model.Doc.ClearSelection2(true); }
        }
    }
}
