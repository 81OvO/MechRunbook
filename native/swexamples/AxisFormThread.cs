using System;
using System.Linq;
using System.Runtime.InteropServices;
using SolidWorks.Interop.sldworks;
using Dimensions=System.Collections.Generic.Dictionary<string,double>;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        // Single-start, round-root demonstration thread. The cutter moves
        // beyond both ends, so there is no cap or partial turn at either end.
        void MakeThread(IModelDoc2 d,Dimensions q){
            double diameter=q["thread_diameter"],pitch=q["thread_pitch"];
            Sketch(d,"MR_Blank",s=>Circle(s,0,0,diameter/2),8*pitch,false,false,pitch);
            var guide=PathSketch(d,"MR_HelixCircle",s=>Circle(s,0,0,diameter/2));
            var circle=(ISketchArc)PathSegments(d,guide.Name).Single();
            int sense=circle.GetRotationDir();
            trace("thread_helix",new{diameter,pitch,sense});
            Active(d,true);
            d.ClearSelection2(true);
            Need(guide.Select2(false,0),"cannot select helix circle");
            d.InsertHelix(sense<0,false,false,false,0,10*pitch*.001,pitch*.001,10,0,0);
            d.ClearSelection2(true);
            var helix=(IFeature)d.FeatureByPositionReverse(0);
            Healthy(helix);
            Need(helix.GetDefinition() is IHelixFeatureData,"missing native helix");
            helix.Name="MR_LeadPath";
            PathSweep(d,helix,"MR_RoundThread",.8*pitch,true);
            Active(d,true);
            if(PathFeature(d,"MR_LeadPath").Select2(false,0))d.BlankRefGeom();
            d.ClearSelection2(true);
            trace("thread_before",CheckThread(d,q));
            // Vary only pitch; blank length and cutter size are held fixed.
            // There is still overtravel in both directions at the trial pitch.
            double trial=pitch<=3.9?pitch+.1:pitch-.1;
            foreach(double value in new[]{trial,pitch}){
                Active(d,true);
                var f=PathFeature(d,"MR_LeadPath");
                var data=(IHelixFeatureData)f.GetDefinition();
                data.Pitch=value*.001;
                Need(f.ModifyDefinition(data,d,null),"helix pitch edit rejected");
                Rebuild(d);
                trace(value==trial?"thread_changed":"thread_restored",ReadThread(d,q,value));
            }
        }
        // Intersect the final solid, independently of the helix definition.
        // Normals requested so each hit has nine numbers including XYZ.
        double[][] ThreadRay(IModelDoc2 d,IBody2 body,double[] baseMm,double[] vector){
            var ext=(IModelDocExtension)d.Extension;
            int count=ext.RayIntersections(new[]{new DispatchWrapper(body)},baseMm.Select(x=>x*.001).ToArray(),
                vector,1,1e-8,1e-7,true);
            var hits=(double[])d.GetRayIntersectionsPoints();
            Need(count>0 && hits!=null && hits.Length==count*9 && hits.All(Job.Finite),"missing thread ray hits");
            return Enumerable.Range(0,count).Select(i=>new[]{hits[9*i+3]*1000,hits[9*i+4]*1000,hits[9*i+5]*1000}).ToArray();
        }
        double[] ThreadRoots(IModelDoc2 d,IBody2 body,double angle,double radius,double pitch,double cutter){
            // Along this line, a groove spans about sqrt(3)/2 cutter diameters
            // in Z. Exclude the planar ends before identifying complete pairs.
            double rho=radius-cutter/4,x=Math.Cos(angle),y=Math.Sin(angle);
            var hits=ThreadRay(d,body,new[]{rho*x,rho*y,0},new[]{0d,0,1}).Select(p=>p[2]).OrderBy(z=>z).ToArray();
            trace("thread_section",new{angle,rho,hits});
            var flanks=hits.Where(z=>z>cutter/.8+.001 && z<9*cutter/.8-.001).ToArray();
            var centers=flanks.Zip(flanks.Skip(1),(a,b)=>new{width=b-a,center=(a+b)/2})
                .Where(t=>Near(t.width,Math.Sqrt(3)*cutter/2,.02*cutter)).Select(t=>t.center).ToArray();
            Need(centers.Length>=6 && centers.Zip(centers.Skip(1),(a,b)=>Near(b-a,pitch,.005)).All(v=>v),
                "incorrect pitch on cut flanks");
            return centers;
        }
        // Integral of an ideal circular cutter tube clipped by the stock.
        // u is inward from the centreline, v is along the binormal. At fixed
        // v integrate the Jacobian g - (R/g)u in u, then use v=r sin(angle).
        static double ThreadRemoval(double radius,double cutter,double pitch,double length){
            double k=pitch/(2*Math.PI),r=cutter/2,g=Math.Sqrt(radius*radius+k*k);
            const int steps=256;
            double sum=0;
            for(int i=0;i<steps;i++){
                double angle=Math.PI*((i+.5)/steps-.5),v=r*Math.Sin(angle),upper=r*Math.Cos(angle);
                double lower=radius-Math.Sqrt(radius*radius-k*k*v*v/(g*g));
                if(upper>lower)sum+=upper*(upper-lower)*(g-.5*radius/g*(upper+lower));
            }
            return sum*Math.PI/steps*length/k;
        }
        object CheckThread(IModelDoc2 d,Dimensions q){
            return ReadThread(d,q,q["thread_pitch"]);
        }
        object ReadThread(IModelDoc2 d,Dimensions q,double pitch){
            double stock=q["thread_diameter"],length=8*q["thread_pitch"];
            double cutter=PathDiameter(d,"MR_RoundThread",.8*q["thread_pitch"],true);
            var h=(IHelixFeatureData)PathFeature(d,"MR_LeadPath").GetDefinition();
            var circle=(ISketchArc)PathSegments(d,"MR_HelixCircle").Single();
            double radius=circle.GetRadius()*1000;
            var data=new{radius_mm=radius,pitch_mm=h.Pitch*1000,height_mm=h.Height*1000,
                h.DefinedBy,h.StartingAngle,h.Clockwise,h.ReverseDirection,h.Revolution,h.Taper,h.VariablePitch};
            trace("thread_definition",data);
            Need(Near(radius*2,stock) && Near(data.pitch_mm,pitch) && Near(data.height_mm,10*pitch) &&
                data.DefinedBy==0 && Near(data.Revolution,10) && !data.VariablePitch && !data.Taper,
                "invalid round thread definition");
            var body=Body(d);
            double volume=PathVolume(body),removed=Math.PI*stock*stock/4*length-volume;
            double predicted=ThreadRemoval(radius,cutter,pitch,length);
            var spans=Enumerable.Range(0,3).Select(i=>AxisSpan(body,i)).ToArray();
            trace("thread_solid",new{spans,volume,removed,predicted});
            Need(Near(spans[0],stock,.005) && Near(spans[1],stock,.005) && Near(spans[2],length,.005) &&
                Near(removed,predicted,.002*predicted),"thread stock or swept volume mismatch");
            double angle=31*Math.PI/180;
            var first=ThreadRoots(d,body,angle,radius,pitch,cutter);
            var next=ThreadRoots(d,body,angle+Math.PI/2,radius,pitch,cutter);
            double measured=(first.Last()-first.First())/(first.Length-1);
            double phase=next[0]-first[0];
            phase-=measured*Math.Round(phase/measured);
            Need(Near(Math.Abs(phase),measured/4,.005),"turn advance at 90 degrees");
            double x=Math.Cos(angle),y=Math.Sin(angle);
            var root=ThreadRay(d,body,new[]{0d,0,first[2]},new[]{x,y,0})
                .Where(p=>p[0]*x+p[1]*y>0).Single();
            double minor=2*Math.Sqrt(root[0]*root[0]+root[1]*root[1]);
            Need(Near(minor,stock-cutter,.01),"thread root diameter mismatch");
            return new{helix=data,cutter_mm=cutter,span_mm=spans,volume_mm3=volume,removed_mm3=removed,
                expected_removal_mm3=predicted,roots_at_31_deg_mm=first,roots_at_121_deg_mm=next,
                measured_pitch_mm=measured,quarter_turn_mm=phase,hand=phase>0?"right":"left",minor_mm=minor};
        }
    }
}
