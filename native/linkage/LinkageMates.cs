using System;
using System.Collections.Generic;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;
using SolidWorks.Interop.sldworks;
using MechRunbook.Motion;

namespace MechRunbook.Linkage {
    // The host supplies PART-local faces. Mapping them to the intended assembly
    // instance is done here, including when the same part is used more than once.
    public sealed class Faces {
        public IFace2 First,Second;
        public bool AntiAligned;
    }

    // In-process template. No installation lookup or session management.
    public sealed class LinkageMates {
        readonly Plan plan;
        readonly Action assertExclusive;
        readonly IModelDoc2 model;
        readonly IAssemblyDoc assembly;
        readonly Func<Step,Faces> bind;
        readonly Dictionary<string,IComponent2> parts=new Dictionary<string,IComponent2>();
        readonly Dictionary<string,double[]> initial=new Dictionary<string,double[]>();
        readonly List<IFeature> features=new List<IFeature>();
        const int Coincident=0, Concentric=1, Parallel=3;
        double Linear {get{return Math.Min(1e-5,plan.LengthTol);}}
        double Angular {get{return Math.Min(1e-6,plan.AngleTol*Plan.Rad);}}
        static void Check(bool ok,string why){if(!ok)throw new InvalidOperationException(why);}
        static double Sq(double x){return x*x;}
        LinkageMates(Plan p,Action guard,IModelDoc2 doc,Func<Step,Faces> geometry){
            plan=p;assertExclusive=guard;model=doc;bind=geometry;Guard();assembly=(IAssemblyDoc)doc;
        }
        void Guard(){
            assertExclusive();
            Check(model.GetType()==2 && string.IsNullOrEmpty(model.GetPathName()) && !model.IsOpenedReadOnly(),
                "expected a new, writable unsaved assembly");
        }
        double[] Pose(IComponent2 part){
            var transform=(IMathTransform)part.Transform2;
            Check(transform!=null,"missing component transform");
            var m=(double[])transform.ArrayData;
            Check(m!=null && m.Length>=13 && m.All(Canonical.Finite) && Math.Abs(m[12]-1)<=1e-9,
                "invalid instance transform");
            // SW ArrayData stores the axes of the local frame as rows.
            double theta=Math.Atan2(m[1],m[0]),x=Math.Cos(theta),y=Math.Sin(theta);
            double[] rigid={x,y,0,-y,x,0,0,0,1};
            for(int i=0;i<9;i++)Check(Math.Abs(m[i]-rigid[i])<=Angular,"expected rigid, unmirrored XY pose");
            return m;
        }
        void CheckKinematics(){
            Guard();
            var now=parts.ToDictionary(p=>p.Key,p=>Pose(p.Value));
            var crank=now["Crank"];
            double residual;
            var poses=plan.Poses(Math.Atan2(crank[1],crank[0])/Plan.Rad,out residual);
            foreach(string name in plan.Parts){
                double[] v=now[name],before=initial[name],expected=poses[name];
                double yaw=expected[2]*Plan.Rad;
                Check(Sq(1000*v[9]-expected[0])+Sq(1000*v[10]-expected[1])<=Sq(Linear) &&
                    Sq(v[0]-Math.Cos(yaw))+Sq(v[1]-Math.Sin(yaw))<=Sq(Angular),
                    "wrong linkage branch, center or angle: "+name);
                for(int i=0;i<12;i++)Check(Math.Abs(v[i]-before[i])<=(i<9?Angular:Linear/1000),
                    "phase, axial or planar drift: "+name);
            }
        }
        void Inventory(Func<string,IComponent2> resolve){
            Guard();
            var list=(object[])assembly.GetComponents(true);
            Check(list!=null && list.Length==4 && !assembly.HasUnloadedComponents() &&
                assembly.GetLightWeightComponentCount()==0,"expected four resolved top level parts");
            var names=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach(string key in plan.Parts){
                Guard();var p=resolve(key);Guard();
                Check(p!=null && list.Any(i=>ReferenceEquals(i,p)) && names.Add(p.Name2),
                    "foreign, missing or repeated component: "+key);
                int state=p.GetSuppression2();
                Check((state==2 || state==3) && !p.IsSuppressed() && !p.IsEnvelope() &&
                    ((IModelDoc2)p.GetModelDoc2()).GetType()==1,"expected a resolved leaf component");
                object[] mates=(object[])p.GetMates();
                Check(mates==null || mates.Length==0,"existing mate on "+key);
                parts.Add(key,p);initial.Add(key,Pose(p));
            }
            CheckKinematics();
        }
        void Fix(string key){
            Guard();
            var part=parts[key];bool fix=key=="Base";
            if(part.IsFixed()==fix)return;
            model.ClearSelection2(true);
            try {
                Check(part.Select4(false,null,false),"component selection failed");
                var selected=(ISelectionMgr)model.SelectionManager;
                Check(selected.GetSelectedObjectCount2(-1)==1 && ReferenceEquals(selected.GetSelectedObject6(1,-1),part),
                    "unexpected selection");
                Guard();
                if(fix)assembly.FixComponent();else assembly.UnfixComponent();
                Check(part.IsFixed()==fix,"fix/float readback failed: "+key);
            }finally{Guard();model.ClearSelection2(true);}
        }
        // Check cylinder centers and directions in the same local coordinates
        // as the plan, not the coordinates of a potentially different instance.
        object MapFace(IFace2 local,Step step,bool first){
            string id=first?step.First:step.Second;
            var component=parts[id];bool slide=step.Joint=="Guide";
            Check(local!=null && ((IEntity)local).GetComponent()==null,"part-local face required");
            var surface=(ISurface)local.GetSurface();
            Check(surface!=null,"missing face surface");
            if(step.Kind=="concentric"){
                Check(surface.IsCylinder(),"cylindrical support required");
                var v=(double[])surface.CylinderParams;
                Check(v!=null && v.Length==7 && v.All(Canonical.Finite) && v[6]>0,"bad cylinder");
                if(slide){
                    Check(Math.Abs(Math.Abs(v[3])-1)<=1e-9 && Math.Abs(v[4])<=Angular &&
                          Math.Abs(v[5])<=Angular && Math.Abs(1000*v[1])<=Linear,
                          "guide must follow the X travel line");
                }else {
                    double x=first?step.FirstXmm:step.SecondXmm;
                    Check(Math.Abs(Math.Abs(v[5])-1)<=1e-9 && Math.Abs(v[3])<=Angular &&
                          Math.Abs(v[4])<=Angular && Sq(1000*v[0]-x)+Sq(1000*v[1])<=Sq(Linear),
                          "joint axis or center mismatch: "+step.Joint);
                }
            }else{
                Check(surface.IsPlane(),"seat or anti-rotation plane required");
                var plane=(double[])surface.PlaneParams;
                Check(plane!=null && plane.Length>=6 && plane.All(Canonical.Finite),"bad plane");
                if(slide)Check(Math.Abs(plane[0])<=Angular,"guide planes must include the X direction");
                else Check(Math.Abs(plane[0])<=Angular && Math.Abs(plane[1])<=Angular &&
                    Math.Abs(Math.Abs(plane[2])-1)<=1e-9,"axial stop must be normal to Z");
            }
            object mapped=component.GetCorrespondingEntity(local);
            Check(mapped is IFace2 && ReferenceEquals(((IEntity)mapped).GetComponent(),component),
                "face did not map to the designated component");
            return mapped;
        }
        DispatchWrapper[] Resolve(Step step,out int alignment){
            Guard();Faces f=bind(step);Guard();
            Check(f!=null,"missing reviewed geometry for "+step.Joint);
            alignment=f.AntiAligned?1:0;
            return new[]{new DispatchWrapper(MapFace(f.First,step,true)),
                         new DispatchWrapper(MapFace(f.Second,step,false))};
        }
        void Rebuild(){
            Guard();Check(model.ForceRebuild3(false) && ((IModelDocExtension)model.Extension).NeedsRebuild2==0,
                "assembly rebuild failed");
            CheckKinematics();
        }
        void Verify(IFeature f,Step step){
            bool warning;
            Check(f!=null && !f.IsSuppressed() && f.GetErrorCode2(out warning)==0 && !warning,
                "mate has error or warning: "+step.Joint);
            var mate=(IMate2)f.GetSpecificFeature2();
            int type=step.Kind=="concentric"?Concentric:(step.Kind=="coincident"?Coincident:Parallel);
            Check(mate!=null && mate.Type==type && mate.GetMateEntityCount()==2,"wrong mate type or count");
            object a=((IMateEntity2)mate.MateEntity(0)).ReferenceComponent;
            object b=((IMateEntity2)mate.MateEntity(1)).ReferenceComponent;
            Check((ReferenceEquals(a,parts[step.First]) && ReferenceEquals(b,parts[step.Second])) ||
                  (ReferenceEquals(b,parts[step.First]) && ReferenceEquals(a,parts[step.Second])),
                  "mate binds unexpected components");
            if(type==Concentric)Check(!((IConcentricMateFeatureData)f.GetDefinition()).LockRotation,
                "unexpected rotational lock");
        }
        void Create(Step step){
            Guard();model.ClearSelection2(true);
            int alignment;var pair=Resolve(step,out alignment);
            object definition;
            switch(step.Kind){
                case "concentric":{
                    var d=(IConcentricMateFeatureData)assembly.CreateMateData(Concentric);
                    d.EntitiesToMate=pair;d.MateAlignment=alignment;d.LockRotation=false;
                    Check(!d.LockRotation,"concentric mate locked");definition=d;break;}
                case "coincident":{
                    var d=(ICoincidentMateFeatureData)assembly.CreateMateData(Coincident);
                    d.EntitiesToMate=pair;d.MateAlignment=alignment;definition=d;break;}
                case "parallel":{
                    var d=(IParallelMateFeatureData)assembly.CreateMateData(Parallel);
                    d.EntitiesToMate=pair;d.MateAlignment=alignment;definition=d;break;}
                default:throw new NotSupportedException(step.Kind);
            }
            Guard();var f=assembly.CreateMate(definition) as IFeature;
            Check(f!=null,"failed to create "+step.Kind+" at "+step.Joint);
            features.Add(f);Rebuild();Verify(f,step);
        }
        string Run(Func<string,IComponent2> resolve){
            Inventory(resolve);
            foreach(Step step in plan.Steps){int alignment;Resolve(step,out alignment);}
            CheckKinematics();
            foreach(string name in plan.Parts)Fix(name);
            Rebuild();
            foreach(Step step in plan.Steps)Create(step);
            Guard();model.ClearSelection2(true);Rebuild();
            for(int i=0;i<features.Count;i++)Verify(features[i],plan.Steps[i]);
            foreach(var row in parts){
                Check(row.Value.IsFixed()==(row.Key=="Base"),"unexpected fixed/float state");
                if(row.Key!="Base")Check(row.Value.GetConstrainedStatus()==2,
                    "moving part is locked or constraint status is not under-constrained: "+row.Key);
            }
            Guard();
            return Canonical.Json(new{schema=1,tool="sw.linkage-mates",status="UNVERIFIED",plan_sha256=plan.Digest,
                design_dof=1,created_mates=features.Count,motion_verified=false,client_drag_verified=false,
                engineering_release=false});
        }
        public static string Apply(IModelDoc2 fresh,string json,string approvedPlanSha256,Action assertExclusiveNewAssembly,
                Func<string,IComponent2> resolveComponent,Func<Step,Faces> bindReviewedLocalFaces){
            var p=Plan.Read(json);
            Check(p.Digest==approvedPlanSha256,"unapproved plan");
            Check(fresh!=null && assertExclusiveNewAssembly!=null && resolveComponent!=null && bindReviewedLocalFaces!=null &&
                System.Environment.Is64BitProcess && Thread.CurrentThread.GetApartmentState()==ApartmentState.STA,
                "trusted x64 STA host required");
            return new LinkageMates(p,assertExclusiveNewAssembly,fresh,bindReviewedLocalFaces).Run(resolveComponent);
        }
    }
}
