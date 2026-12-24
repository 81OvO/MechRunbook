using System;
using System.Threading;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        const int Coincident=0,Concentric=1,Gear=10,Lock=16,LeadScrew=17;
        static IEnumerable<IFeature> Mates(IModelDoc2 d){
            foreach(var group in Features(d).Where(f=>f.GetTypeName2()=="MateGroup"))
                for(var f=group.GetFirstSubFeature() as IFeature;f!=null;f=f.GetNextSubFeature() as IFeature)
                    yield return f;
        }
        static double[] Pose(IComponent2 c){return (double[])((IMathTransform)c.Transform2).ArrayData;}
        IComponent2 Insert(IModelDoc2 d,string file,double x,double y,double z,bool ground){
            Active(d,true);
            var title=d.GetTitle();
            // OpenDoc6 on an already loaded component can return warning 128.
            // Accept only the exact sealed, read-only object in this assembly.
            var matches=Items((object)((IAssemblyDoc)d).GetComponents(false)).Cast<IComponent2>()
                .Where(item=>Eq(Path.GetFileName(item.GetPathName()),file)).ToArray();
            IModelDoc2 model;
            if(matches.Length==0){
                model=Open(file);
                guard();
                int e=0;
                object active=sw.ActivateDoc3(title,false,2,ref e);
                Need(e==0 && ReferenceEquals(active,d),"cannot reactivate "+title);
            }else{
                Job.Regular(At(file),false);
                model=matches[0].GetModelDoc2() as IModelDoc2;
                Need(model!=null && Owned(model) && Eq(model.GetPathName(),At(file)) &&
                     model.GetType()==Kind(file) && model.IsOpenedReadOnly() && !model.IsOpenedViewOnly() &&
                     artifacts[file]==Job.Sha(At(file)) && matches.All(item=>!item.IsSuppressed() &&
                        Eq(item.GetPathName(),At(file)) && ReferenceEquals(item.GetModelDoc2(),model)),
                     "unverified loaded component "+file);
                trace("reuse_component",new{file,sha256=artifacts[file],instances=matches.Length});
            }
            Active(d,true);
            var assembly=(IAssemblyDoc)d;
            d.ClearSelection2(true);
            trace("insert",new{file,x,y,z,ground});
            var c=(IComponent2)assembly.AddComponent5(At(file),0,"",false,"",0,0,0);
            Need(c!=null && ReferenceEquals((object)c.GetModelDoc2(),model),"insert failed");
            if(c.IsFixed()){
                Need(c.Select4(false,null,false),"cannot select component");
                assembly.UnfixComponent();
                d.ClearSelection2(true);
            }
            Need(!c.IsFixed(),"cannot float component");
            var matrix=new[]{1d,0,0,0,1,0,0,0,1,x*.001,y*.001,z*.001,1,0,0,0};
            c.Transform2=(MathTransform)((IMathUtility)sw.GetMathUtility()).CreateTransform(matrix);
            if(ground){
                Need(c.Select4(false,null,false),"cannot select ground");
                assembly.FixComponent();
                d.ClearSelection2(true);
            }
            Need(c.IsFixed()==ground && Pose(c).Zip(matrix,(a,b)=>Near(a,b,1e-8)).All(v=>v),"placement failed");
            return c;
        }
        object Face(IComponent2 c,double x,double radius,double z=0){
            var d=(IModelDoc2)c.GetModelDoc2();
            var faces=Items((object)Body(d).GetFaces()).Cast<IFace2>().Where(f=>{
                var s=(ISurface)f.GetSurface();
                if(radius>0){
                    if(!s.IsCylinder())return false;
                    var a=(double[])s.CylinderParams;
                    return Near(1000*a[0],x) && Near(a[1],0) && Near(Math.Abs(a[5]),1) && Near(1000*a[6],radius);
                }
                if(!s.IsPlane() || !Near(1000*((double[])s.PlaneParams)[5],z) ||
                    !Near(Math.Abs(((double[])f.Normal)[2]),1))return false;
                // Two coplanar raised pads. Select the one centred on this shaft.
                var box=(double[])f.GetBox();
                return Near(500*(box[0]+box[3]),x,.01);
            }).ToArray();
            trace("locate",new{instance=c.Name2,x,radius,z,count=faces.Length});
            Need(faces.Length==1,"expected a unique face");
            object entity=c.GetCorrespondingEntity(faces[0]);
            Need(entity is IFace2,"cannot map face into assembly");
            var owner=(IComponent2)((IEntity)entity).GetComponent();
            Need(owner!=null && owner.Name2==c.Name2,"wrong face occurrence");
            return entity;
        }
        void Mate(IModelDoc2 doc,string id,int type,object a,object b){
            Active(doc,true);
            trace("mate",new{id,type});
            doc.ClearSelection2(true);
            var assy=(IAssemblyDoc)doc;
            var pair=new[]{new DispatchWrapper(a),new DispatchWrapper(b)};
            object[] selected=null;
            if(type==Gear || type==LeadScrew) {
                var sel=(ISelectionMgr)doc.SelectionManager;
                var sd=sel.CreateSelectData();sd.Mark=1;
                Need(((IEntity)a).Select4(false,sd) && ((IEntity)b).Select4(true,sd) && sel.GetSelectedObjectCount2(1)==2,"mechanical selection");
                selected=new object[]{sel.GetSelectedObject6(1,1),sel.GetSelectedObject6(2,1)};
            }
            object data=assy.CreateMateData(type);
            Need(data!=null,"unsupported mate "+id);
            switch(type){
                case Lock:((ILockMateFeatureData)data).EntitiesToMate=pair;break;
                case Concentric:{
                    var m=(IConcentricMateFeatureData)data;
                    m.EntitiesToMate=pair;m.MateAlignment=2;m.LockRotation=false;
                    break;}
                case Coincident:{
                    var m=(ICoincidentMateFeatureData)data;
                    m.EntitiesToMate=pair;m.MateAlignment=2;
                    break;}
                case Gear:{
                    var m=(IGearMateFeatureData)data;
                    m.EntitiesToMate=selected;m.GearRatioNumerator=.032;m.GearRatioDenominator=.064;m.Reverse=false;
                    break;}
                case LeadScrew:{
                    var m=(IScrewMateFeatureData)data;
                    m.EntitiesToMate=selected;m.RevolutionType=1;m.RevolutionVal=.001;m.Reverse=false;
                    break;}
                default:throw new NotSupportedException(id);
            }
            if(type==LeadScrew) {
                var lead=(IScrewMateFeatureData)data;
                Need(lead.RevolutionType==1 && Near(lead.RevolutionVal,.001,1e-9) && !lead.Reverse,"requested 1 mm screw lead unavailable");
                trace("before_screw",new{lead.RevolutionType,lead.RevolutionVal,lead.MateAlignment});
            } else if(type==Gear) {
                var gear=(IGearMateFeatureData)data;
                Need(Near(gear.GearRatioNumerator,.032,1e-9) && Near(gear.GearRatioDenominator,.064,1e-9) && !gear.Reverse,"requested gear ratio unavailable");
                trace("before_gear",new{gear.GearRatioNumerator,gear.GearRatioDenominator});
            }
            var f=assy.CreateMate(data) as IFeature;
            Need(f!=null,"cannot create "+id);
            doc.ClearSelection2(true);Need(doc.EditRebuild3(),"mate rebuild failed");f.Name="MR_"+id;doc.ClearSelection2(true);
            Healthy(f);
        }
        static IComponent2 Find(IModelDoc2 d,string file){
            return Items((object)((IAssemblyDoc)d).GetComponents(false)).Cast<IComponent2>()
                .Single(c=>Eq(Path.GetFileName(c.GetPathName()),file));
        }
        void MakeAssembly(string file){
            var d=Create(2);
            if(file==Frame){
                var pad=Insert(d,Carrier,0,0,0,true);
                var rail=Insert(d,Rail,0,-36,-6,false);
                Mate(d,"Foot",Lock,pad,rail);
            } else if(file==Drive){
                Insert(d,Frame,0,0,0,true);
                var input=Insert(d,Input,-24,0,12,false);
                var output=Insert(d,Output,24,0,12,false);
                var plate=Find(d,Carrier);
                Mate(d,"AxisA",Concentric,Face(plate,-24,5),Face(input,0,5));
                Mate(d,"SeatA",Coincident,Face(plate,-24,0,12),Face(input,0,0,0));
                Mate(d,"AxisB",Concentric,Face(plate,24,5),Face(output,0,5));
                Mate(d,"SeatB",Coincident,Face(plate,24,0,12),Face(output,0,0,0));
                Mate(d,"Ratio",Gear,Face(input,0,16),Face(output,0,32));
            } else {
                var pad=Insert(d,Carrier,0,0,0,true);
                var input=Insert(d,Input,-24,0,16,false);
                Mate(d,"Lead",LeadScrew,Face(pad,-24,5),Face(input,0,5));
            }
            Rebuild(d);ReadAssembly(d,file,"built");
            Save(d,file);Seal(file);
            d=Open(file);
            var before=ReadAssembly(d,file,"reopened");
            Results.Add(file,before);
            if(file!=Frame){
                MotionTest(d,file);
                Results.Add(file+"_after_drag",ReadAssembly(d,file,"after_drag"));
            }
            CloseOwned();VerifyBytes();
        }
        object ReadAssembly(IModelDoc2 d,string file,string phase){
            Active(d);
            var a=(IAssemblyDoc)d;
            var components=Items((object)a.GetComponents(false)).Cast<IComponent2>().ToArray();
            string[] expected=file==Frame?new[]{Carrier,Rail}:file==Drive?new[]{Frame,Carrier,Rail,Input,Output}:new[]{Carrier,Input};
            Need(!a.HasUnloadedComponents() && a.GetLightWeightComponentCount()==0 &&
                a.GetComponentCount(true)==(file==Drive?3:2) && components.Length==expected.Length,"assembly inventory error");
            var tree=expected.Select(name=>{
                var c=Find(d,name);
                var parent=(IComponent2)c.GetParent();
                var row=new{instance=c.Name2,parent=parent==null?null:parent.Name2,file=c.GetPathName(),fixed_to_parent=c.IsFixed(),
                    suppression=c.GetSuppression2(),pose=Pose(c),config=c.ReferencedConfiguration};
                trace("instance",row);
                bool child=file==Drive && (name==Carrier || name==Rail);
                Need(!c.IsSuppressed() && !c.IsVirtual && !c.IsHidden(false) && (row.suppression==2 || row.suppression==3) &&
                    Eq(row.file,At(name)) && Eq(((IModelDoc2)c.GetModelDoc2()).GetPathName(),At(name)) &&
                    (child?parent!=null && Eq(parent.GetPathName(),At(Frame)):parent==null),"bad occurrence "+name);
                Need(row.fixed_to_parent==(name==Frame || name==Carrier || (name==Rail && child)),"unexpected ground state");
                Need(row.pose.Length>=13 && row.pose.All(Job.Finite) && Near(row.pose[12],1),"bad transform");
                if(name==Carrier || name==Frame || name==Rail){
                    var expectedPose=new[]{1d,0,0,0,1,0,0,0,1,0,name==Rail?-.036:0,name==Rail?-.006:0,1};
                    Need(expectedPose.Zip(row.pose,(x,y)=>Near(x,y,1e-7)).All(ok=>ok),"stationary support drift");
                }
                return row;
            }).ToArray();
            var types=file==Frame?new[]{Lock}:file==Drive?new[]{Coincident,Coincident,Concentric,Concentric,Gear}:new[]{LeadScrew};
            var mates=Mates(d).Select(f=>{
                Healthy(f);
                var m=(IMate2)f.GetSpecificFeature2();
                Need(m!=null && m.GetMateEntityCount()==2,"invalid mate "+f.Name);
                var refs=Enumerable.Range(0,2).Select(i=>((IComponent2)((IMateEntity2)m.MateEntity(i)).ReferenceComponent).Name2).ToArray();
                var row=new{name=f.Name,type=m.Type,refs};
                trace("read_mate",row);
                Need(refs[0]!=refs[1] && refs.All(r=>tree.Any(c=>c.instance==r)),"mate occurrence mismatch");
                if(phase=="after_drag" && m.Type==Gear){
                    var def=(IGearMateFeatureData)f.GetDefinition();
                    trace("gear",new{def.GearRatioNumerator,def.GearRatioDenominator,def.Reverse});
                    // Some releases expose the two diameters in reciprocal order.
                    // The signed measured ratio is always checked independently.
                    double num=def.GearRatioNumerator,den=def.GearRatioDenominator;
                    Need(!def.Reverse && Near(Math.Min(num,den),.032,1e-8) &&
                        Near(Math.Max(num,den),.064,1e-8),"unexpected gear diameters or reversal");
                    Results.Add("gear_definition",new{num,den,def.Reverse});
                }
                if(phase=="after_drag" && m.Type==LeadScrew){
                    var def=(IScrewMateFeatureData)f.GetDefinition();
                    trace("screw",new{def.RevolutionType,def.RevolutionVal,def.Reverse});
                    Need(!def.Reverse && def.RevolutionType==1 && Near(def.RevolutionVal,.001,1e-9),"wrong screw pitch");
                    Results.Add("screw_definition",new{def.RevolutionType,def.RevolutionVal,def.Reverse});
                }
                return row;
            }).ToArray();
            Need(mates.Select(m=>m.type).OrderBy(t=>t).SequenceEqual(types),"mate inventory mismatch");
            trace("assembly",new{file,phase,tree,mates});
            return new{file,phase,tree,mates};
        }
        static double Angle(double[] pose){return Math.Atan2(pose[1],pose[0])*180/Math.PI;}
        [DllImport("user32.dll",EntryPoint="PostMessageW")] static extern bool PostMessage(IntPtr hwnd,uint msg,IntPtr wp,IntPtr lp);
        [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd,out int pid);
        [DllImport("user32.dll")] static extern bool GetClientRect(IntPtr hwnd,[Out] int[] rect);
        [DllImport("user32.dll")] static extern bool IsChild(IntPtr parent,IntPtr child);
        void MotionTest(IModelDoc2 doc,string file){
            Active(doc);
            Need(Eq(doc.GetPathName(),At(file)) && doc.IsOpenedReadOnly(),"private read-only assembly required");
            int pid=sw.GetProcessID(),owner;
            var frame=new IntPtr(((IFrame)sw.Frame()).GetHWndx64());
            var v=(IModelView)doc.ActiveView;
            // Only the child viewport of our private frame receives messages.
            // Never use global mouse input or the foreground window.
            int previousState=sw.FrameState,width=sw.FrameWidth,height=sw.FrameHeight,oldView=v.FrameState;
            try{
                sw.FrameState=0;sw.FrameWidth=1540;sw.FrameHeight=1030;v.FrameState=1;
                Thread.Sleep(1000);Active(doc);
                v=(IModelView)doc.ActiveView;
                var hwnd=new IntPtr(v.GetViewHWndx64());
                int[] rect=new int[4];
                uint tid=GetWindowThreadProcessId(hwnd,out owner);
                int ownFrame;
                uint frameThread=GetWindowThreadProcessId(frame,out ownFrame);
                bool child=IsChild(frame,hwnd),sized=GetClientRect(hwnd,rect);
                trace("view_window",new{frame=frame.ToInt64(),hwnd=hwnd.ToInt64(),tid,owner,pid,child,sized,rect,frameThread,ownFrame});
                Need(tid!=0 && owner==pid && ownFrame==pid && child && tid==frameThread && sized &&
                    rect[2]>=320 && rect[3]>=240 && rect[2]<32768 && rect[3]<32768,"wrong view or size");
                var mu=(IMathUtility)sw.GetMathUtility();
                v.Orientation3=(MathTransform)mu.CreateTransform(new double[]{1,0,0,0,1,0,0,0,1,0,0,0,1,0,0,0});
                doc.ViewZoomtofit2();doc.GraphicsRedraw2();Thread.Sleep(450);
                double cx=-24,cy=0,radius=11;
                Action<double> zoom=sc=>{
                    v.Scale2=sc;
                    v.Translation3=(MathVector)mu.CreateVector(new[]{-cx*.001*sc,-cy*.001*sc,0.0});
                    doc.GraphicsRedraw2();Thread.Sleep(350);
                };
                zoom(v.Scale2);
                Func<double,double,double[]> pixel=(x,y)=>{
                    var p=(IMathPoint)mu.CreatePoint(new[]{x*.001,y*.001,0.0});
                    return (double[])((IMathPoint)p.MultiplyTransform(v.Transform)).ArrayData;
                };
                var c=pixel(cx,cy);
                double ppm=(pixel(cx+10,cy)[0]-c[0])*.1*(rect[2]*.5/c[0]);
                Need(ppm>0 && Job.Finite(ppm),"invalid view zoom");
                double target=Math.Min(rect[2],rect[3])*.32/radius;
                zoom(v.Scale2*target/ppm);c=pixel(cx,cy);
                double scale=rect[2]*.5/c[0];
                var xAxis=pixel(cx+10,cy);var yAxis=pixel(cx,cy+10);
                double px=(xAxis[0]-c[0])*scale*.1;
                trace("viewport",new{file,pid,tid,rect,c,scale,px,xAxis,yAxis});
                Need(px>0 && yAxis[1]<c[1] && Math.Abs(c[1]*scale-rect[3]*.5)<5,"invalid view map");
                Func<double,int[]> project=a=>{
                    double radians=a*Math.PI/180;
                    var p=pixel(cx+radius*Math.Cos(radians),cy+radius*Math.Sin(radians));
                    int x=(int)Math.Round(p[0]*scale),y=(int)Math.Round(p[1]*scale);
                    Need(x>=3&&x<rect[2]-3&&y>=3&&y<rect[3]-3,"outside owned viewport");
                    return new[]{x,y};
                };
                Action<uint,int[],bool> send=(msg,xy,down)=>{
                    int id;
                    var bounds=new int[4];
                    Need(GetWindowThreadProcessId(hwnd,out id)==tid && id==pid && IsChild(frame,hwnd) && tid==frameThread &&
                        GetClientRect(hwnd,bounds) && rect.SequenceEqual(bounds) &&
                        PostMessage(hwnd,msg,new IntPtr(down?1:0),new IntPtr((xy[1]<<16)|(xy[0]&65535))),"lost owned viewport");
                };
                var driver=Find(doc,Input);
                var follower=file==Drive?Find(doc,Output):null;
                var initial=Pose(driver);
                var output=follower==null?null:Pose(follower);
                var samples=new List<object>();
                double previous=0,advance=0,lastTheta=0;
                int segment=0;
                Need(driver.Name2!=null && !driver.IsFixed() && (follower==null || !follower.IsFixed()) &&
                    Near(initial[11],file==Drive?.012:.016,1e-7),"unexpected starting pose");
                Action<string> measure=step=>{
                    var p=Pose(driver);
                    var q=follower==null?null:Pose(follower);
                    double theta=Angle(p)-Angle(initial),response=file==Drive?Angle(q)-Angle(output):(p[11]-initial[11])*1000;
                    double signedError=response-(file==Drive?-.5*theta:theta/360);
                    var row=new{file,segment,step,theta,response,signedError,input_pose=p,output_pose=q};
                    trace("viewport_sample",row);samples.Add(row);
                    Need(p.All(Job.Finite) && Near(p[9],-.024,1e-7) && Near(p[10],0,1e-7) && Near(p[8],1,1e-7) &&
                        Near(p[12],1,1e-7) && Math.Abs(signedError)<(file==Drive?.01:.0001),"signed motion or input axis mismatch");
                    if(file==Drive)Need(q.All(Job.Finite) && Near(p[11],.012,1e-7) && Near(q[9],.024,1e-7) &&
                        Near(q[10],0,1e-7) && Near(q[11],.012,1e-7) && Near(q[8],1,1e-7) && Near(q[12],1,1e-7),
                        "output axis or seat drift");
                    if(step.StartsWith("held_",StringComparison.Ordinal))
                        Need((theta-previous)*(segment==1?1:-1)>.2,"stationary or reversed input");
                    if(step=="rebuilt")Need(Near(theta,previous,.01),"release pose lost on rebuild");
                    previous=lastTheta=theta;
                };
                measure("initial");
                foreach(double delta in new[]{30.0,-30}){
                    ++segment;
                    double start=90+Angle(Pose(driver));
                    var xy=project(start);
                    doc.SetPickMode();doc.ClearSelection2(true);Thread.Sleep(200);Active(doc);
                    send(512,xy,false);Thread.Sleep(160);send(513,xy,true);Thread.Sleep(140);send(514,xy,false);Thread.Sleep(280);
                    var sel=(ISelectionMgr)doc.SelectionManager;
                    var picked=sel.GetSelectedObjectCount2(-1)==1?sel.GetSelectedObjectsComponent4(1,-1) as IComponent2:null;
                    bool ok=picked!=null && picked.GetID()==driver.GetID() && picked.Name2==driver.Name2 && Eq(picked.GetPathName(),At(Input));
                    trace("hit",new{file,xy,ok,input=driver.Name2,name=picked==null?null:picked.Name2});
                    doc.ClearSelection2(true);Thread.Sleep(260);
                    Need(ok,"wrong or absent viewport hit");
                    Active(doc);send(512,xy,false);Thread.Sleep(160);send(513,xy,true);
                    try{
                        Thread.Sleep(200);
                        for(int k=1;k<=20;k++){
                            xy=project(start+k*delta/20);
                            send(512,xy,true);Thread.Sleep(45);
                            if(k%5==0){Thread.Sleep(45);guard();measure("held_"+k);}
                        }
                        Thread.Sleep(220);
                    }finally{send(514,xy,false);}
                    Thread.Sleep(480);Active(doc);doc.ClearSelection2(true);
                    measure("released");Rebuild(doc);measure("rebuilt");
                    if(segment==1)advance=lastTheta;
                    else Need(advance>20 && advance-lastTheta>20 && Math.Abs(lastTheta)<5,"insufficient bidirectional travel");
                }
                Need(samples.Count==13,"missing samples");
                Results.Add(file+"_motion",samples);
            } finally {
                cleanup();v.FrameState=oldView;sw.FrameState=0;sw.FrameWidth=width;sw.FrameHeight=height;sw.FrameState=previousState;
            }
        }
    }
}
