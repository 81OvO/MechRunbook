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
        // byte equality alone, or on entity enumeration order.
        readonly Dictionary<string,Dictionary<string,byte[]>> anchors=
            new Dictionary<string,Dictionary<string,byte[]>>();
        bool SameObject(object x,object y){
            return x!=null && y!=null && (ReferenceEquals(x,y) || app.IsSame(x,y)==1);
        }
        bool Supported(object entity){
            return entity is IFace2 || (includeLines && entity is IEdge);
        }
        bool SameKind(object a,object b){
            return Supported(a) && Supported(b) && (a is IEdge)==(b is IEdge);
        }
        string Key(Slot s,object local,bool firstScan){
            // IEntity.GetComponent is only defined for assembly entities.
            // Local identity is checked against the owning part extension below.
            Job.Need(Supported(local),"part-local face or edge required: "+s.Id);
            var ext=(IModelDocExtension)loaded[s.File].Extension;
            var bytes=ext.GetPersistReference3(local) as byte[];
            Job.Need(bytes!=null && bytes.Length>0,"entity has no persistent reference: "+s.Id);
            string key;
            using(var stream=new MemoryStream(bytes,false))key=Job.Sha(stream);
            var table=anchors[s.File];
            if(!table.ContainsKey(key)){
                if(firstScan)table.Add(key,bytes);
                else {
                    var matches=table.Where(x=>ext.IsSamePersistentID(x.Value,bytes)==1).Take(2).ToArray();
                    Job.Need(matches.Length==1,"unresolved or ambiguous persistent entity: "+s.Id);
                    key=matches[0].Key;
                }
            }
            int status=0;
            object restored=ext.GetObjectByPersistReference3(table[key],out status);
            Job.Need(status==0 && SameKind(local,restored) && SameObject(local,restored),
                "persistent reference resolved to wrong entity: "+s.Id);
            return s.Id+"."+key;
        }
        string EntityKey(Slot s,object entity){
            Job.Need(Supported(entity) && Find(((IEntity)entity).GetComponent() as IComponent2)==s,
                "wrong assembly entity context: "+s.Id);
            var ext=(IModelDocExtension)loaded[s.File].Extension;
            object local=ext.GetCorrespondingEntity2(entity);
            Job.Need(SameKind(local,entity) && SameObject(entity,(object)s.Component.GetCorrespondingEntity(local)),
                "failed assembly-to-part entity mapping: "+s.Id);
            return Key(s,local,false);
        }
        static double[] VertexPoint(IVertex v){
            var p=v==null?null:v.GetPoint() as double[];
            Job.Need(p!=null && p.Length==3 && p.All(Job.Finite),"invalid straight edge endpoint");
            return p.Select(x=>x*1000).ToArray();
        }
        IEnumerable<Face> Lines(Slot s,IBody2 body,bool firstScan){
            foreach(IEdge edge in ArrayOf((object)body.GetEdges())){
                var curve=edge.GetCurve() as ICurve;
                Job.Need(curve!=null,"missing edge curve: "+s.Id);
                if(!curve.IsLine())continue;
                var adjacent=ArrayOf((object)edge.GetTwoAdjacentFaces2());
                if(adjacent.Length!=2 || !(adjacent[0] is IFace2) || !(adjacent[1] is IFace2) ||
                    SameObject(adjacent[0],adjacent[1]))continue; // ignore periodic seams
                var start=VertexPoint(edge.GetStartVertex() as IVertex);
                var end=VertexPoint(edge.GetEndVertex() as IVertex);
                var delta=end.Zip(start,(x,y)=>x-y).ToArray();
                double length=Math.Sqrt(delta.Sum(x=>x*x));
                Job.Need(Job.Finite(length) && length>0,"invalid straight edge length: "+s.Id);
                string key=Key(s,edge,firstScan);
                object mapped=s.Component.GetCorrespondingEntity(edge);
                Job.Need(mapped is IEdge && EntityKey(s,mapped)==key,"edge mapping lost local identity: "+s.Id);
                yield return new Face{Instance=s.Id,File=s.File,Entity=mapped,Key=key,Surface="line",
                    Point=start,Direction=delta.Select(x=>x/length).ToArray(),Length=length};
            }
        }
        static bool ExteriorRim(IFace2 face,ISurface surface,double[] cylinder,Job disk){
            // Inspect the actual part-local face, including on the relocated copy.
            // The bore and the rim can have equal axis directions. Distinguish
            // them by outward face sense, area and the two circular trims.
            double radius=disk.Width/2;
            if(Math.Abs(cylinder[6]*1000-radius)>1e-5 || Math.Abs(cylinder[0]*1000-radius)>1e-5 ||
               Math.Abs(cylinder[1]*1000-radius)>1e-5 ||
               Math.Sqrt(cylinder[3]*cylinder[3]+cylinder[4]*cylinder[4])>1e-6)return false;
            double area=2*Math.PI*radius*disk.Depth;
            if(Math.Abs(face.GetArea()*1e6-area)>Math.Max(1e-5,area*1e-7))return false;
            var uv=face.GetUVBounds() as double[];
            if(uv==null || uv.Length!=4 || !uv.All(Job.Finite))return false;
            var sample=surface.Evaluate((uv[0]+uv[1])/2,(uv[2]+uv[3])/2,0,0) as double[];
            if(sample==null || sample.Length!=6 || !sample.All(Job.Finite))return false;
            double radial=(sample[0]*1000-radius)*sample[3]+(sample[1]*1000-radius)*sample[4];
            if((face.FaceInSurfaceSense()?-radial:radial)<=0)return false;
            bool low=false,high=false;
            foreach(IEdge edge in ArrayOf((object)face.GetEdges())){
                var curve=edge.GetCurve() as ICurve;
                if(curve==null)return false;
                if(curve.IsLine())continue; // periodic seam
                if(!curve.IsCircle())return false;
                var circle=curve.CircleParams as double[];
                if(circle==null || circle.Length!=7 || !circle.All(Job.Finite) ||
                    Math.Abs(circle[0]*1000-radius)>1e-5 || Math.Abs(circle[1]*1000-radius)>1e-5 ||
                    Math.Abs(circle[6]*1000-radius)>1e-5)return false;
                double z=circle[2]*1000;
                if(Math.Abs(z)<=1e-5)low=true;
                else if(Math.Abs(z-disk.Depth)<=1e-5)high=true;
                else return false;
            }
            return low && high;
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
                Job disk;
                results.Add(new Face{
                    Instance=instance,File=s.File,Entity=mapped,Key=key,
                    ExteriorRim=!plane && camDisks.TryGetValue(instance,out disk) && ExteriorRim(face,surf,a,disk),
                    Surface=plane?"plane":"cylinder",Direction=normal,
                    Point=a.Skip(plane?3:0).Take(3).Select(x=>1000*x).ToArray(),
                    Radius=plane?0:a[6]*1000,Area=face.GetArea()*1e6});
            }
            if(includeLines)results.AddRange(Lines(s,(IBody2)solids[0],firstScan));
            Job.Need(results.Count==anchors[s.File].Count,"part topology changed: "+instance);
            return results.ToArray();
        }

        const int Coincident=0,Concentric=1,Parallel=3,Distance=5,CamFollower=9,Gear=10,RackPinion=13;
        const int CamPath=0,Follower=1,Closest=2;
        const int RackSide=0,PinionSide=1,PitchDiameterMode=0;
        const string Prefix="MR_";
        static void ValidMate(IFeature f){
            bool warning;
            Job.Need(f!=null && !f.IsSuppressed() && f.GetErrorCode2(out warning)==0 && !warning,
                "missing, suppressed or invalid mate: "+(f==null?"unknown":f.Name));
        }
        object CamSelection(ISelectionMgr selection,Face f,int mark,bool append){
            var data=selection.CreateSelectData();
            data.Mark=mark;
            Job.Need(f.ExteriorRim && f.Entity is IFace2 && ((IEntity)f.Entity).Select4(append,data) &&
                selection.GetSelectedObjectCount2(mark)==1,"cam selection failed: "+f.Instance);
            object selected=selection.GetSelectedObject6(1,mark);
            Job.Need(selected is IFace2 && EntityKey(slots[f.Instance],selected)==f.Key,
                "wrong selected cam occurrence or face: "+f.Instance);
            return selected;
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
                case "concentric":case "concentric_locked":{
                    var d=assembly.CreateMateData(Concentric) as IConcentricMateFeatureData;
                    bool locked=step.Kind=="concentric_locked";
                    d.EntitiesToMate=pair;d.MateAlignment=step.Alignment;d.LockRotation=locked;
                    Job.Need(d.LockRotation==locked,"cannot set requested rotation lock: "+step.Id);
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
                case "cam_follower":{
                    var selection=(ISelectionMgr)doc.SelectionManager;
                    object pathFace=CamSelection(selection,a,1,false);
                    object followerFace=CamSelection(selection,b,8,true);
                    Job.Need(selection.GetSelectedObjectCount2(-1)==2,"unexpected cam selection count");
                    var d=assembly.CreateMateData(CamFollower) as ICamFollowerMateFeatureData;
                    Job.Need(d!=null,"cam mate data unavailable");
                    d.EntitiesToMate[CamPath]=pathFace;
                    d.EntitiesToMate[Follower]=followerFace;
                    d.MateAlignment=Closest;
                    Job.Need(d.MateAlignment==Closest,"cannot request closest cam alignment");
                    definition=d;break;}
                case "rack_pinion":{
                    var d=assembly.CreateMateData(RackPinion) as IRackPinionMateFeatureData;
                    Job.Need(d!=null && a.Surface=="line" && a.Entity is IEdge &&
                        b.Surface=="cylinder" && b.Entity is IFace2,"rack edge and pinion face required");
                    d.EntitiesToMate[RackSide]=a.Entity;
                    d.EntitiesToMate[PinionSide]=b.Entity;
                    d.DiameterType=PitchDiameterMode;
                    d.DiameterVal=step.PitchDiameter*.001;d.Reverse=step.Reverse;
                    Job.Need(d.DiameterType==PitchDiameterMode && d.Reverse==step.Reverse &&
                        Math.Abs(d.DiameterVal*1000-step.PitchDiameter)<=1e-5,"invalid rack definition: "+step.Id);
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
        string DefinitionKey(object reference,string instance,bool edge){
            // The indexed definition can return a dispatch or a one-item SAFEARRAY.
            var array=reference as Array;
            if(array!=null){
                Job.Need(array.Rank==1 && array.Length==1,"ambiguous mechanical mate reference: "+instance);
                reference=array.GetValue(array.GetLowerBound(0));
            }
            Job.Need(edge?reference is IEdge:reference is IFace2,"wrong mechanical mate entity role: "+instance);
            return EntityKey(slots[instance],reference);
        }
        Observed ReadMate(IFeature f){
            ValidMate(f);
            var mate=f.GetSpecificFeature2() as IMate2;
            Job.Need(mate!=null && f.Name.StartsWith(Prefix,StringComparison.Ordinal) &&
                mate.GetMateEntityCount()==2,"foreign or unsupported mate: "+f.Name);
            Observed o=mate.Type==RackPinion?new RackObserved():new Observed();
            o.Id=f.Name.Substring(Prefix.Length);
            o.KeyA=Side(mate,0,out o.First);o.KeyB=Side(mate,1,out o.Second);
            Job.Need(o.First!=o.Second,"mate binds the same instance twice: "+f.Name);
            if(mate.Type!=Gear && mate.Type!=RackPinion)o.Alignment=mate.Alignment;
            switch(mate.Type){
                case Concentric:
                    o.Locked=(f.GetDefinition() as IConcentricMateFeatureData).LockRotation;
                    o.Kind=o.Locked?"concentric_locked":"concentric";break;
                case Coincident:o.Kind="coincident";break;
                case Parallel:o.Kind="parallel";break;
                case Distance:{
                    var d=f.GetDefinition() as IDistanceMateFeatureData;
                    o.Kind=d.IsAdvancedMate?"limit_distance":"distance";
                    o.Distance=d.Distance*1000;o.Flip=d.FlipDimension;
                    if(d.IsAdvancedMate){o.Min=d.MinimumDistance*1000;o.Max=d.MaximumDistance*1000;}
                    break;}
                case CamFollower:{
                    var d=f.GetDefinition() as ICamFollowerMateFeatureData;
                    Job.Need(d!=null && d.MateAlignment==Closest && o.Alignment==d.MateAlignment &&
                        DefinitionKey((object)d.EntitiesToMate[CamPath],o.First,false)==o.KeyA &&
                        DefinitionKey((object)d.EntitiesToMate[Follower],o.Second,false)==o.KeyB,
                        "cam definition, order or alignment mismatch: "+o.Id);
                    o.Kind="cam_follower";break;}
                case RackPinion:{
                    var d=f.GetDefinition() as IRackPinionMateFeatureData;
                    Job.Need(d!=null && d.DiameterType==PitchDiameterMode &&
                        DefinitionKey((object)d.EntitiesToMate[RackSide],o.First,true)==o.KeyA &&
                        DefinitionKey((object)d.EntitiesToMate[PinionSide],o.Second,false)==o.KeyB,
                        "rack definition, order or diameter mode mismatch: "+o.Id);
                    o.Kind="rack_pinion";o.Reverse=d.Reverse;
                    ((RackObserved)o).PitchDiameter=d.DiameterVal*1000;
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
