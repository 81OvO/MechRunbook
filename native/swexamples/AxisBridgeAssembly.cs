using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        // Distinguish the two coplanar soles and the cap wall geometrically.
        object BridgeGuideFace(IComponent2 c,bool sole){
            var body=Body((IModelDoc2)c.GetModelDoc2());
            int axis=sole?2:0;
            double location=sole?-bridge.Rise:-bridge.L/2;
            var faces=Items((object)body.GetFaces()).Cast<IFace2>().Where(f=>{
                var s=(ISurface)f.GetSurface();
                if(!s.IsPlane() || !Near(Math.Abs(((double[])f.Normal)[axis]),1) ||
                    !Near(((double[])s.PlaneParams)[axis+3]*1000,location))return false;
                var box=(double[])f.GetBox();
                return sole?box[3]<0:box[5]>.0005*bridge.Cap;
            }).ToArray();
            trace("bridge_guide_face",new{sole,count=faces.Length});
            Need(faces.Length==1,"ambiguous guide post or side face");
            var face=c.GetCorrespondingEntity(faces[0]);
            var owner=face is IFace2?((IEntity)face).GetComponent() as IComponent2:null;
            Need(owner!=null && owner.Name2==c.Name2 && Eq(owner.GetPathName(),At(BridgeGuide)),
                "wrong guide face owner");
            return face;
        }
        void BridgeSeat(IModelDoc2 d,IComponent2 plate,IComponent2 foot,int sign){
            var b=bridge;
            string id=sign<0?"Left":"Right";
            Mate(d,id+"Seat",Coincident,AxisFace(foot,2,b.H),AxisFace(plate,2,0));
            Mate(d,id+"End",Coincident,AxisFace(foot,0,sign*b.F/2),AxisFace(plate,0,sign*b.L/2));
            Mate(d,id+"Edge",Coincident,AxisFace(foot,1,-b.W/2),AxisFace(plate,1,-b.W/2));
        }
        void BridgeAssembly(){
            var b=bridge;
            var d=Create(2);
            var left=Insert(d,BridgeFoot,-b.X,0,0,true);
            var plate=Insert(d,BridgePlate,0,0,b.H,false);
            BridgeSeat(d,plate,left,-1);
            BridgeSeat(d,plate,Insert(d,BridgeFoot,b.X,0,0,false),1);
            var guide=Insert(d,BridgeGuide,0,0,b.Home+b.Ram,false);
            Mate(d,"GuideSeat",Coincident,AxisFace(plate,2,b.T),BridgeGuideFace(guide,true));
            Mate(d,"GuideEnd",Coincident,AxisFace(plate,0,-b.L/2),BridgeGuideFace(guide,false));
            Mate(d,"GuideEdge",Coincident,AxisFace(plate,1,-b.W/2),AxisFace(guide,1,-b.W/2));
            AxisProperty(d,"MR_Issue",b.Revision);
            BridgeSaveAssembly(d,BridgeBed);

            d=Create(2);
            Insert(d,BridgeBed,0,0,0,true);
            plate=Find(d,BridgePlate);guide=Find(d,BridgeGuide);
            var ring=Insert(d,BridgeRing,0,0,b.H+b.T,false);
            BridgeCenter(d,"RingAxis",AxisFace(plate,2,b.T/2,b.Hole/2),AxisFace(ring,2,b.Ring/2,b.Inner/2));
            Mate(d,"RingSeat",Coincident,AxisFace(plate,2,b.T),AxisFace(ring,2,0));
            var ram=Insert(d,BridgeRam,0,0,b.Home,false);
            BridgeCenter(d,"Slide",AxisFace(guide,2,-b.Length/2,b.Core/2),AxisFace(ram,2,b.Ram/2,b.Diameter/2));
            // Positive limits measured from the plate, never a fixed axial mate.
            // At the two limits the ram touches the ring or the cap, respectively.
            var stop=(IDistanceMateFeatureData)((IAssemblyDoc)d).CreateMateData(5);
            stop.EntitiesToMate=new[]{new DispatchWrapper(AxisFace(plate,2,b.T)),
                new DispatchWrapper(AxisFace(ram,2,0))};
            stop.MateAlignment=1;stop.IsAdvancedMate=true;
            stop.Distance=(b.Ring+b.Stroke)*.001;
            stop.MaximumDistance=(b.Ring+b.Stroke)*.001;stop.MinimumDistance=b.Ring*.001;
            AxisNewMate(d,stop,"Travel");
            AxisProperty(d,"MR_Issue",b.Revision);
            AxisProperty(d,"MR_Travel_mm",b.Stroke.ToString("G",System.Globalization.CultureInfo.InvariantCulture));
            Rebuild(d);
            trace("bridge_home",new{ram=Pose(ram),ring=Pose(ring),guide=Pose(guide)});
            Need(BridgePose(Pose(ram),0,b.Home) && BridgePose(Pose(ring),0,b.H+b.T) &&
                BridgePose(Pose(guide),0,b.Home+b.Ram),"initial assembly not at home");
            BridgeSaveAssembly(d,BridgeTop);
        }
        void BridgeSaveAssembly(IModelDoc2 d,string file){
            // Keep Z upright on opening the assembly. This changes the saved
            // camera of the new document, never an occurrence transform.
            var view=(IModelView)d.ActiveView;
            double a=Math.PI/7,s=Math.Sin(a),c=Math.Cos(a),h=Math.Sqrt(.5);
            view.Orientation3=(MathTransform)((IMathUtility)sw.GetMathUtility()).CreateTransform(
                new[]{h,-h*s,h*c,h,h*s,-h*c,0,c,s,0,0,0,1,0,0,0});
            Rebuild(d);Save(d,file);Seal(file);
        }
        void BridgeCenter(IModelDoc2 d,string name,object origin,object follower){
            Active(d,true);d.ClearSelection2(true);
            var mate=(IConcentricMateFeatureData)((IAssemblyDoc)d).CreateMateData(Concentric);
            mate.EntitiesToMate=new[]{new DispatchWrapper(origin),new DispatchWrapper(follower)};
            // The ring is keyed to the fixture. The slider has a modelled
            // cylindrical guide plus ideal anti-rotation, no axial fastening.
            mate.MateAlignment=2;mate.LockRotation=true;
            AxisNewMate(d,mate,name);
        }
        static bool BridgePose(double[] pose,double x,double z){
            var target=new[]{1d,0,0,0,1,0,0,0,1,x*.001,0,z*.001,1,0,0,0};
            return pose.Length==16 && pose.All(Job.Finite) && pose.Zip(target,(a,b)=>Near(a,b,1e-6)).All(ok=>ok);
        }
        sealed class BridgeMember {
            public string id,file,path,model,parent,config,revision;
            public int occurrence,status,suppression;
            public bool grounded,suppressed,hidden,virtual_part;
            public double[] pose;
        }
        BridgeMember BridgeReadMember(IComponent2 c,string phase,bool local){
            var model=(IModelDoc2)c.GetModelDoc2();
            var owner=c.GetParent() as IComponent2;
            var file=Path.GetFileName(c.GetPathName());
            var row=new BridgeMember{id=c.Name2,file=file,path=c.GetPathName(),model=model.GetPathName(),
                occurrence=c.GetID(),parent=owner==null?null:owner.Name2,grounded=c.IsFixed(),
                status=c.GetConstrainedStatus(),pose=Pose(c),suppressed=c.IsSuppressed(),hidden=c.IsHidden(false),
                virtual_part=c.IsVirtual,suppression=c.GetSuppression2(),config=c.ReferencedConfiguration,
                revision=AxisText(model,"MR_Issue")};
            trace(local?"bridge_local_member":"bridge_member",new{phase,component=row});
            Need(Eq(row.path,At(file)) && Eq(row.model,At(file)) && Owned(model) && !row.suppressed &&
                !row.hidden && !row.virtual_part && (row.suppression==2 || row.suppression==3) &&
                !String.IsNullOrEmpty(row.config) && row.revision==bridge.Revision && row.pose.Length==16,
                "assembly member or path mismatch "+file);
            return row;
        }
        BridgeMember[] BridgeLocalSnapshot(string phase){
            // Read the bed as the active root document in an empty session.
            // IsFixed on a descendant of a fixed rigid subassembly in Press
            // reports the constraint in Press, not the fastener state in Bed.
            Need(sw.GetDocumentCount()==0,"empty scope required for local supports");
            var d=Open(BridgeBed);
            var a=(IAssemblyDoc)d;
            var raw=Items((object)a.GetComponents(true)).Cast<IComponent2>().ToArray();
            var scope=new{phase,path=d.GetPathName(),read_only=d.IsOpenedReadOnly(),count=raw.Length,
                pending=((IModelDocExtension)d.Extension).NeedsRebuild2};
            trace("bridge_local_scope",scope);
            Need(Eq(scope.path,At(BridgeBed)) && scope.read_only && scope.pending==0 && scope.count==4 &&
                !a.HasUnloadedComponents() && a.GetLightWeightComponentCount()==0 &&
                Items((object)sw.GetDocuments()).Cast<IModelDoc2>().All(Owned),"unresolved local bed");
            var rows=raw.Select(c=>BridgeReadMember(c,phase,true)).ToArray();
            Need(rows.All(r=>r.parent==null) && rows.Select(r=>r.id).Distinct().Count()==4 &&
                rows.Select(r=>r.occurrence).Distinct().Count()==4 && rows.Count(r=>r.file==BridgePlate)==1 &&
                rows.Count(r=>r.file==BridgeGuide)==1 && rows.Count(r=>r.file==BridgeFoot && r.pose[9]<0)==1 &&
                rows.Count(r=>r.file==BridgeFoot && r.pose[9]>0)==1,"local support member inventory");
            foreach(var r in rows){
                bool left=r.file==BridgeFoot && r.pose[9]<0;
                double x=r.file==BridgeFoot?(left?-bridge.X:bridge.X):0;
                double z=r.file==BridgePlate?bridge.H:r.file==BridgeGuide?bridge.Home+bridge.Ram:0;
                BridgeCheck(r.grounded==left,"local fixed flag "+r.id+" "+phase);
                BridgeCheck(r.status==3 && BridgePose(r.pose,x,z),"local support pose or constraint "+r.id+" "+phase);
            }
            BridgeCheck(rows.Count(r=>r.grounded)==1,"local bed requires exactly one fixed support "+phase);
            CloseOwned();VerifyBytes();
            return rows;
        }
        void BridgeSnapshot(IModelDoc2 d,string phase,BridgeMember[] local){
            Active(d);
            Need(Eq(d.GetPathName(),At(BridgeTop)) && d.IsOpenedReadOnly() &&
                Items((object)sw.GetDocuments()).Cast<IModelDoc2>().All(Owned),"wrong assembly or foreign reference");
            var b=bridge;
            var asm=(IAssemblyDoc)d;
            var root=Find(d,BridgeBed);
            var sub=(IModelDoc2)root.GetModelDoc2();
            var members=Items((object)asm.GetComponents(false)).Cast<IComponent2>().ToArray();
            Need(!asm.HasUnloadedComponents() && asm.GetLightWeightComponentCount()==0 &&
                members.Length==7 && asm.GetComponentCount(true)==3 && root.Solving==0 &&
                members.Count(c=>Eq(c.GetPathName(),At(BridgeFoot)))==2,"unresolved or incomplete fixture");
            var components=members.Select(c=>{
                var row=BridgeReadMember(c,phase,false);
                string file=row.file;
                var pose=row.pose;
                bool nested=file==BridgePlate || file==BridgeFoot || file==BridgeGuide;
                Need(nested?row.parent==root.Name2:row.parent==null,"wrong assembly parent "+row.id);
                if(nested)BridgeCheck(local.Count(r=>row.id==root.Name2+"/"+r.id && r.file==file &&
                    r.occurrence==row.occurrence && r.config==row.config && Eq(r.path,row.path) &&
                    r.pose.Zip(pose,(u,v)=>Near(u,v,1e-7)).All(ok=>ok))==1,
                    "local to top support mapping "+row.id+" "+phase);
                double x=file==BridgeFoot?(pose[9]<0?-b.X:b.X):0;
                double z=file==BridgePlate?b.H:file==BridgeGuide?b.Home+b.Ram:
                    file==BridgeRing?b.H+b.T:file==BridgeRam?b.Home:0;
                BridgeCheck(row.grounded==(file==BridgeBed || nested),"top fixed flag "+row.id+" "+phase);
                BridgeCheck(BridgePose(pose,x,z) && (row.status==3 || (file==BridgeRam && row.status==2)),
                    "assembly pose or constraint "+row.id+" "+phase);
                return row;
            }).ToArray();
            Need(components.Count(c=>c.file==BridgeFoot && c.pose[9]<0)==1 &&
                components.Select(c=>c.id).Distinct().Count()==7,"foot side or instance identity changed");
            var top=ReadLinks(d);
            var bed=ReadLinks(sub);
            var links=top.Concat(bed).ToArray();
            var stop=(IDistanceMateFeatureData)Mates(d).Single(f=>f.Name=="MR_Travel").GetDefinition();
            var bound=new{advanced=stop.IsAdvancedMate,min_mm=stop.MinimumDistance*1000,
                max_mm=stop.MaximumDistance*1000,distance_mm=stop.Distance*1000};
            BridgeRecord("assembly",new{phase,path=d.GetPathName(),read_only=d.IsOpenedReadOnly(),components,
                local_components=local,local_path=sub.GetPathName(),links,bound,
                pending=((IModelDocExtension)d.Extension).NeedsRebuild2});
            BridgeCheck(top.Length==4 && bed.Length==9 && bed.All(c=>c.type==Coincident) &&
                top.Count(c=>c.name=="MR_Slide" && c.type==Concentric && c.locked && c.Connects(BridgeGuide,BridgeRam))==1 &&
                top.Count(c=>c.name=="MR_RingAxis" && c.type==Concentric && c.locked && c.Connects(BridgePlate,BridgeRing))==1 &&
                top.Count(c=>c.name=="MR_RingSeat" && c.type==Coincident && c.Connects(BridgePlate,BridgeRing))==1 &&
                top.Count(c=>c.name=="MR_Travel" && c.type==5 && c.Connects(BridgePlate,BridgeRam))==1,
                "fixture mate inventory "+phase);
            Need(bound.advanced && Near(bound.min_mm,b.Ring,.001) && Near(bound.max_mm,b.Ring+b.Stroke,.001),
                "wrong mechanical travel bounds");
            BridgeCheck(Near(bound.distance_mm,b.Ring+b.Stroke,.001),"saved distance "+phase);
        }
        void BridgeInterference(IModelDoc2 d,string phase,string stop){
            Active(d);d.ClearSelection2(true);
            var mgr=(IInterferenceDetectionMgr)((IAssemblyDoc)d).InterferenceDetectionManager;
            try{
                mgr.TreatCoincidenceAsInterference=false;mgr.TreatSubAssembliesAsComponents=false;
                mgr.ShowIgnoredInterferences=true;mgr.MakeInterferingPartsTransparent=false;
                int returned=Items((object)mgr.GetInterferences()).Length;
                int count=mgr.GetInterferenceCount();
                var row=new{phase,stop,count,returned,coincidence=mgr.TreatCoincidenceAsInterference,
                    subassemblies=mgr.TreatSubAssembliesAsComponents};
                BridgeRecord("interference",row);
                BridgeCheck(count==0 && returned==0 && !row.coincidence && !row.subassemblies,
                    "interference "+phase+" "+stop);
            }finally{mgr.Done();}
        }
        void BridgeDrag(IModelDoc2 d,string phase,int sign){
            Active(d);
            Need(d.IsOpenedReadOnly() && Eq(d.GetPathName(),At(BridgeTop)),"drag requires a reopened assembly");
            var b=bridge;
            var ram=Find(d,BridgeRam);
            var bed=Find(d,BridgeBed);
            var ring=Find(d,BridgeRing);
            var guide=Find(d,BridgeGuide);
            string before=Job.Json(ReadLinks(d));
            double start=sign<0?b.Home:b.Bottom,end=sign<0?b.Bottom:b.Home;
            double command=start,held=start,increment=0;
            var samples=new List<object>();
            Action<string,bool?> sample=(step,reply)=>{
                guard();
                var pose=Pose(ram);
                var ground=Pose(bed);
                var seat=Pose(ring);
                var cap=Pose(guide);
                double z=1000*pose[11];
                var row=new{phase,sign,step,command_mm=command,delta_mm=step=="held"?increment:0,reply,pose,ground,seat,cap,
                    ram_id=ram.GetID(),bed_id=bed.GetID(),ram_fixed=ram.IsFixed(),bed_fixed=bed.IsFixed(),
                    gap_mm=z-seat[11]*1000-b.Ring,upper_gap_mm=cap[11]*1000-z-b.Ram};
                trace("bridge_sample",row);samples.Add(row);
                double target=Math.Max(b.Bottom,Math.Min(b.Home,command));
                BridgeCheck(!row.ram_fixed && row.bed_fixed && BridgePose(pose,0,z) && BridgePose(ground,0,0) &&
                    BridgePose(seat,0,b.H+b.T) && BridgePose(cap,0,b.Home+b.Ram) && Near(z,target,.01) &&
                    row.gap_mm>=-.01 && row.upper_gap_mm>=-.01,"slider pose or stop "+phase+" "+step);
                if(step=="held"){
                    BridgeCheck(reply==true || (command-end)*sign>=-1e-7,"interior drag refusal "+phase);
                    held=z;
                }else if(step!="initial")BridgeCheck(Near(z,held,.005),"release drift "+phase);
            };
            sample("initial",null);
            var mu=(IMathUtility)sw.GetMathUtility();
            d.ClearSelection2(true);
            var drag=(IDragOperator)((IAssemblyDoc)d).GetDragOperator();
            Need(!ram.IsFixed() && drag.AddComponent(ram,false),"unavailable slider occurrence");
            drag.CollisionDetectionEnabled=false;drag.DynamicClearanceEnabled=false;
            drag.TransformType=0;drag.DragMode=0;drag.UseAbsoluteTransform=false;
            bool begun=drag.BeginDrag(),ended=false;
            Need(begun,"slider drag did not start");
            try{
                var targets=Enumerable.Range(1,12).Select(k=>start+(end-start)*k/12)
                    .Concat(new[]{.2,1,3}.Select(x=>end+sign*x));
                foreach(double target in targets){
                    // Each overpush is a separate relative increment applied at
                    // the nominal stop. Never set or correct the observed pose.
                    increment=(target-end)*sign>1e-7?target-end:target-command;
                    var move=new[]{1d,0,0,0,1,0,0,0,1,0,0,increment*.001,1,0,0,0};
                    bool ok=drag.Drag((MathTransform)mu.CreateTransform(move));
                    command=target;sample("held",ok);
                }
            }finally{ended=drag.EndDrag();}
            Need(ended,"slider drag did not end");
            sample("released",null);Rebuild(d);sample("rebuilt",null);
            var links=ReadLinks(d);
            BridgeRecord("drag",new{phase,sign,begun,ended,source="drag_api",samples,links});
            BridgeCheck(before==Job.Json(links),"mate change during drag "+phase);
            BridgeInterference(d,phase,sign<0?"lower":"upper");
        }
    }
}
