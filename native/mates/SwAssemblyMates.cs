using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class SwAssembly {
        // Persistent references belong to the *part*. A repeated part shares a
        // table, but the occurrence ID is checked separately on each mate side.
        // SW can change byte representations during a rebuild. Never rely on
        // byte equality alone, or on the face enumeration order.
        readonly Dictionary<string,Dictionary<string,byte[]>> anchors=
            new Dictionary<string,Dictionary<string,byte[]>>();
        bool SameObject(object x,object y){
            return x!=null && y!=null && (ReferenceEquals(x,y) || app.IsSame(x,y)==1);
        }
        string Key(Slot s,IFace2 local,bool firstScan){
            // IEntity.GetComponent is only defined for assembly entities.
            // Local identity is checked against the owning part extension below.
            Job.Need(local!=null,"part-local face required: "+s.Id);
            var ext=(IModelDocExtension)loaded[s.File].Extension;
            var bytes=ext.GetPersistReference3(local) as byte[];
            Job.Need(bytes!=null && bytes.Length>0,"face has no persistent reference: "+s.Id);
            string key;
            using(var stream=new MemoryStream(bytes,false))key=Job.Sha(stream);
            var table=anchors[s.File];
            if(!table.ContainsKey(key)){
                if(firstScan)table.Add(key,bytes);
                else {
                    var matches=table.Where(x=>ext.IsSamePersistentID(x.Value,bytes)==1).Take(2).ToArray();
                    Job.Need(matches.Length==1,"unresolved or ambiguous persistent face: "+s.Id);
                    key=matches[0].Key;
                }
            }
            int status=0;
            var restored=ext.GetObjectByPersistReference3(table[key],out status) as IFace2;
            Job.Need(status==0 && SameObject(local,restored),"persistent reference resolved to wrong face: "+s.Id);
            return s.Id+"."+key;
        }
        string EntityKey(Slot s,object entity){
            Job.Need(entity is IFace2 && Find(((IEntity)entity).GetComponent() as IComponent2)==s,
                "wrong assembly face context: "+s.Id);
            var ext=(IModelDocExtension)loaded[s.File].Extension;
            var local=ext.GetCorrespondingEntity2(entity) as IFace2;
            Job.Need(local!=null && SameObject(entity,(object)s.Component.GetCorrespondingEntity(local)),
                "failed assembly-to-part face mapping: "+s.Id);
            return Key(s,local,false);
        }
        public Face[] Faces(string instance){
            Active();
            var s=slots[instance];
            Job.Need(Find(s.Component)==s,"component mapping changed");
            var solids=ArrayOf((object)((IPartDoc)loaded[s.File]).GetBodies2(0,false));
            Job.Need(solids.Length==1,"single solid required: "+instance);
            bool firstScan=!anchors.ContainsKey(s.File);
            if(firstScan)anchors.Add(s.File,new Dictionary<string,byte[]>());
            var results=new List<Face>();
            foreach(IFace2 face in ArrayOf((object)((IBody2)solids[0]).GetFaces())){
                var surf=face.GetSurface() as ISurface;
                Job.Need(surf!=null,"missing face surface: "+instance);
                bool plane=surf.IsPlane();
                if(!plane && !surf.IsCylinder())continue;
                var a=(plane?surf.PlaneParams:surf.CylinderParams) as double[];
                Job.Need(a!=null && a.Length==(plane?6:7) && a.All(Job.Finite),"invalid surface parameters");
                // IFace2.Normal follows the face, unlike the untrimmed plane's
                // parameterization. Cylinder axis sign is irrelevant to lookup.
                double[] normal=plane?(face.Normal as double[]):a.Skip(3).Take(3).ToArray();
                Job.Need(normal!=null && normal.Length==3 && normal.All(Job.Finite),"missing or invalid face direction");
                string key=Key(s,face,firstScan);
                object mapped=s.Component.GetCorrespondingEntity(face);
                Job.Need(EntityKey(s,mapped)==key,"face mapping lost local identity: "+instance);
                results.Add(new Face{
                    Instance=instance,File=s.File,Entity=mapped,Key=key,
                    Surface=plane?"plane":"cylinder",Direction=normal,
                    Point=a.Skip(plane?3:0).Take(3).Select(x=>1000*x).ToArray(),
                    Radius=plane?0:a[6]*1000,Area=face.GetArea()*1e6});
            }
            Job.Need(results.Count==anchors[s.File].Count,"part topology changed: "+instance);
            return results.ToArray();
        }

        const int Coincident=0,Concentric=1,Parallel=3,Distance=5,Gear=10;
        const string Prefix="MR_";
        static void ValidMate(IFeature f){
            bool warning;
            Job.Need(f!=null && !f.IsSuppressed() && f.GetErrorCode2(out warning)==0 && !warning,
                "missing, suppressed or invalid mate: "+(f==null?"unknown":f.Name));
        }
        public void Mate(Step step,Face a,Face b){
            Active(true);
            Job.Need(step.A.Instance!=step.B.Instance && a.Instance==step.A.Instance && b.Instance==step.B.Instance &&
                EntityKey(slots[a.Instance],a.Entity)==a.Key && EntityKey(slots[b.Instance],b.Entity)==b.Key,
                "wrong preselected pair: "+step.Id);
            if(editing)Job.Need(!List().Any(m=>Same(m.Id,step.Id)),"duplicate mate name: "+step.Id);
            doc.ClearSelection2(true);
            var pair=new[]{new DispatchWrapper(a.Entity),new DispatchWrapper(b.Entity)};
            object definition;
            switch(step.Kind){
                case "concentric":{
                    var d=assembly.CreateMateData(Concentric) as IConcentricMateFeatureData;
                    d.EntitiesToMate=pair;d.MateAlignment=step.Alignment;d.LockRotation=false;
                    Job.Need(!d.LockRotation,"unexpected rotation lock");
                    definition=d;break;}
                case "coincident":{
                    var d=assembly.CreateMateData(Coincident) as ICoincidentMateFeatureData;
                    d.EntitiesToMate=pair;d.MateAlignment=step.Alignment;
                    definition=d;break;}
                case "parallel":{
                    var d=assembly.CreateMateData(Parallel) as IParallelMateFeatureData;
                    d.EntitiesToMate=pair;d.MateAlignment=step.Alignment;
                    definition=d;break;}
                case "distance":case "limit_distance":{
                    var d=assembly.CreateMateData(Distance) as IDistanceMateFeatureData;
                    d.EntitiesToMate=pair;d.IsAdvancedMate=step.Kind=="limit_distance";
                    d.MateAlignment=step.Alignment;d.FlipDimension=step.Flip;
                    d.Distance=step.Distance*.001;
                    if(step.Kind=="limit_distance"){
                        d.MaximumDistance=step.Max*.001;d.MinimumDistance=step.Min*.001;
                    }
                    definition=d;break;}
                case "gear":{
                    var d=assembly.CreateMateData(Gear) as IGearMateFeatureData;
                    d.EntitiesToMate=pair;d.GearRatioNumerator=step.Numerator;
                    d.GearRatioDenominator=step.Denominator;d.Reverse=step.Reverse;
                    definition=d;break;}
                default:throw new NotSupportedException(step.Kind);
            }
            Active(true);
            var f=assembly.CreateMate(definition) as IFeature;
            Job.Need(f!=null,"CreateMate failed: "+step.Id);
            f.Name=Prefix+step.Id;
            Job.Need(f.Name==Prefix+step.Id,"mate name unavailable: "+step.Id);
            if(editing)dirtyCopy=true;
            doc.ClearSelection2(true);
        }
        string Side(IMate2 mate,int index,out string instance){
            var e=(IMateEntity2)mate.MateEntity(index);
            Job.Need(e!=null,"missing mate entity");
            var s=Find((IComponent2)e.ReferenceComponent);
            instance=s.Id;
            return EntityKey(s,(object)e.Reference);
        }
        Observed ReadMate(IFeature f){
            ValidMate(f);
            var mate=f.GetSpecificFeature2() as IMate2;
            Job.Need(mate!=null && f.Name.StartsWith(Prefix,StringComparison.Ordinal) &&
                mate.GetMateEntityCount()==2,"foreign or unsupported mate: "+f.Name);
            var o=new Observed{Id=f.Name.Substring(Prefix.Length)};
            o.KeyA=Side(mate,0,out o.First);o.KeyB=Side(mate,1,out o.Second);
            Job.Need(o.First!=o.Second,"mate binds the same instance twice: "+f.Name);
            if(mate.Type!=Gear)o.Alignment=mate.Alignment;
            switch(mate.Type){
                case Concentric:
                    o.Kind="concentric";o.Locked=(f.GetDefinition() as IConcentricMateFeatureData).LockRotation;break;
                case Coincident:o.Kind="coincident";break;
                case Parallel:o.Kind="parallel";break;
                case Distance:{
                    var d=f.GetDefinition() as IDistanceMateFeatureData;
                    o.Kind=d.IsAdvancedMate?"limit_distance":"distance";
                    o.Distance=d.Distance*1000;o.Flip=d.FlipDimension;
                    if(d.IsAdvancedMate){o.Min=d.MinimumDistance*1000;o.Max=d.MaximumDistance*1000;}
                    break;}
                case Gear:{
                    var d=f.GetDefinition() as IGearMateFeatureData;
                    o.Kind="gear";o.Numerator=d.GearRatioNumerator;
                    o.Denominator=d.GearRatioDenominator;o.Reverse=d.Reverse;
                    break;}
                default:throw new InvalidDataException("unexpected mate type: "+mate.Type);
            }
            return o;
        }
        IEnumerable<IFeature> MateFeatures(){
            // Enumerate the actual MateGroup each time, including after reopen.
            // Never report the planned steps or stale feature pointers as mates.
            for(var f=doc.FirstFeature() as IFeature;f!=null;f=f.GetNextFeature() as IFeature){
                if(f.GetTypeName2()!="MateGroup")continue;
                for(var child=f.GetFirstSubFeature() as IFeature;child!=null;child=child.GetNextSubFeature() as IFeature){
                    yield return child;
                }
            }
        }
        public Observed[] List(){
            Active();
            var result=MateFeatures().Select(ReadMate).ToArray();
            Job.Need(result.Select(m=>m.Id).Distinct(StringComparer.OrdinalIgnoreCase).Count()==result.Length,
                "ambiguous mate feature name");
            foreach(var s in slots.Values){
                var attached=ArrayOf((object)s.Component.GetMates());
                Job.Need(attached.All(m=>m is IMate2) &&
                    attached.Length==result.Count(m=>m.First==s.Id || m.Second==s.Id),
                    "component and assembly mate counts disagree: "+s.Id);
            }
            return result;
        }
    }
}
