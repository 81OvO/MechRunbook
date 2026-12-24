using System;
using System.Threading;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        void AxisDrag(IModelDoc2 doc,double lead,bool full=false,bool stops=false){
            const string file=AX;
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
                double cx=0,cy=0,radius=5.5;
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
                var driver=Find(doc,BS);
                var follower=Find(doc,BN);
                var followers=full?Items((object)((IAssemblyDoc)doc).GetComponents(true)).Cast<IComponent2>()
                    .Where(x=>new[]{CP,retrofit==null?MS:DriveRotor,TB,SL}.Contains(Path.GetFileName(x.GetPathName()))).ToArray():new IComponent2[0];
                Need(!full || followers.Length==5,"missing driven components");
                var initial=Pose(driver);
                var output=Pose(follower);
                var samples=new List<object>();
                double previous=0,advance=0,lastTheta=0;
                int segment=0;
                Need(driver.Name2!=null && !driver.IsFixed() && (follower==null || !follower.IsFixed()) &&
                    Near(initial[11],.012,1e-7) && Near(output[11],.100,1e-7) && Near(Angle(initial),0,.001),"unexpected starting pose");
                Action<string> measure=step=>{
                    var p=Pose(driver);
                    var q=Pose(follower);
                    double theta=Angle(p)-Angle(initial),response=(q[11]-output[11])*1000;
                    double signedError=response-(lead*theta/360);
                    var row=new{file,segment,step,theta,response,signedError,leak_deg=Angle(q)-Angle(output),input_pose=p,output_pose=q,train=AxisFollowers(followers,theta,response)};
                    trace("viewport_sample",row);samples.Add(row);
                    Need(p.All(Job.Finite) && Near(p[9],0,1e-7) && Near(p[10],0,1e-7) && Near(p[8],1,1e-7) &&
                        Near(p[11],.012,1e-7) && Near(p[12],1,1e-7) && Math.Abs(signedError)<.0001,
                        "signed motion or input axis mismatch");
                    Need(q.All(Job.Finite) && Near(q[9],0,1e-7) && Near(q[10],0,1e-7) && Near(q[8],1,1e-7) &&
                        Near(q[12],1,1e-7) && Math.Abs(Angle(q))<.001,"nut rotation or axis drift");
                    if(step.StartsWith("held_",StringComparison.Ordinal))
                        Need((theta-previous)*(segment==1?1:-1)>.2,"stationary or reversed input");
                    if(step=="rebuilt")Need(Near(theta,previous,.01),"release pose lost on rebuild");
                    if(segment==1 && step=="rebuilt"){measuredTheta=theta;measuredTravel=response;}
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
                    bool ok=picked!=null && picked.GetID()==driver.GetID() && picked.Name2==driver.Name2 && Eq(picked.GetPathName(),At(BS));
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
                if(full)AxisInterference(doc,"after_rotation");
                if(stops)AxisStops(doc,v,mu,rect,send,followers,lead);
            } finally {
                cleanup();v.FrameState=oldView;sw.FrameState=0;sw.FrameWidth=width;sw.FrameHeight=height;sw.FrameState=previousState;
            }
        }
    }
}
