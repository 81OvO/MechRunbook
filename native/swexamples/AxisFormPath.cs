using System;
using System.Linq;
using SolidWorks.Interop.sldworks;
using Dimensions=System.Collections.Generic.Dictionary<string,double>;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        static IFeature PathFeature(IModelDoc2 d,string name){
            // The driving sketch can be absorbed under a sweep or helix.
            var f=((IPartDoc)d).FeatureByName(name) as IFeature;
            Need(f!=null && f.Name==name,"missing path feature "+name);
            Healthy(f);
            return f;
        }
        static ISketchSegment[] PathSegments(IModelDoc2 d,string name){
            var sketch=(ISketch)PathFeature(d,name).GetSpecificFeature2();
            return Items((object)sketch.GetSketchSegments()).Cast<ISketchSegment>().ToArray();
        }
        IFeature PathSketch(IModelDoc2 d,string name,Action<ISketchManager> draw){
            Active(d,true);
            trace("path_sketch",name);
            d.ClearSelection2(true);
            var front=Features(d).First(f=>f.GetTypeName2()=="RefPlane");
            Need(front.Select2(false,0),"front datum for "+name);
            var sk=(ISketchManager)d.SketchManager;
            sk.InsertSketch(true);
            Need(sk.ActiveSketch!=null,"cannot open path sketch");
            bool db=sk.AddToDB,show=sk.DisplayWhenAdded;
            try{sk.AddToDB=true;sk.DisplayWhenAdded=false;draw(sk);}
            finally{sk.DisplayWhenAdded=show;sk.AddToDB=db;}
            ((IFeature)sk.ActiveSketch).Name=name;
            sk.InsertSketch(true);
            d.ClearSelection2(true);
            return PathFeature(d,name);
        }
        void PathSweep(IModelDoc2 d,IFeature path,string name,double diameter,bool cut){
            Active(d,true);
            d.ClearSelection2(true);
            Need(path.Select2(false,4) && ((ISelectionMgr)d.SelectionManager).GetSelectedObjectCount2(4)==1,
                "select sweep path "+path.Name);
            var fm=(IFeatureManager)d.FeatureManager;
            trace("path_sweep",new{name,path=path.Name,diameter,cut});
            // Circular profile normal to the path. The last three arguments
            // select that profile, its diameter in metres and one direction.
            var f=cut?(IFeature)fm.InsertCutSwept5(false,false,0,false,false,0,0,false,0,0,0,0,
                true,true,0,true,false,false,false,true,diameter*.001,0):
                (IFeature)fm.InsertProtrusionSwept4(false,false,0,false,false,0,0,false,0,0,0,0,
                true,true,true,0,true,true,diameter*.001,0);
            Healthy(f);f.Name=name;
            Need(f.Name==name,"cannot name sweep");
            Rebuild(d);
        }
        double PathDiameter(IModelDoc2 d,string name,double target,bool cut){
            var f=PathFeature(d,name);
            var data=(ISweepFeatureData)f.GetDefinition();
            double diameter=data.CircularProfileDiameter*1000;
            trace("path_profile",new{name,type=f.GetTypeName2(),data.SweepType,data.CircularProfile,diameter});
            // swFmSweep 17, swFmSweepCut 18.
            Need(data.SweepType==(cut?18:17) && data.CircularProfile && Near(diameter,target),
                "unexpected sweep definition "+name);
            return diameter;
        }
        static double PathVolume(IBody2 body){
            var faults=(IFaultEntity)body.Check3;
            Need(faults!=null && faults.Count==0,"fault in swept body");
            return ((double[])body.GetMassProperties(1))[3]*1e9;
        }
        void MakeBend(IModelDoc2 d,Dimensions q){
            double a=q["bend_in"]*.001,b=q["bend_out"]*.001,r=q["bend_radius"]*.001;
            double diameter=q["bend_diameter"];
            var path=PathSketch(d,"MR_BendPath",s=>{
                double mid=r/Math.Sqrt(2);
                Need(s.CreateLine(0,0,0,a,0,0)!=null &&
                    s.Create3PointArc(a,0,0,a+r,r,0,a+mid,r-mid,0)!=null &&
                    s.CreateLine(a+r,r,0,a+r,r+b,0)!=null,"incomplete bend path");
            });
            PathSweep(d,path,"MR_Bend",diameter,false);
            trace("bend_before",CheckBend(d,q));
            double trial=diameter<=13?diameter+1:diameter-1;
            foreach(double value in new[]{trial,diameter}){
                Active(d,true);
                var f=PathFeature(d,"MR_Bend");
                var data=(ISweepFeatureData)f.GetDefinition();
                Need(data.AccessSelections(d,null),"cannot edit bend profile");
                try{data.CircularProfileDiameter=value*.001;}
                catch{data.ReleaseSelectionAccess();throw;}
                Need(f.ModifyDefinition(data,d,null),"bend profile edit rejected");
                Rebuild(d);
                var target=new Dimensions(q);
                target["bend_diameter"]=value;
                trace(value==trial?"bend_changed":"bend_restored",CheckBend(d,target));
            }
        }
        object CheckBend(IModelDoc2 d,Dimensions q){
            double a=q["bend_in"],b=q["bend_out"],r=q["bend_radius"];
            double diameter=PathDiameter(d,"MR_Bend",q["bend_diameter"],false);
            var segments=PathSegments(d,"MR_BendPath");
            var arc=segments.Single(s=>s.GetType()==1);
            var legs=segments.Where(s=>s.GetType()==0).Select(s=>s.GetLength()*1000).OrderBy(v=>v).ToArray();
            double radius=((ISketchArc)arc).GetRadius()*1000;
            double length=segments.Sum(s=>s.GetLength())*1000;
            var body=Body(d);
            var spans=Enumerable.Range(0,3).Select(i=>AxisSpan(body,i)).ToArray();
            double expected=Math.PI*diameter*diameter/4*(a+b+Math.PI*r/2);
            double volume=PathVolume(body);
            var result=new{diameter_mm=diameter,bend_radius_mm=radius,line_lengths_mm=legs,
                path_length_mm=length,span_mm=spans,volume_mm3=volume,expected_mm3=expected};
            trace("bend_geometry",result);
            Need(segments.Length==3 && legs.Length==2 && Near(legs[0],Math.Min(a,b)) &&
                Near(legs[1],Math.Max(a,b)) && Near(radius,r) && Near(length,a+b+Math.PI*r/2) &&
                Near(spans[0],a+r+diameter/2,.002) && Near(spans[1],b+r+diameter/2,.002) &&
                Near(spans[2],diameter,.002) && Near(volume,expected,expected*2e-5),"bend geometry mismatch");
            return result;
        }
    }
}
