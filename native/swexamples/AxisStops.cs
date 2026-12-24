using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        object[] AxisFollowers(IComponent2[] followers,double theta,double response){
            return followers.Select(c=>{
                var file=System.IO.Path.GetFileName(c.GetPathName());
                var p=Pose(c);
                bool rotate=file==CP || file==MS || file==DriveRotor;
                double leak=Angle(p)-(rotate?theta:0);
                leak-=360*Math.Round(leak/360);
                double z=file==CP?-24:file==MS?-86:file==DriveRotor?retrofit.FaceZ:file==TB?83:89;
                double travel=1000*p[11]-z;
                Need(p.All(Job.Finite) && Near(p[8],1,1e-7) && Near(p[12],1,1e-7) &&
                    Near(p[10],0,1e-7) && Near(Math.Abs(p[9]),file==SL?.042:0,1e-7)
                    && Near(travel,rotate?0:response,.0001) && Math.Abs(leak)<.001,
                    "rigid train or carriage motion mismatch "+file);
                return (object)new{id=c.Name2,pose=p,travel_mm=travel,rotation_error_deg=leak};
            }).ToArray();
        }
        // This independent back-drive test pushes the table past both stops
        // via the owned side viewport. No component transform is assigned.
        void AxisStops(IModelDoc2 d,IModelView v,IMathUtility mu,int[] rect,
            Action<uint,int[],bool> send,IComponent2[] followers,double lead){
            var table=Find(d,TB);var nut=Find(d,BN);var screw=Find(d,BS);
            var samples=new List<object>();
            Active(d);d.SetPickMode();d.ClearSelection2(true);
            v.Orientation3=(MathTransform)mu.CreateTransform(new double[]{0,0,-1,0,1,0,1,0,0,0,0,0,1,0,0,0});
            d.ViewZoomtofit2();d.GraphicsRedraw2();Thread.Sleep(400);
            Action<double> zoom=sc=>{
                v.Scale2=sc;
                v.Translation3=(MathVector)mu.CreateVector(new[]{-.113*sc,-.021*sc,0.0});
                d.GraphicsRedraw2();Thread.Sleep(350);
            };
            Func<double,double[]> pixel=travel=>{
                var p=(IMathPoint)mu.CreatePoint(new[]{-.055,.021,.113+travel*.001});
                return (double[])((IMathPoint)p.MultiplyTransform(v.Transform)).ArrayData;
            };
            zoom(v.Scale2);
            var centre=pixel(0);
            double ppm=(pixel(10)[0]-centre[0])*rect[2]*.05/centre[0];
            Need(ppm>0 && Job.Finite(ppm),"invalid side view");
            zoom(v.Scale2*rect[2]/(210*ppm));
            centre=pixel(0);
            double factor=rect[2]*.5/centre[0];
            trace("axis_side_view",new{rect,centre,factor,xAxis=pixel(10)});
            Need(Math.Abs(centre[1]*factor-rect[3]*.5)<5,"invalid side projection");
            Func<double,int[]> project=travel=>{
                var p=pixel(travel);
                int x=(int)Math.Round(p[0]*factor),y=(int)Math.Round(p[1]*factor);
                Need(x>=3 && x<rect[2]-3 && y>=3 && y<rect[3]-3,"stop test outside viewport");
                return new[]{x,y};
            };
            foreach(int direction in new[]{1,-1}){
                double start=1000*Pose(table)[11]-83,target=direction*(HalfStroke+15);
                var xy=project(start);
                Active(d);d.SetPickMode();d.ClearSelection2(true);Thread.Sleep(250);
                send(512,xy,false);Thread.Sleep(160);send(513,xy,true);Thread.Sleep(140);send(514,xy,false);Thread.Sleep(300);
                var sel=(ISelectionMgr)d.SelectionManager;
                var picked=sel.GetSelectedObjectCount2(-1)==1?sel.GetSelectedObjectsComponent4(1,-1) as IComponent2:null;
                bool ok=picked!=null && picked.GetID()==table.GetID() && picked.Name2==table.Name2 && Eq(picked.GetPathName(),At(TB));
                trace("axis_stop_hit",new{direction,start,target,xy,ok,name=picked==null?null:picked.Name2});
                d.ClearSelection2(true);Thread.Sleep(250);
                Need(ok,"table pick failed");
                Func<string,double,double> sample=(stage,command)=>{
                    guard();
                    var p=Pose(screw);var q=Pose(nut);
                    double actual=1000*q[11]-100;
                    double angle=Angle(p),phase=angle-actual*360/lead;
                    phase-=360*Math.Round(phase/360);
                    var row=new{direction,stage,command_mm=command,travel_mm=actual,angle_deg=angle,
                        phase_error_deg=phase,leak_deg=Angle(q),screw=p,nut=q,train=AxisFollowers(followers,angle,actual)};
                    trace("axis_stop_sample",row);samples.Add(row);
                    Need(Math.Abs(actual)<=HalfStroke+.001 && Math.Abs(Angle(q))<.001 &&
                         Near(p[11],.012,1e-7) && Math.Abs(phase)<.01,"back-drive phase or stop violation");
                    return actual;
                };
                Active(d);send(512,xy,false);Thread.Sleep(150);send(513,xy,true);
                try{
                    Thread.Sleep(200);
                    int steps=(int)Math.Ceiling(Math.Abs(target-start)*2);
                    for(int k=1;k<=steps;k++){
                        double command=start+k*(target-start)/steps;
                        xy=project(command);send(512,xy,true);Thread.Sleep(28);
                        if(k%20==0 || k==steps){Thread.Sleep(90);sample("held_"+k,command);}
                    }
                    Thread.Sleep(300);
                }finally{send(514,xy,false);}
                Thread.Sleep(450);Active(d);d.ClearSelection2(true);
                double released=sample("released",target);
                Rebuild(d);
                double rebuilt=sample("rebuilt",target);
                Need(Near(released,direction*HalfStroke,.001) && Near(rebuilt,released,.001),"mechanical stop not retained");
                AxisInterference(d,direction>0?"upper":"lower");
            }
            Results.Add("stop_samples",samples);
        }
    }
}
