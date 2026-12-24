using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        // Test the saved assembly through its own window, without setting a
        // component transform. The motion is measured from the model, never
        // inferred from the number of pixels posted.
        static double ViewportPhase(double degrees){
            return degrees-360*Math.Round(degrees/360);
        }
        IComponent2[] ViewportTrain(IModelDoc2 d){
            Active(d);
            Need(Eq(d.GetPathName(),At(AX)) && artifacts.ContainsKey(AX),"owned axis copy required");
            var files=new[]{BS,BN,TB,SL,SL,CP,retrofit==null?MS:DriveRotor};
            var parts=Items((object)((IAssemblyDoc)d).GetComponents(true)).Cast<IComponent2>()
                .Where(c=>files.Contains(Path.GetFileName(c.GetPathName()))).ToArray();
            Need(parts.Select(c=>Path.GetFileName(c.GetPathName())).OrderBy(s=>s).SequenceEqual(files.OrderBy(s=>s)) &&
                parts.Select(c=>c.GetID()).Distinct().Count()==files.Length && parts.All(c=>
                    !c.IsFixed() && !c.IsHidden(false) && !c.IsSuppressed() &&
                    Eq(c.GetPathName(),At(Path.GetFileName(c.GetPathName()))) &&
                    Eq(((IModelDoc2)c.GetModelDoc2()).GetPathName(),c.GetPathName())),"invalid viewport train");
            return parts;
        }
        double ViewportReading(IComponent2[] parts,double lead,string stage,int direction,double command,
                               List<object> samples,out double angle){
            guard();
            var screw=parts.Single(c=>Eq(c.GetPathName(),At(BS)));
            var nut=parts.Single(c=>Eq(c.GetPathName(),At(BN)));
            var followers=parts.Where(c=>c!=screw && c!=nut).ToArray();
            var p=Pose(screw);var q=Pose(nut);
            double travel=1000*q[11]-100;
            angle=Angle(p);
            double phase=ViewportPhase(angle-360*travel/lead);
            var row=new{direction,stage,command_mm=command,travel_mm=travel,angle_deg=angle,lead_mm_rev=lead,
                phase_error_deg=phase,leak_deg=Angle(q),screw=p,nut=q,train=AxisFollowers(followers,angle,travel)};
            trace("axis_viewport_sample",row);
            if(samples!=null)samples.Add(row);
            Need(new[]{p,q}.All(v=>v.All(Job.Finite) && Near(v[8],1,1e-7) && Near(v[9],0,1e-7) &&
                Near(v[10],0,1e-7) && Near(v[12],1,1e-7)) && Near(p[11],.012,1e-7) &&
                Math.Abs(Angle(q))<.001 && Math.Abs(phase)<.01 && Math.Abs(travel)<HalfStroke,
                "viewport screw phase, axis or nut mismatch");
            return travel;
        }
        void AxisViewportCheck(IModelDoc2 d,double lead,double expectedMm,string phase){
            var parts=ViewportTrain(d);
            Need(lead>=.5 && lead<=20 && Near(AxisLead(d,phase),lead,1e-7),"reopened lead mismatch");
            double angle;
            double travel=ViewportReading(parts,lead,phase,0,expectedMm,null,out angle);
            Need(Near(travel,expectedMm,.0001),"saved viewport position lost");
        }
        double AxisViewport(IModelDoc2 d,double lead){
            Active(d,true);
            var parts=ViewportTrain(d);
            var table=parts.Single(c=>Eq(c.GetPathName(),At(TB)));
            Need(lead>=.5 && lead<=20 && Near(AxisLead(d,"viewport_start"),lead,1e-7),"unexpected viewport lead");
            var samples=new List<object>();
            double previousAngle;
            double start=ViewportReading(parts,lead,"initial",0,0,samples,out previousAngle);
            Need(Near(start,0,.0001),"start from centre before editing the copy");
            var frame=new IntPtr(((IFrame)sw.Frame()).GetHWndx64());
            int pid=sw.GetProcessID();
            var v=(IModelView)d.ActiveView;
            int state=sw.FrameState,width=sw.FrameWidth,height=sw.FrameHeight,oldView=v.FrameState;
            var oldOrientation=v.Orientation3;var oldTranslation=v.Translation3;double oldScale=v.Scale2;
            try{
                sw.FrameState=0;sw.FrameWidth=1540;sw.FrameHeight=1030;v.FrameState=1;
                Thread.Sleep(1000);Active(d,true);
                v=(IModelView)d.ActiveView;
                var hwnd=new IntPtr(v.GetViewHWndx64());
                int owner;
                uint tid=GetWindowThreadProcessId(frame,out owner);
                var rect=new int[4];
                Need(tid!=0 && owner==pid && GetWindowThreadProcessId(hwnd,out owner)==tid && owner==pid &&
                    IsChild(frame,hwnd) && GetClientRect(hwnd,rect) && rect[2]>=320 && rect[3]>=240 &&
                    rect[2]<32768 && rect[3]<32768 && !v.HasPerspective(),"invalid private viewport");
                var mu=(IMathUtility)sw.GetMathUtility();
                // Side view of the exposed 60 x 10 mm table edge.
                v.Orientation3=(MathTransform)mu.CreateTransform(new double[]{0,0,-1,0,1,0,1,0,0,0,0,0,1,0,0,0});
                d.ViewZoomtofit2();d.GraphicsRedraw2();Thread.Sleep(400);
                Action<double> zoom=sc=>{
                    Need(sc>0 && Job.Finite(sc),"invalid scale");
                    v.Scale2=sc;
                    v.Translation3=(MathVector)mu.CreateVector(new[]{-.113*sc,-.021*sc,0.0});
                    d.GraphicsRedraw2();Thread.Sleep(350);
                };
                Func<double,double[]> pixel=travel=>{
                    var pt=(IMathPoint)mu.CreatePoint(new[]{-.055,.021,.113+travel*.001});
                    return (double[])((IMathPoint)pt.MultiplyTransform(v.Transform)).ArrayData;
                };
                zoom(v.Scale2);
                var centre=pixel(0);
                double ppm=(pixel(10)[0]-centre[0])*rect[2]*.05/centre[0];
                zoom(v.Scale2*rect[2]/(4.5*lead*ppm));
                centre=pixel(0);
                double factor=rect[2]*.5/centre[0];
                var axis=pixel(lead);
                double pitchPixels=(axis[0]-centre[0])*factor;
                var view=new{file=AX,pid,tid,frame=frame.ToInt64(),hwnd=hwnd.ToInt64(),rect,centre,factor,axis,
                    pitch_pixels=pitchPixels,lead_mm_rev=lead,driver=table.Name2};
                trace("axis_viewport_window",view);
                Need(factor>0 && Math.Abs(centre[1]*factor-rect[3]*.5)<5 &&
                    Math.Abs(axis[1]-centre[1])<.01 && Near(pitchPixels,rect[2]/4.5,2),"invalid table projection");
                Func<double,int[]> project=mm=>{
                    var point=pixel(mm);
                    int x=checked((int)Math.Round(point[0]*factor)),y=checked((int)Math.Round(point[1]*factor));
                    Need(x>=3 && x<rect[2]-3 && y>=3 && y<rect[3]-3,"point outside private viewport");
                    return new[]{x,y};
                };
                int messages=0;
                Action<uint,int[],bool> send=(msg,xy,down)=>{
                    int id;
                    var bounds=new int[4];
                    // guard() and cleanup() both revalidate the frame, private
                    // desktop, child process start, PID and Job membership.
                    if(msg==514)cleanup();else guard();
                    Need(GetWindowThreadProcessId(frame,out id)==tid && id==pid &&
                        GetWindowThreadProcessId(hwnd,out id)==tid && id==pid && IsChild(frame,hwnd) &&
                        GetClientRect(hwnd,bounds) && rect.SequenceEqual(bounds) &&
                        PostMessage(hwnd,msg,new IntPtr(down?1:0),new IntPtr((xy[1]<<16)|(xy[0]&65535))),
                        "lost owned table viewport");
                    ++messages;
                };
                foreach(int direction in new[]{1,-1}){
                    double target=(direction>0?1.2:-.8)*lead;
                    int steps=direction>0?24:40;
                    Active(d,true);d.SetPickMode();d.ClearSelection2(true);Thread.Sleep(250);
                    var xy=project(start);
                    send(512,xy,false);Thread.Sleep(160);send(513,xy,true);
                    try{Thread.Sleep(140);}finally{send(514,xy,false);}
                    Thread.Sleep(300);
                    var sel=(ISelectionMgr)d.SelectionManager;
                    var picked=sel.GetSelectedObjectCount2(-1)==1?sel.GetSelectedObjectsComponent4(1,-1) as IComponent2:null;
                    bool ok=picked!=null && picked.GetID()==table.GetID() && picked.Name2==table.Name2 &&
                        Eq(picked.GetPathName(),At(TB));
                    trace("axis_viewport_hit",new{direction,start,target,steps,xy,ok,name=picked==null?null:picked.Name2});
                    d.ClearSelection2(true);Thread.Sleep(250);
                    Need(ok,"table viewport hit not confirmed");
                    Active(d,true);
                    double previous=start;
                    send(512,xy,false);Thread.Sleep(160);send(513,xy,true);
                    try{
                        Thread.Sleep(200);
                        for(int k=1;k<=steps;k++){
                            double command=start+(target-start)*k/steps;
                            xy=project(command);
                            send(512,xy,true);Thread.Sleep(42);
                            if(k%4!=0)continue;
                            Thread.Sleep(90);
                            double angle;
                            double actual=ViewportReading(parts,lead,"held_"+k,direction,command,samples,out angle);
                            // Sub-half-turn samples resolve the sign without
                            // assuming an integer number of screw turns.
                            double turns=(actual-previous)/lead;
                            Need(turns*direction>.025 && Math.Abs(turns)<.45 &&
                                Near(ViewportPhase(angle-previousAngle),360*turns,.02),"invalid signed back-drive");
                            previous=actual;previousAngle=angle;
                        }
                        Thread.Sleep(250);
                    }finally{send(514,xy,false);}
                    Thread.Sleep(480);Active(d,true);d.ClearSelection2(true);
                    double released=ViewportReading(parts,lead,"released",direction,target,samples,out previousAngle);
                    Rebuild(d);
                    double rebuilt=ViewportReading(parts,lead,"rebuilt",direction,target,samples,out previousAngle);
                    Need(Near(released,previous,.0001) && Near(rebuilt,released,.0001) &&
                        Near(rebuilt,target,.2*lead),"table drag lost or outside target band");
                    start=rebuilt;
                }
                Need(samples.Count==21 && messages==76,"incomplete viewport test");
                Results.Add("viewport_drag",new{input="private_WM_MOUSE",manual_drag_verified=false,
                    view,messages,samples,travel_mm=start,angle_deg=previousAngle});
                return start;
            }finally{
                cleanup();
                v.FrameState=oldView;sw.FrameState=0;sw.FrameWidth=width;sw.FrameHeight=height;sw.FrameState=state;
                v.Orientation3=oldOrientation;v.Scale2=oldScale;v.Translation3=oldTranslation;
                d.GraphicsRedraw2();
            }
        }
    }
}
