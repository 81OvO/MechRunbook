using System;
using System.Threading;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        // Plan a cursor path only. The measured outputs are always read from
        // native occurrences. No solved component transform is set here.
        static double[] FivePointer(bool direct,bool left,double alpha,double beta){
            double a=alpha*Math.PI/180,b=beta*Math.PI/180;
            if(direct)return new[]{-60+24*Math.Cos(a),24*Math.Sin(a)};
            double lx=-60+40*Math.Cos(a),ly=40*Math.Sin(a);
            double rx=60+40*Math.Cos(b),ry=40*Math.Sin(b);
            double dx=(rx-lx)*.5,dy=(ry-ly)*.5,s=dx*dx+dy*dy;
            Need(s>1 && s<9999,"ambiguous or unreachable command");
            double h=Math.Sqrt((10000-s)/s);
            double wx=lx+dx-h*dy,wy=ly+dy+h*dx;
            double x=left?lx:rx,y=left?ly:ry;
            double ux=(wx-x)/100,uy=(wy-y)/100;
            // Material rail outside the centre slot, in local coupler mm.
            double offset=left?5:-5;
            return new[]{x+44*ux-offset*uy,y+44*uy+offset*ux};
        }
        void FiveDrag(IModelDoc2 doc,string phase,string file,bool write){
            bool flexible=file==FiveTop;
            Active(doc,write);
            Need(Eq(doc.GetPathName(),At(file)) && doc.IsOpenedReadOnly()==!write &&
                 (!write || (fiveDelivery && flexible && created.Contains(doc))),"wrong private assembly or access");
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
                double cx=0,cy=60;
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
                double target=Math.Min(rect[2]/184d,rect[3]/165d);
                zoom(v.Scale2*target/ppm);c=pixel(cx,cy);
                double scale=rect[2]*.5/c[0];
                var xAxis=pixel(cx+10,cy);var yAxis=pixel(cx,cy+10);
                double px=(xAxis[0]-c[0])*scale*.1;
                trace("five_viewport",new{phase,rect,c,scale,px,xAxis,yAxis});
                Need(px>0 && yAxis[1]<c[1] && Math.Abs(c[1]*scale-rect[3]*.5)<5,"invalid view map");
                Func<double[],int[]> project=position=>{
                    var p=pixel(position[0],position[1]);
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
                var root=Find(doc,FiveSub);var framePart=Find(doc,FiveBase);
                bool lag=false,direct=false;
                double[] lastL=null,lastR=null;
                Func<double[],double,int,double> joint=(pose,length,j)=>pose[9+j]*1000+length*pose[j];
                Func<int,string,string,double,double[]> sample=(segment,driver,step,command)=>{
                    Active(doc);
                    // Reacquire occurrence transforms on each side of the flexible
                    // boundary. A pointer obtained on the initial rebuild can be stale.
                    var a=Pose(Find(doc,FiveL));var b=Pose(Find(doc,FiveR));
                    var l=Pose(Find(doc,FiveCL));var r=Pose(Find(doc,FiveCR));
                    var poses=new{sub=Pose(root),@base=Pose(framePart),left=a,right=b,left_link=l,right_link=r};
                    var row=new{phase,flexible,segment,driver,step,command_deg=command,poses};
                    trace("five_sample",row);fiveSamples.Add(row);
                    foreach(var q in new[]{poses.sub,poses.@base,a,b,l,r})
                        Need(q.All(Job.Finite) && Near(q[8],1,1e-7) && Near(q[12],1,1e-7),"planar pose required");
                    Need(Near(a[9],-.06,1e-7) && Near(b[9],.06,1e-7) && Near(a[10],0,1e-7) && Near(b[10],0,1e-7)
                        && Near(l[11],.014,1e-7) && Near(r[11],.020,1e-7),"ground or plane drift");
                    double residual=Enumerable.Range(0,2).SelectMany(j=>new[]{
                        Math.Abs(joint(a,40,j)-joint(l,0,j)),Math.Abs(joint(b,40,j)-joint(r,0,j)),
                        Math.Abs(joint(l,100,j)-joint(r,100,j))}).Max();
                    trace("five_residual",new{phase,segment,step,max_mm=residual});
                    // Only the final direct-crank comparison may report a
                    // delayed top solve, and never after a rebuild. Reject
                    // partially detached or independently drifting links.
                    if(residual>=.001){
                        bool pending=direct && flexible && step!="rebuilt" &&
                            l.Zip(lastL,(x,y)=>Near(x,y,1e-8)).All(q=>q) &&
                            r.Zip(lastR,(x,y)=>Near(x,y,1e-8)).All(q=>q);
                        if(!pending)lag=true;
                    }
                    if(!direct){lastL=l;lastR=r;}
                    var angles=new[]{Angle(a),Angle(b)};
                    if(!flexible || segment==0)Need(Near(angles[0],30,.005) && Near(angles[1],150,.005),
                        "initial or rigid angle mismatch");
                    return angles;
                };
                double[] current=sample(0,"none","initial",0);
                FiveInterference(doc,phase,0);
                int index=0;
                foreach(double delta in (flexible?new[]{-16d,16,16,-16,-8}:new[]{-16d,-8})){
                    int segment=++index;
                    direct=segment==(flexible?5:2);
                    bool left=direct || segment<=2;
                    int which=left?0:1;
                    string targetFile=direct?FiveL:(left?FiveCL:FiveCR);
                    var targetPart=Find(doc,targetFile);
                    string driver=left?"left":"right";
                    double start=current[which];
                    var path=Enumerable.Range(0,21).Select(k=>{
                        double cmd=k*delta/20;
                        return project(FivePointer(direct,left,current[0]+(left?cmd:0),current[1]+(left?0:cmd)));
                    }).ToArray();
                    var xy=path[0];
                    doc.SetPickMode();doc.ClearSelection2(true);Thread.Sleep(220);Active(doc);
                    send(512,xy,false);Thread.Sleep(160);send(513,xy,true);Thread.Sleep(140);send(514,xy,false);Thread.Sleep(300);
                    var sel=(ISelectionMgr)doc.SelectionManager;
                    var picked=sel.GetSelectedObjectCount2(-1)==1?sel.GetSelectedObjectsComponent4(1,-1) as IComponent2:null;
                    bool ok=picked!=null && picked.Name2==targetPart.Name2 && picked.GetID()==targetPart.GetID() &&
                        Eq(picked.GetPathName(),At(targetFile));
                    trace("five_hit",new{phase,segment,driver,name=picked==null?null:picked.Name2,ok,xy,command_deg=delta,
                        file=targetFile,start_deg=start,pixels=path});
                    doc.ClearSelection2(true);Thread.Sleep(260);
                    Need(ok,"five-bar input not picked");
                    Active(doc);send(512,xy,false);Thread.Sleep(160);send(513,xy,true);
                    try{
                        Thread.Sleep(220);
                        for(int k=1;k<=20;k++){
                            double cmd=k*delta/20;
                            xy=path[k];
                            send(512,xy,true);Thread.Sleep(55);
                            if(k%5==0){Thread.Sleep(220);sample(segment,driver,"held_"+k,cmd);}
                        }
                        Thread.Sleep(280);
                    }finally{send(514,xy,false);}
                    Thread.Sleep(500);Active(doc);doc.ClearSelection2(true);
                    var released=sample(segment,driver,"released",delta);
                    Rebuild(doc);
                    current=sample(segment,driver,"rebuilt",delta);
                    Need(Near(current[0],released[0],.01) && Near(current[1],released[1],.01),"linkage pose lost on rebuild");
                    Need(!lag,"five-bar closure residual during drag, release or rebuild");
                    if(flexible)Need((current[which]-start)*Math.Sign(delta)>4,"input did not rotate");
                    FiveInterference(doc,phase,segment);
                }
            } finally {
                cleanup();v.FrameState=oldView;sw.FrameState=0;sw.FrameWidth=width;sw.FrameHeight=height;sw.FrameState=previousState;
            }
        }
    }
}
