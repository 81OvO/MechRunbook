using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        internal const string FiveTop="FiveBar.SLDASM",FiveControl="FiveRigid.SLDASM",FiveSub="FiveDrive.SLDASM",
            FiveBase="FiveFrame.SLDPRT",FiveL="CrankL.SLDPRT",FiveR="CrankR.SLDPRT",
            FiveCL="CouplerL.SLDPRT",FiveCR="CouplerR.SLDPRT";
        internal static readonly string[] FiveFiles={FiveBase,FiveL,FiveR,FiveCL,FiveCR,FiveSub,FiveControl,FiveTop};
        internal readonly Dictionary<string,object> fiveData=new Dictionary<string,object>();
        readonly List<object> fiveSamples=new List<object>(),fiveChecks=new List<object>(),fiveSnapshots=new List<object>();

        // A round-ended bar or slot, using the two pin centres as sketch datums.
        static void FiveCapsule(ISketchManager s,double first,double last,double radius){
            double a=first*.001,b=last*.001,r=radius*.001;
            Need(s.CreateLine(a,-r,0,b,-r,0)!=null && s.Create3PointArc(b,-r,0,b,r,0,b+r,0,0)!=null &&
                 s.CreateLine(b,r,0,a,r,0)!=null && s.Create3PointArc(a,r,0,a,-r,0,a-r,0,0)!=null,
                 "incomplete link contour");
        }
        static double FiveVolume(string file){
            double p=Math.PI,bore=p*4.1*4.1,pin=p*16;
            if(file==FiveBase)return (124*24+p*144-2*p*3.3*3.3)*8+pin*18;
            if(file==FiveL || file==FiveR)return (40*16+p*64-bore)*(file==FiveL?6:12)+pin*6;
            Need(file==FiveCL || file==FiveCR,"unknown bar");
            return (100*14+p*49-bore*(file==FiveCL?1:2)-(56*6+p*9))*6+(file==FiveCL?pin*6:0);
        }
        void FivePart(string file){
            var d=Create(1);
            bool left=file==FiveL || file==FiveCL;
            string role;
            double[] color;
            if(file==FiveBase){
                role="ground";color=new[]{.20,.29,.38};
                Sketch(d,"MR_Pedestal",s=>{
                    FiveCapsule(s,-62,62,12);
                    Circle(s,-35,0,3.3);Circle(s,35,0,3.3);
                },8);
                Sketch(d,"MR_AxisL",s=>Circle(s,-60,0,4),14);
                Sketch(d,"MR_AxisR",s=>Circle(s,60,0,4),20);
            }else if(file==FiveL || file==FiveR){
                role=left?"input_L":"input_R";
                color=left?new[]{.96,.34,.07}:new[]{.02,.37,.66};
                double height=left?6:12;
                Sketch(d,"MR_Crank",s=>{FiveCapsule(s,0,40,8);Circle(s,0,0,4.1);},height);
                Sketch(d,"MR_ElbowPin",s=>Circle(s,40,0,4),height+6);
            }else{
                role=left?"link_L":"link_R";
                color=left?new[]{1d,.66,.13}:new[]{.03,.64,.66};
                Sketch(d,"MR_Arm",s=>{
                    FiveCapsule(s,0,100,7);Circle(s,0,0,4.1);
                    FiveCapsule(s,22,78,3);
                    if(!left)Circle(s,100,0,4.1);
                },6);
                if(left)Sketch(d,"MR_WristPin",s=>Circle(s,100,0,4),12);
            }
            var ext=(IModelDocExtension)d.Extension;
            ext.SetUserPreferenceDouble(7,0,2700);
            Need(Near(ext.GetUserPreferenceDouble(7,0),2700),"link density not applied");
            AxisProperty(d,"MR_Density_kg_m3","2700");
            AxisProperty(d,"MR_Role",role);
            d.MaterialPropertyValues=color.Concat(new[]{.35,.72,.45,.35,0,0}).ToArray();
            Rebuild(d);
            if(fiveDelivery && file==FiveCR)FiveTrial(d);
            FiveReadPart(d,file,"built");
            Save(d,file);Seal(file);
        }
        void FiveReadPart(IModelDoc2 d,string file,string phase){
            var b=Body(d);
            var features=Features(d).Where(f=>f.Name.StartsWith("MR_",StringComparison.Ordinal) &&
                !f.Name.EndsWith("_Profile",StringComparison.Ordinal)).ToArray();
            foreach(var f in features)Healthy(f);
            var mass=(double[])b.GetMassProperties(2700);
            var spans=Enumerable.Range(0,3).Select(i=>AxisSpan(b,i)).ToArray();
            var role=AxisText(d,"MR_Role");
            var row=new{phase,file,role,features=features.Select(f=>f.Name).ToArray(),dimensions_mm=spans,
                volume_mm3=mass[3]*1e9,mass_kg=mass[5],body_properties_si=mass,
                density_kg_m3=((IModelDocExtension)d.Extension).GetUserPreferenceDouble(7,0)};
            trace("five_part",row);
            Need(mass.All(Job.Finite) && Near(row.volume_mm3,FiveVolume(file),.01) && Near(mass[5],2700*mass[3],1e-8) &&
                Near(row.density_kg_m3,2700) && Near(AxisNumber(d,"MR_Density_kg_m3"),2700) &&
                features.Length==(file==FiveBase?3:file==FiveCR?1:2),"link shape or mass "+file);
        }
        // Initial placement is only permitted on a newly inserted free body.
        // All movements after the first mate are native solver operations.
        IComponent2 FivePlace(IModelDoc2 d,string file,double x,double y,double z,double angle){
            var c=Insert(d,file,x,y,z,false);
            double t=angle*Math.PI/180,cs=Math.Cos(t),sn=Math.Sin(t);
            var m=new[]{cs,sn,0,-sn,cs,0,0,0,1,x*.001,y*.001,z*.001,1,0,0,0};
            c.Transform2=(MathTransform)((IMathUtility)sw.GetMathUtility()).CreateTransform(m);
            var p=Pose(c);
            trace("five_initial_placement",new{file,x,y,z,angle,pose=p});
            Need(m.Zip(p,(a,b)=>Near(a,b,1e-8)).All(v=>v),"initial link placement");
            return c;
        }
        object FiveCylinder(IComponent2 c,double x,double radius,double z){
            var hits=Items((object)Body((IModelDoc2)c.GetModelDoc2()).GetFaces()).Cast<IFace2>().Where(f=>{
                var s=(ISurface)f.GetSurface();
                if(!s.IsCylinder())return false;
                var p=(double[])s.CylinderParams;
                var box=(double[])f.GetBox();
                return Near(p[0]*1000,x) && Near(p[1],0) && Near(Math.Abs(p[5]),1) && Near(p[6]*1000,radius) &&
                    box[2]*1000<z && z<box[5]*1000;
            }).ToArray();
            trace("five_cylinder",new{instance=c.Name2,x,radius,z,count=hits.Length});
            Need(hits.Length==1,"ambiguous pin or bore "+c.Name2);
            var entity=c.GetCorrespondingEntity(hits[0]);
            var owner=entity is IFace2?((IEntity)entity).GetComponent() as IComponent2:null;
            Need(owner!=null && owner.Name2==c.Name2 && Eq(owner.GetPathName(),c.GetPathName()),"pin occurrence mismatch");
            return entity;
        }
        void FiveBuild(){
            foreach(var file in FiveFiles.Take(5))FivePart(file);
            var d=Create(2);
            var frame=Insert(d,FiveBase,0,0,0,true);
            foreach(bool left in new[]{true,false}){
                string side=left?"L":"R";
                double x=left?-60:60;
                var arm=FivePlace(d,left?FiveL:FiveR,x,0,8,left?30:150);
                Mate(d,"Pivot"+side,Concentric,FiveCylinder(frame,x,4,11),FiveCylinder(arm,0,4.1,3));
                Mate(d,"Seat"+side,Coincident,AxisFace(frame,2,8),AxisFace(arm,2,0));
            }
            Rebuild(d);Save(d,FiveSub);Seal(FiveSub);

            d=Create(2);
            var root=Insert(d,FiveSub,0,0,0,true);
            Need(root.Solving==0,"expected rigid reference configuration");
            foreach(bool left in new[]{true,false}){
                string side=left?"L":"R";
                double h=left?6:12;
                var arm=Find(d,left?FiveL:FiveR);
                double halfSpan=60-20*Math.Sqrt(3);
                var link=FivePlace(d,left?FiveCL:FiveCR,left?-halfSpan:halfSpan,20,8+h,
                    Math.Acos((left?halfSpan:-halfSpan)/100)*180/Math.PI);
                Mate(d,"Elbow"+side,Concentric,FiveCylinder(arm,40,4,h+3),FiveCylinder(link,0,4.1,3));
                Mate(d,"Depth"+side,Coincident,AxisFace(arm,2,h),AxisFace(link,2,0));
            }
            // A single cylindrical closure supplies the two remaining planar
            // coincidence equations. Axial stacking is already fixed at each elbow.
            Mate(d,"Closure",Concentric,FiveCylinder(Find(d,FiveCL),100,4,9),FiveCylinder(Find(d,FiveCR),100,4.1,3));
            Rebuild(d);Save(d,FiveControl);
            Seal(FiveControl);
            VerifyBytes();
            File.Copy(At(FiveControl),At(FiveTop),false);
            Need(Job.Sha(At(FiveTop))==artifacts[FiveControl],"rigid clone not exact");
            artifacts.Add(FiveTop,artifacts[FiveControl]);
            FiveEnableFlex();
        }
    }
}
