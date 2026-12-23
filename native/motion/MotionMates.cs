using System;
using System.Collections.Generic;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Motion {
    // The host must supply assembly-context entities from the reviewed initial pose.
    // Directions are the corresponding unit axes/normals in world coordinates.
    public sealed class MateGeometry {
        public object ParentEntity,PartEntity;
        public double[] ParentDirection,PartDirection;
        public bool AntiAligned,FlipDimension;
        // For a gear/rack, the sign of the measured parent->part map with Reverse=false.
        public int UnreversedSign;
        // Actual initial positive absolute angle in degrees / separation in mm.
        public double? Initial;
    }

    // Library only. No session lookup, document creation, save, close or file operations.
    public sealed class MotionMates {
        readonly Plan plan;
        readonly IModelDoc2 doc;
        readonly IAssemblyDoc assembly;
        readonly Action assertOwned;
        readonly Func<MateCall,MateGeometry> geometry;
        readonly Dictionary<string,IComponent2> parts=new Dictionary<string,IComponent2>();
        readonly Dictionary<string,double[]> initial=new Dictionary<string,double[]>();
        readonly HashSet<string> grounded=new HashSet<string>();
        readonly List<IFeature> features=new List<IFeature>();
        const int Coincident=0,Concentric=1,Parallel=3,Distance=5,Angle=6,Gear=10,Rack=13,Lock=16;

        MotionMates(Plan p,IModelDoc2 model,Action check,Func<MateCall,MateGeometry> bind){
            plan=p;doc=model;assertOwned=check;geometry=bind;
            Guard();assembly=(IAssemblyDoc)doc;
        }
        static void Need(bool ok,string reason){if(!ok)throw new InvalidOperationException(reason);}
        static double Dot(double[] a,double[] b){return a.Zip(b,(x,y)=>x*y).Sum();}
        static bool Near(double a,double b){return Canonical.Finite(a) && Math.Abs(a-b)<=1e-9;}
        void Guard(){
            assertOwned();
            Need(doc.GetType()==2 && string.IsNullOrEmpty(doc.GetPathName()) && !doc.IsOpenedReadOnly(),
                "expected an exclusive, new, writable unsaved assembly");
        }
        static double[] Pose(IComponent2 part){
            var tr=(IMathTransform)part.Transform2;
            Need(tr!=null,"missing component transform");
            var v=(double[])tr.ArrayData;
            Need(v!=null && v.Length>=13 && v.All(Canonical.Finite) && Near(v[12],1),"invalid transform");
            for(int i=0;i<3;i++)for(int j=i;j<3;j++)
                Need(Near(Enumerable.Range(0,3).Sum(k=>v[3*i+k]*v[3*j+k]),i==j?1:0),"non-rigid initial pose");
            double det=v[0]*(v[4]*v[8]-v[5]*v[7])-v[1]*(v[3]*v[8]-v[5]*v[6])+v[2]*(v[3]*v[7]-v[4]*v[6]);
            Need(Near(det,1),"mirrored component not supported");
            return v;
        }
        void CheckPoses(){
            Guard();
            foreach(var kv in parts){
                var a=initial[kv.Key];var b=Pose(kv.Value);
                for(int k=0;k<12;k++)Need(Math.Abs(a[k]-b[k])<=(k<9?
                    Math.Min(1e-6,plan.AngleTol*Math.PI/180):Math.Min(1e-8,plan.LengthTol*0.001)),
                    "mate changed initial position or phase: "+kv.Key);
            }
        }
        void BindComponents(Func<string,IComponent2> resolve){
            Guard();
            var inventory=(object[])assembly.GetComponents(true);
            Need(inventory!=null && inventory.Length==plan.Moving.Count+1 &&
                !assembly.HasUnloadedComponents() && assembly.GetLightWeightComponentCount()==0,
                "expected complete flat assembly");
            var distinct=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach(string id in new[]{plan.Base}.Concat(plan.Moving)){
                Guard();IComponent2 part=resolve(id);Guard();
                Need(part!=null && inventory.Any(c=>ReferenceEquals(c,part)) && distinct.Add(part.Name2),
                    "missing, foreign or repeated instance: "+id);
                int state=part.GetSuppression2();
                Need((state==2 || state==3) && !part.IsEnvelope() && !part.IsSuppressed() &&
                    ((IModelDoc2)part.GetModelDoc2()).GetType()==1,"expected a resolved leaf part");
                var existing=(object[])part.GetMates();
                Need(existing==null || existing.Length==0,"expected no existing mates: "+id);
                parts.Add(id,part);initial.Add(id,Pose(part));
            }
            grounded.Add(plan.Base);
            foreach(var call in plan.Calls)if(call.Kind=="lock" && grounded.Contains(call.Parent))
                grounded.Add(call.Part);
        }
        void Fix(MateCall call){
            IComponent2 part=parts[call.Part];bool fix=call.Kind=="fix";
            if(part.IsFixed()==fix)return;
            Guard();doc.ClearSelection2(true);
            try{
                Need(part.Select4(false,null,false),"component selection failed");
                var selected=(ISelectionMgr)doc.SelectionManager;
                Need(selected.GetSelectedObjectCount2(-1)==1 && ReferenceEquals(selected.GetSelectedObject6(1,-1),part),
                    "unexpected component selection");
                Guard();
                if(fix)assembly.FixComponent();else assembly.UnfixComponent();
                Need(part.IsFixed()==fix,"fix/float readback failed");
            }finally{Guard();doc.ClearSelection2(true);}
        }
        static bool Unit(double[] v){return v!=null && v.Length==3 && v.All(Canonical.Finite) && Near(Dot(v,v),1);}
        static void Entity(object raw,IComponent2 expected,string shape,double[] world,double[] axis,bool normal){
            var entity=raw as IEntity;
            Need(entity!=null && ReferenceEquals(entity.GetComponent(),expected),"entity owner does not match plan");
            Need(Unit(world) && Near(Math.Abs(Dot(world,axis)),normal?0:1),"incorrect world direction");
            if(shape=="line"){
                var edge=raw as IEdge;
                Need(edge!=null && ((ICurve)edge.GetCurve()).IsLine(),"rack requires a linear edge");
            }else{
                var face=raw as IFace2;
                Need(face!=null,"expected face");
                var surface=(ISurface)face.GetSurface();
                Need(shape=="cylinder"?surface.IsCylinder():surface.IsPlane(),"unexpected mating surface");
            }
        }
        MateGeometry Bind(MateCall c){
            if(c.Kind=="lock")return null;
            Guard();var g=geometry(c);Guard();
            Need(g!=null,"missing audited geometry: "+c.Kind+" "+c.Part);
            bool coupled=c.Kind=="gear" || c.Kind=="rack_pinion";
            bool normal=c.Kind=="parallel" || c.Kind=="limit_angle";
            string shape=coupled || c.Kind=="concentric"?"cylinder":"plane";
            Entity(g.ParentEntity,parts[c.Parent],shape,g.ParentDirection,coupled?plan.Axes[c.Parent]:c.Axis,normal);
            Entity(g.PartEntity,parts[c.Part],c.Kind=="rack_pinion"?"line":shape,g.PartDirection,c.Axis,normal);
            if(coupled){
                Need(Math.Abs(g.UnreversedSign)==1,"transmission sign must be calibrated for the selected entities");
                if(c.Kind=="gear" && !Near(Math.Abs(Dot(c.Axis,plan.Axes[c.Parent])),1))
                    throw new NotSupportedException("this template supports parallel gear axes only");
            }
            if(c.Kind=="limit_angle" || c.Kind=="limit_distance"){
                Need(g.Initial.HasValue && Canonical.Finite(g.Initial.Value),"missing absolute initial dimension");
                double lo=g.Initial.Value+c.Lower,hi=g.Initial.Value+c.Upper;
                if(!Canonical.Finite(lo) || !Canonical.Finite(hi) || lo<0 || lo>=hi ||
                    (c.Kind=="limit_angle" && hi>180))
                    throw new NotSupportedException("limit needs a positive reference and a nonwrapping 0..180 degree angle");
            }
            return g;
        }
        static DispatchWrapper[] Pair(object a,object b){
            return new[]{new DispatchWrapper(a),new DispatchWrapper(b)};
        }
        object Definition(MateCall c,MateGeometry g,out int type){
            int align=g==null?0:(g.AntiAligned?1:0);
            object[] pair=g==null?Pair(parts[c.Parent],parts[c.Part]):Pair(g.ParentEntity,g.PartEntity);
            switch(c.Kind){
                case "lock":{
                    type=Lock;var d=(ILockMateFeatureData)assembly.CreateMateData(type);
                    d.EntitiesToMate=pair;return d;}
                case "concentric":{
                    type=Concentric;var d=(IConcentricMateFeatureData)assembly.CreateMateData(type);
                    d.EntitiesToMate=pair;d.MateAlignment=align;d.LockRotation=false;
                    Need(!d.LockRotation,"joint must rotate");return d;}
                case "coincident":{
                    type=Coincident;var d=(ICoincidentMateFeatureData)assembly.CreateMateData(type);
                    d.EntitiesToMate=pair;d.MateAlignment=align;return d;}
                case "parallel":{
                    type=Parallel;var d=(IParallelMateFeatureData)assembly.CreateMateData(type);
                    d.EntitiesToMate=pair;d.MateAlignment=align;return d;}
                case "gear":{
                    type=Gear;var d=(IGearMateFeatureData)assembly.CreateMateData(type);
                    d.EntitiesToMate=pair;d.GearRatioNumerator=Math.Abs(c.Parameter);d.GearRatioDenominator=1;
                    d.Reverse=g.UnreversedSign!=Math.Sign(c.Parameter);return d;}
                case "rack_pinion":{
                    type=Rack;var d=(IRackPinionMateFeatureData)assembly.CreateMateData(type);
                    d.EntitiesToMate[0]=g.PartEntity;d.EntitiesToMate[1]=g.ParentEntity;
                    d.DiameterType=1; // swRackTravelPerRevolution
                    d.DiameterVal=Math.Abs(c.Parameter)*0.001;
                    d.Reverse=g.UnreversedSign!=Math.Sign(c.Parameter);return d;}
                case "limit_angle":{
                    type=Angle;var d=(IAngleMateFeatureData)assembly.CreateMateData(type);
                    double initial=g.Initial.Value,unit=Math.PI/180;
                    d.EntitiesToMate=pair;d.IsAdvancedMate=true;d.MateAlignment=align;d.FlipDimension=g.FlipDimension;
                    d.Angle=initial*unit;d.MaximumAngle=(initial+c.Upper)*unit;d.MinimumAngle=(initial+c.Lower)*unit;
                    return d;}
                case "limit_distance":{
                    type=Distance;var d=(IDistanceMateFeatureData)assembly.CreateMateData(type);
                    double initial=g.Initial.Value;
                    d.EntitiesToMate=pair;d.IsAdvancedMate=true;d.MateAlignment=align;d.FlipDimension=g.FlipDimension;
                    d.Distance=initial*0.001;
                    d.MaximumDistance=(initial+c.Upper)*0.001;d.MinimumDistance=(initial+c.Lower)*0.001;return d;}
                default:throw new NotSupportedException(c.Kind);
            }
        }
        static void Valid(IFeature feature){
            bool warning;
            Need(feature!=null && !feature.IsSuppressed() && feature.GetErrorCode2(out warning)==0 && !warning,
                "failed, suppressed or warning mate feature");
        }
        void Verify(IFeature feature,MateCall c,MateGeometry g,int type){
            Valid(feature);
            var mate=(IMate2)feature.GetSpecificFeature2();
            Need(mate!=null && mate.Type==type && mate.GetMateEntityCount()==2,"unexpected mate type or count");
            object a=((IMateEntity2)mate.MateEntity(0)).ReferenceComponent;
            object b=((IMateEntity2)mate.MateEntity(1)).ReferenceComponent;
            Need((ReferenceEquals(a,parts[c.Parent]) && ReferenceEquals(b,parts[c.Part])) ||
                 (ReferenceEquals(b,parts[c.Parent]) && ReferenceEquals(a,parts[c.Part])),"wrong mate owners");
            if(type==Concentric)
                Need(!((IConcentricMateFeatureData)feature.GetDefinition()).LockRotation,"locked rotation");
            if(type==Gear){
                var d=(IGearMateFeatureData)feature.GetDefinition();
                Need(Near(d.GearRatioNumerator/d.GearRatioDenominator/Math.Abs(c.Parameter),1) &&
                    d.Reverse==(g.UnreversedSign!=Math.Sign(c.Parameter)),"gear ratio/sign mismatch");
            }
            if(type==Rack){
                var d=(IRackPinionMateFeatureData)feature.GetDefinition();
                Need(d.DiameterType==1 && Near(d.DiameterVal*1000/Math.Abs(c.Parameter),1) &&
                    d.Reverse==(g.UnreversedSign!=Math.Sign(c.Parameter)),"rack pitch/sign mismatch");
            }
            if(type==Angle){
                var d=(IAngleMateFeatureData)feature.GetDefinition();
                Need(d.IsAdvancedMate && Near(d.MinimumAngle,(g.Initial.Value+c.Lower)*Math.PI/180) &&
                    Near(d.MaximumAngle,(g.Initial.Value+c.Upper)*Math.PI/180),"angle range mismatch");
            }
            if(type==Distance){
                var d=(IDistanceMateFeatureData)feature.GetDefinition();
                Need(d.IsAdvancedMate && Near(d.MinimumDistance,(g.Initial.Value+c.Lower)*0.001) &&
                    Near(d.MaximumDistance,(g.Initial.Value+c.Upper)*0.001),"distance range mismatch");
            }
        }
        void Rebuild(){
            Guard();Need(doc.ForceRebuild3(false) && ((IModelDocExtension)doc.Extension).NeedsRebuild2==0,
                "mate rebuild failed");
            CheckPoses();
        }
        string Run(Func<string,IComponent2> resolve){
            BindComponents(resolve);
            var operations=plan.Calls.Where(c=>c.Parent!=null).ToArray();
            foreach(var c in operations)Bind(c); // Validate geometry and unsupported cases before mutation.
            CheckPoses();
            foreach(var c in plan.Calls.Where(c=>c.Parent==null))Fix(c);
            Rebuild();
            foreach(var c in operations){
                Guard();doc.ClearSelection2(true);
                var g=Bind(c);
                int type;var def=Definition(c,g,out type);
                Guard();
                var feature=assembly.CreateMate(def) as IFeature;
                Need(feature!=null,"CreateMate failed: "+c.Kind+" "+c.Part);
                features.Add(feature);Rebuild();Verify(feature,c,g,type);
            }
            Guard();doc.ClearSelection2(true);Rebuild();
            foreach(var f in features)Valid(f);
            foreach(var part in parts){
                Need(part.Value.IsFixed()==(part.Key==plan.Base),"unexpected fixed/float state");
                if(part.Key!=plan.Base)
                    Need(part.Value.GetConstrainedStatus()==(grounded.Contains(part.Key)?3:2),
                        "motion unexpectedly locked or constraint failure: "+part.Key);
            }
            Guard();
            return Canonical.Json(new{schema=1,tool="sw.motion-mates",status="UNVERIFIED",
                plan_sha256=plan.Digest,design_dof=1,created_mates=features.Count,
                motion_verified=false,engineering_release=false});
        }
        public static string Apply(IModelDoc2 fresh,string json,string approvedPlanSha256,
            Action assertExclusiveNewAssembly,Func<string,IComponent2> resolveComponent,
            Func<MateCall,MateGeometry> bindReviewedEntities){
            Plan p=Plan.Read(json);
            Need(approvedPlanSha256==p.Digest,"plan not approved");
            Need(fresh!=null && assertExclusiveNewAssembly!=null && resolveComponent!=null &&
                bindReviewedEntities!=null && System.Environment.Is64BitProcess &&
                Thread.CurrentThread.GetApartmentState()==ApartmentState.STA,"dedicated x64 STA host required");
            return new MotionMates(p,fresh,assertExclusiveNewAssembly,bindReviewedEntities).Run(resolveComponent);
        }
    }
}
