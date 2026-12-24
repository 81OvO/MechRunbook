using System;
using System.IO;
using System.Linq;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Collections.Generic;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        const double HalfStroke=65,Clearance=88;
        static double DensityFor(string file){
            return file==BP || file==TB || file==CP ? 2700 : file==SM?4100:7850;
        }
        static string AxisMotion(string file){
            return file==BS || file==MS || file==CP ? "rotary" :
                file==SL || file==TB || file==BN ? "linear" : "fixed";
        }
        static double AxisVolume(string file){
            double pi=Math.PI;
            switch(file){
                case BP:return 120*10*318;
                case GR:return 14*13*220;
                case DB:case EB:return (44*51-64*pi)*12;
                case SM:return (60*63-4*4-64*pi)*60;
                case MS:return 64*pi*72;
                case CP:return (14*14-64)*pi*20;
                case BS:return pi*(64*246+80*4);
                case BN:return (32*30-8.1*8.1*pi)*26;
                case SL:return (22*36+2*4*6)*48;
                case TB:return 110*10*60;
                default:throw new InvalidDataException(file);
            }
        }
        void AxisOtherPart(IModelDoc2 d,string file){
            switch(file){
                case BP:Sketch(d,"MR_BasePlate",s=>Block(s,-60,60,-43,-33),318);break;
                case GR:Sketch(d,"MR_Guide",s=>Block(s,-7,7,-33,-20),220);break;
                case SM:
                    Sketch(d,"MR_ServoHousing",s=>{
                        Polygon(s,-30,-33,30,-33,30,26,26,30,-26,30,-30,26);
                        Circle(s,0,0,8);
                    },60);break;
                case MS:Sketch(d,"MR_Rotor",s=>Circle(s,0,0,8),72);break;
                case CP:
                    Sketch(d,"MR_RigidCoupling",s=>{Circle(s,0,0,14);Circle(s,0,0,8);},20);break;
                case SL:
                    Sketch(d,"MR_Saddle",s=>Polygon(s,-11,-26,-7,-26,-7,-20,7,-20,7,-26,11,-26,11,16,-11,16),48);break;
                case TB:Sketch(d,"MR_Table",s=>Block(s,-55,55,16,26),60);break;
                default:throw new InvalidDataException(file);
            }
        }
        void AxisFinishPart(IModelDoc2 d,string file){
            double density=DensityFor(file);
            var ext=(IModelDocExtension)d.Extension;
            bool set=ext.SetUserPreferenceDouble(7,0,density);
            double read=ext.GetUserPreferenceDouble(7,0);
            trace("axis_density",new{file,density,set,read});
            AxisProperty(d,"MR_Density_kg_m3",density.ToString("G",CultureInfo.InvariantCulture));
            AxisProperty(d,"MR_Role",AxisMotion(file));
            double[] color=file==TB || file==CP ? new[]{.98,.53,.10} : file==SL || file==BN ?
                new[]{.03,.48,.62} : file==SM || file==BP ? new[]{.20,.27,.34} :
                file==DB || file==EB ? new[]{.30,.43,.53} : new[]{.72,.78,.85};
            d.MaterialPropertyValues=color.Concat(new[]{.35,.72,.45,.35,0,0}).ToArray();
            Rebuild(d);
            var mass=(double[])Body(d).GetMassProperties(density);
            trace("axis_solid",new{file,mass,expected_volume_mm3=AxisVolume(file)});
            Need(Near(mass[3]*1e9,AxisVolume(file),.02),"part volume "+file);
        }
        void AxisSaveAssembly(IModelDoc2 d,string file){
            // Orient long travel along screen X, with the table uppermost.
            var view=(IModelView)d.ActiveView;
            double h=Math.Sqrt(.5),a=Math.PI/8,s=Math.Sin(a),c=Math.Cos(a);
            view.Orientation3=(MathTransform)((IMathUtility)sw.GetMathUtility()).CreateTransform(
                new[]{s,h*c,-h*c,0,h,h,c,-h*s,h*s,0,0,0,1,0,0,0});
            Rebuild(d);Save(d,file);Seal(file);
        }
        IComponent2 AxisRepeat(IModelDoc2 d,string file,double x,double z){
            // A second instance must reuse the first loaded, sealed part.
            Active(d,true);
            var existing=(IModelDoc2)Find(d,file).GetModelDoc2();
            Need(existing.IsOpenedReadOnly() && Eq(existing.GetPathName(),At(file)) &&
                Job.Sha(At(file))==artifacts[file],"unsealed repeated part");
            d.ClearSelection2(true);
            var asm=(IAssemblyDoc)d;
            var c=(IComponent2)asm.AddComponent5(At(file),0,"",false,"",0,0,0);
            Need(c!=null && !c.IsFixed() && ReferenceEquals((object)c.GetModelDoc2(),existing),"repeated part failed");
            var m=new[]{1d,0,0,0,1,0,0,0,1,x*.001,0,z*.001,1,0,0,0};
            c.Transform2=(MathTransform)((IMathUtility)sw.GetMathUtility()).CreateTransform(m);
            trace("axis_repeat",new{file,instance=c.Name2,pose=Pose(c)});
            Need(Pose(c).Zip(m,(a,b)=>Near(a,b,1e-8)).All(v=>v),"repeat placement failed");
            return c;
        }
        void AxisBuild(double lead){
            foreach(string file in AxisParts)AxisPart(file,lead);
            var d=Create(2);
            var bed=Insert(d,BP,0,0,-86,true);
            Mate(d,"MotorMount",Lock,bed,Insert(d,SM,0,0,-86,false));
            Mate(d,"RailL",Lock,bed,Insert(d,GR,-42,0,0,false));
            Mate(d,"RailR",Lock,bed,AxisRepeat(d,GR,42,0));
            Mate(d,"DriveMount",Lock,bed,Insert(d,DB,0,0,0,false));
            Mate(d,"EndMount",Lock,bed,Insert(d,EB,0,0,208,false));
            AxisSaveAssembly(d,AF);

            d=Create(2);
            Insert(d,AF,0,0,0,true);
            var bearing=Find(d,DB);
            AxisTrain(d,bearing,lead);
            var screw=Find(d,BS);
            var nut=Find(d,BN);
            var coupling=Insert(d,CP,0,0,-24,false);
            Mate(d,"OutputHub",Lock,screw,coupling);
            Mate(d,"InputHub",Lock,coupling,Insert(d,MS,0,0,-86,false));
            var table=Insert(d,TB,0,0,83,false);
            Mate(d,"NutFlange",Lock,nut,table);
            Mate(d,"SaddleL",Lock,table,Insert(d,SL,-42,0,89,false));
            Mate(d,"SaddleR",Lock,table,AxisRepeat(d,SL,42,89));

            var stroke=(IDistanceMateFeatureData)((IAssemblyDoc)d).CreateMateData(5);
            stroke.EntitiesToMate=new[]{new DispatchWrapper(AxisFace(bearing,2,12)),new DispatchWrapper(AxisFace(nut,2,0))};
            stroke.MateAlignment=1;stroke.IsAdvancedMate=true;
            stroke.Distance=Clearance*.001;
            stroke.MaximumDistance=(Clearance+HalfStroke)*.001;
            stroke.MinimumDistance=(Clearance-HalfStroke)*.001;
            trace("axis_limit_input",new{stroke.Distance,stroke.MaximumDistance,stroke.MinimumDistance,stroke.IsAdvancedMate});
            AxisNewMate(d,stroke,"Travel");
            Rebuild(d);
            AxisLimits(d);
            trace("axis_origin",new{screw=Pose(screw),nut=Pose(nut),table=Pose(table)});
            Need(Near(Pose(nut)[11],.100,1e-7),"limit mate changed centre position");
            AxisSaveAssembly(d,AX);
        }
        double[] AxisLimits(IModelDoc2 d){
            var f=Mates(d).Single(x=>x.Name=="MR_Travel");Healthy(f);
            var limit=(IDistanceMateFeatureData)f.GetDefinition();
            trace("axis_limits",new{limit.IsAdvancedMate,limit.MinimumDistance,limit.MaximumDistance,limit.Distance,
                limit.FlipDimension,limit.MateAlignment});
            double a=limit.MinimumDistance*1000-Clearance,b=limit.MaximumDistance*1000-Clearance;
            Need(limit.IsAdvancedMate && Near(a,-HalfStroke) && Near(b,HalfStroke),"unexpected stroke limits");
            return new[]{a,b};
        }
        static double AxisSpan(IBody2 b,int i){
            double x=0,y=0,z=0;
            Need(b.GetExtremePoint(i==0?1:0,i==1?1:0,i==2?1:0,out x,out y,out z),"upper extreme");
            double upper=new[]{x,y,z}[i];
            Need(b.GetExtremePoint(i==0?-1:0,i==1?-1:0,i==2?-1:0,out x,out y,out z),"lower extreme");
            return (upper-new[]{x,y,z}[i])*1000;
        }
        string AxisText(IModelDoc2 d,string key){
            string raw,resolved;bool evaluated,linked;
            AxisProps(d).Get6(key,false,out raw,out resolved,out evaluated,out linked);
            Need(!linked && !String.IsNullOrEmpty(raw) && raw==resolved,"missing property "+key);
            return raw;
        }
        double AxisNumber(IModelDoc2 d,string key){
            return Double.Parse(AxisText(d,key),CultureInfo.InvariantCulture);
        }
        object AxisReadPart(IComponent2 comp){
            var d=(IModelDoc2)comp.GetModelDoc2();
            var file=Path.GetFileName(comp.GetPathName());
            var b=Body(d);
            double density=AxisNumber(d,"MR_Density_kg_m3");
            var mass=(double[])b.GetMassProperties(density);
            var pose=Pose(comp);
            var motion=AxisText(d,"MR_Role");
            double iz=mass[8];
            var spans=Enumerable.Range(0,3).Select(i=>AxisSpan(b,i)).ToArray();
            double diameter=0;
            if(motion=="rotary"){
                var cyl=Items((object)b.GetFaces()).Cast<IFace2>().Select(f=>(ISurface)f.GetSurface())
                    .Where(s=>s.IsCylinder()).Select(s=>(double[])s.CylinderParams).ToArray();
                Need(cyl.All(p=>Near(Math.Abs(p[5]),1) && Near(p[0],0) && Near(p[1],0)) &&
                    Near(mass[0],0,1e-8) && Near(mass[1],0,1e-8) && Near(pose[9],0,1e-8) &&
                    Near(pose[10],0,1e-8) && Near(pose[8],1,1e-8),"rotary axis mismatch "+file);
                diameter=(file==BS?cyl.Min(p=>p[6]):cyl.Max(p=>p[6]))*2000;
            }
            var features=Features(d).Where(x=>x.Name.StartsWith("MR_",StringComparison.Ordinal) &&
                !x.Name.EndsWith("_Profile",StringComparison.Ordinal)).ToArray();
            foreach(var feature in features)Healthy(feature);
            var row=new{id=comp.Name2,file,motion,pose,dimensions_mm=spans,diameter_mm=diameter,length_mm=spans[2],
                density_kg_m3=density,volume_mm3=mass[3]*1e9,mass_kg=mass[5],inertia_kg_m2=iz,
                body_properties_si=mass,features=features.Select(x=>x.Name).ToArray(),
                document_density_kg_m3=((IModelDocExtension)d.Extension).GetUserPreferenceDouble(7,0)};
            trace("axis_part",row);
            Need(features.Length==(file==BS?3:1) && mass.All(Job.Finite) && Near(row.volume_mm3,AxisVolume(file),.02)
                && Near(mass[5],mass[3]*density,1e-8) && iz>0 && spans.All(n=>n>0)
                && Near(density,DensityFor(file)) && motion==AxisMotion(file),"part mismatch "+file);
            return row;
        }
        IComponent2[] AxisInventory(IModelDoc2 d,string phase,bool adapted=false){
            var asm=(IAssemblyDoc)d;
            var all=Items((object)asm.GetComponents(false)).Cast<IComponent2>().ToArray();
            var files=(adapted?ChangedParts:AxisParts).Concat(new[]{GR,SL,AF}).OrderBy(s=>s).ToArray();
            Need(!asm.HasUnloadedComponents() && asm.GetLightWeightComponentCount()==0 && asm.GetComponentCount(true)==8 &&
                all.Select(c=>Path.GetFileName(c.GetPathName())).OrderBy(s=>s).SequenceEqual(files),"axis inventory");
            foreach(var c in all){
                var p=(IComponent2)c.GetParent();
                var file=Path.GetFileName(c.GetPathName());
                bool child=AxisMotion(file)=="fixed" && file!=AF && file!=DriveRotor;
                var row=new{phase,id=c.Name2,file=c.GetPathName(),parent=p==null?null:p.Name2,pose=Pose(c),
                    model=((IModelDoc2)c.GetModelDoc2()).GetPathName(),suppression=c.GetSuppression2(),
                    fixed_to_parent=c.IsFixed(),config=c.ReferencedConfiguration};
                trace("axis_instance",row);
                Need(!c.IsVirtual && !c.IsHidden(false) && !c.IsSuppressed() && (row.suppression==2 || row.suppression==3)
                    && Eq(row.file,At(file)) && Eq(row.model,At(file)) && (child?p!=null && Eq(p.GetPathName(),At(AF)):p==null)
                    && row.pose.All(Job.Finite) && Near(row.pose[12],1) && (child || row.fixed_to_parent==(file==AF)),
                    "wrong reference or state "+file);
            }
            return all;
        }
        object[] AxisMates(IModelDoc2 d,bool frame,bool adapted=false){
            int[] expected=frame?(adapted?new[]{0,1,16,16,16,16}:new[]{16,16,16,16,16}):new[]{0,1,3,5,16,16,16,16,16,17};
            var mates=Mates(d).Select(f=>{
                Healthy(f);
                var m=(IMate2)f.GetSpecificFeature2();
                Need(m.GetMateEntityCount()==2,"not a two-entity mate "+f.Name);
                var refs=Enumerable.Range(0,2).Select(i=>((IComponent2)((IMateEntity2)m.MateEntity(i)).ReferenceComponent).Name2).ToArray();
                var row=new{name=f.Name,type=m.Type,refs};
                trace("axis_read_mate",row);
                Need(refs[0]!=refs[1],"self mate");
                return row;
            }).ToArray();
            Need(mates.Select(m=>m.type).OrderBy(t=>t).SequenceEqual(expected),"unexpected mate types");
            return mates.Cast<object>().ToArray();
        }
        readonly List<object> axisInterference=new List<object>();
        void AxisInterference(IModelDoc2 d,string stage){
            Active(d);d.ClearSelection2(true);
            var detector=(IInterferenceDetectionMgr)((IAssemblyDoc)d).InterferenceDetectionManager;
            try{
                detector.TreatCoincidenceAsInterference=false;detector.TreatSubAssembliesAsComponents=false;
                detector.ShowIgnoredInterferences=true;detector.MakeInterferingPartsTransparent=false;
                var collisions=Items((object)detector.GetInterferences());
                int count=detector.GetInterferenceCount();
                var row=new{stage,count,returned=collisions.Length,travel_mm=Pose(Find(d,BN))[11]*1000-100,
                    detector.TreatCoincidenceAsInterference,detector.TreatSubAssembliesAsComponents};
                trace("axis_interference",row);axisInterference.Add(row);
                Need(count==0 && collisions.Length==0 && !detector.TreatCoincidenceAsInterference &&
                    !detector.TreatSubAssembliesAsComponents,"solid interference at "+stage);
            }finally{detector.Done();}
        }
        double measuredTheta,measuredTravel;
        void AxisVerify(double lead,bool stops=false){
            var d=Open(AX);
            var all=AxisInventory(d,"reopened",retrofit!=null);
            var parts=all.Where(c=>!Eq(c.GetPathName(),At(AF))).Select(c=>retrofit==null?AxisReadPart(c):AdaptedPart(c)).ToArray();
            double read=AxisLead(d,"reopened");
            var bounds=AxisLimits(d);
            Need(Near(read,lead,1e-7) && Near(AxisNumber(d,"MR_Lead_mm"),read) &&
                Near(AxisNumber((IModelDoc2)Find(d,BS).GetModelDoc2(),"MR_Lead_mm"),read),"lead mismatch");
            var mates=AxisMates(d,false);
            var frameMates=AxisMates((IModelDoc2)Find(d,AF).GetModelDoc2(),true,retrofit!=null);
            if(retrofit!=null)CheckRetrofit(d);
            AxisInterference(d,"home");
            AxisDrag(d,read,true,stops);
            AxisInventory(d,"after_motion",retrofit!=null);
            if(retrofit!=null)ReadConstraints(d,"after_motion");
            Need(Near(AxisLead(d,"after_motion"),lead,1e-7),"lead changed during motion");
            AxisMates(d,false);
            Results.Add("mechanism",new{assembly=AX,axis="Z",pitch_mate="MR_Lead",lead_mm_rev=read,
                min_mm=bounds[0],max_mm=bounds[1],angle_deg=measuredTheta,travel_mm=measuredTravel,
                parts,mates,frame_mates=frameMates,interference=axisInterference});
            CloseOwned();
        }
    }
}

