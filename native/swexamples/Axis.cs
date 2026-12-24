using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        const string AX="ServoAxis.SLDASM",AF="AxisFrame.SLDASM",BS="BallScrew.SLDPRT",BN="BallNut.SLDPRT",
            DB="DriveBearing.SLDPRT",EB="EndBearing.SLDPRT",BP="BasePlate.SLDPRT",GR="GuideRail.SLDPRT",
            SM="ServoMotor.SLDPRT",MS="MotorShaft.SLDPRT",CP="Coupling.SLDPRT",TB="Table.SLDPRT",SL="Slider.SLDPRT";
        static readonly string[] AxisParts={DB,BS,BN,EB,BP,GR,SM,MS,CP,TB,SL};
        static ICustomPropertyManager AxisProps(IModelDoc2 d){
            return (ICustomPropertyManager)((IModelDocExtension)d.Extension).get_CustomPropertyManager("");
        }
        void AxisProperty(IModelDoc2 d,string key,string value){
            Active(d,true);
            int code=AxisProps(d).Add3(key,30,value,2);
            string raw,resolved;bool evaluated,linked;
            int result=AxisProps(d).Get6(key,false,out raw,out resolved,out evaluated,out linked);
            trace("axis_property",new{key,value,code,result,raw,resolved,evaluated,linked});
            Need(code==0 && resolved==value && !linked,"property mismatch "+key);
        }
        void SetLeadText(IModelDoc2 d,double lead){
            AxisProperty(d,"MR_Lead_mm",lead.ToString("G",CultureInfo.InvariantCulture));
        }
        static void Block(ISketchManager s,double a,double b,double y0,double y1){
            Polygon(s,a,y0,b,y0,b,y1,a,y1);
        }
        void AxisPart(string file,double lead){
            var d=Create(1);
            if(file==DB || file==EB){
                Sketch(d,"MR_Bearing",s=>{Block(s,-22,22,-33,18);Circle(s,0,0,8);},12);
            }else if(file==BS){
                Sketch(d,"MR_Shoulder",s=>Circle(s,0,0,12),4);
                Sketch(d,"MR_Spindle",s=>Circle(s,0,0,8),220);
                Sketch(d,"MR_Journal",s=>Circle(s,0,0,8),26,true);
                SetLeadText(d,lead);
            }else if(file==BN){
                Sketch(d,"MR_Nut",s=>{Block(s,-16,16,-14,16);Circle(s,0,0,8.1);},26);
            }else AxisOtherPart(d,file);
            AxisFinishPart(d,file);Save(d,file);Seal(file);
        }
        object AxisFace(IComponent2 c,int axis,double location,double radius=0){
            var body=Body((IModelDoc2)c.GetModelDoc2());
            var faces=Items((object)body.GetFaces()).Cast<IFace2>().Where(f=>{
                var s=(ISurface)f.GetSurface();
                if(radius>0){
                    if(!s.IsCylinder())return false;
                    var p=(double[])s.CylinderParams;
                    var b=(double[])f.GetBox();
                    return Near(1000*p[0],0) && Near(1000*p[1],0) && Near(Math.Abs(p[5]),1) &&
                        Near(1000*p[6],radius) && b[2]*1000<location && location<b[5]*1000;
                }
                return s.IsPlane() && Near(1000*((double[])s.PlaneParams)[3+axis],location) &&
                    Near(Math.Abs(((double[])f.Normal)[axis]),1);
            }).ToArray();
            trace("axis_locate",new{instance=c.Name2,axis,location,radius,count=faces.Length});
            Need(faces.Length==1,"face ambiguity on "+c.Name2);
            var entity=c.GetCorrespondingEntity(faces[0]);
            var owner=entity is IFace2?((IEntity)entity).GetComponent() as IComponent2:null;
            Need(owner!=null && owner.Name2==c.Name2 && Eq(owner.GetPathName(),c.GetPathName()),"wrong occurrence "+c.Name2);
            return entity;
        }
        IFeature AxisNewMate(IModelDoc2 d,object data,string name){
            Active(d,true);
            trace("axis_mate_request",name);
            var feature=((IAssemblyDoc)d).CreateMate(data) as IFeature;
            Need(feature!=null,"mate failed "+name);
            d.ClearSelection2(true);Need(d.EditRebuild3(),"mate rebuild "+name);
            feature.Name="MR_"+name;d.ClearSelection2(true);Healthy(feature);
            Need(feature.Name=="MR_"+name,"mate name "+name);
            return feature;
        }
        static IFeature LeadFeature(IModelDoc2 d){return Mates(d).Single(f=>f.Name=="MR_Lead");}
        double AxisLead(IModelDoc2 d,string phase){
            var feature=LeadFeature(d);Healthy(feature);
            var def=(IScrewMateFeatureData)feature.GetDefinition();
            var dims=new List<object>();
            for(var display=feature.GetFirstDisplayDimension() as IDisplayDimension;display!=null;
                display=feature.GetNextDisplayDimension(display) as IDisplayDimension){
                var dimension=(IDimension)display.GetDimension2(0);
                if(dimension!=null)dims.Add(new{dimension.FullName,dimension.SystemValue});
                Need(dims.Count<=8,"unexpected lead dimensions");
            }
            trace("axis_lead",new{phase,def.RevolutionType,def.RevolutionVal,def.Reverse,def.MateAlignment,dims});
            Need(def.RevolutionType==1 && Job.Finite(def.RevolutionVal) && def.RevolutionVal>0,"invalid pitch definition");
            return (def.Reverse?-1:1)*def.RevolutionVal*1000;
        }
        void AxisEditLead(IModelDoc2 d,double lead,string reason){
            Active(d,true);d.ClearSelection2(true);
            var feature=LeadFeature(d);
            // Reapplying the definition to a saved mate can reset its pitch
            // to the factory value. Preserve its references and edit only D1.
            if(reason!="variant"){
                var def=(IScrewMateFeatureData)feature.GetDefinition();
                def.RevolutionType=1;def.Reverse=false;def.RevolutionVal=lead*.001;
                trace("axis_modify",new{reason,lead,def.RevolutionType,def.RevolutionVal,def.Reverse});
                bool changed=feature.ModifyDefinition(def,d,null);
                trace("axis_modified",changed);
                Rebuild(d);
            }
            if(reason=="variant" || !Near(AxisLead(d,"modified"),lead,1e-7)){
                feature=LeadFeature(d);
                var display=feature.GetFirstDisplayDimension() as IDisplayDimension;
                Need(display!=null && feature.GetNextDisplayDimension(display)==null,"no unique lead dimension");
                var dim=(IDimension)display.GetDimension2(0);
                Need(dim!=null && Near(dim.SystemValue,Math.Abs(AxisLead(d,"pre_dimension"))*.001,1e-9),"ambiguous pitch units");
                int status=dim.SetSystemValue3(lead*.001,1,null);
                trace("axis_dim_set",new{status,dim.FullName,dim.SystemValue});
                Need(status==0 && Near(dim.SystemValue,lead*.001,1e-9),"native pitch dimension refused");
                Rebuild(d);
            }
            Need(Near(AxisLead(d,"written"),lead,1e-7),"lead edit did not persist");
        }
        void AxisTrain(IModelDoc2 d,IComponent2 bearing,double lead){
            var screw=Insert(d,BS,0,0,12,false);
            var nut=Insert(d,BN,0,0,100,false);
            Mate(d,"Radial",Concentric,AxisFace(bearing,2,6,8),AxisFace(screw,2,-12,8));
            Mate(d,"Axial",Coincident,AxisFace(bearing,2,12),AxisFace(screw,2,0));
            var asm=(IAssemblyDoc)d;
            var parallel=(IParallelMateFeatureData)asm.CreateMateData(3);
            parallel.EntitiesToMate=new[]{new DispatchWrapper(AxisFace(bearing,1,18)),new DispatchWrapper(AxisFace(nut,1,16))};
            parallel.MateAlignment=2;
            AxisNewMate(d,parallel,"AntiRotate");
            var a=(IEntity)AxisFace(nut,2,13,8.1);
            var b=(IEntity)AxisFace(screw,2,110,8);
            d.ClearSelection2(true);
            var sel=(ISelectionMgr)d.SelectionManager;
            var sd=sel.CreateSelectData();sd.Mark=1;
            Need(a.Select4(false,sd) && b.Select4(true,sd) && sel.GetSelectedObjectCount2(1)==2,"screw selection");
            var def=(IScrewMateFeatureData)asm.CreateMateData(LeadScrew);
            def.EntitiesToMate=new object[]{sel.GetSelectedObject6(1,1),sel.GetSelectedObject6(2,1)};
            def.RevolutionType=1;def.Reverse=false;def.RevolutionVal=lead*.001;
            trace("axis_create_lead",new{lead,def.RevolutionType,def.RevolutionVal,def.Reverse,def.MateAlignment});
            Need(Near(def.RevolutionVal,lead*.001,1e-9) && def.RevolutionType==1 && !def.Reverse,"creation input rejected");
            AxisNewMate(d,def,"Lead");
            if(!Near(AxisLead(d,"created"),lead,1e-7))AxisEditLead(d,lead,"correct_creation_default");
            SetLeadText(d,lead);
            Rebuild(d);
            trace("axis_pose",new{screw=Pose(screw),nut=Pose(nut)});
        }
        void AxisDirectory(){
            Need(!Directory.Exists(dir) && !File.Exists(dir),"new model folder required");
            Directory.CreateDirectory(dir);Job.Regular(dir,true);
        }
        internal void AxisCopy(string source,bool includePdf){
            Need(Job.Local(source)==source,"absolute model folder required");
            Job.Regular(source,true);AxisDirectory();
            var allowed=AxisParts.Concat(new[]{AX,AF}).ToArray();
            var names=allowed.Concat(allowed.SelectMany(n=>new[]{Path.ChangeExtension(n,".SLDDRW"),Path.ChangeExtension(n,".pdf")})).ToArray();
            foreach(var path in Directory.GetFiles(source)){
                string file=Path.GetFileName(path);
                Need(names.Contains(file,StringComparer.OrdinalIgnoreCase),"unexpected axis file "+file);
                if(!includePdf && Eq(Path.GetExtension(file),".pdf"))continue;
                Job.Regular(path,false);
                string hash=Job.Sha(path);
                File.Copy(path,At(file),false);
                Need(Job.Sha(At(file))==hash && Job.Sha(path)==hash,"copy mismatch "+file);
                artifacts.Add(file,hash);
            }
            Need(allowed.All(artifacts.ContainsKey),"incomplete model source");
            VerifyBytes();trace("axis_copy",new{source,includePdf,artifacts});
        }
        internal void RunAxis(string mode,double leadMm,string source){
            Need(leadMm>=.5 && leadMm<=20,"invalid lead");
            if(mode=="build"){
                AxisDirectory();AxisBuild(leadMm);AxisVerify(leadMm);
            }else if(mode=="variant"){
                AxisCopy(source,false);AxisVariant(leadMm);AxisVerify(leadMm);
            }else if(mode=="verify"){
                AxisCopy(source,true);
                // Resolve the drawing references in an empty session first. Loading
                // the assembly ahead of them can mask an incorrect reference.
                CheckAxisSheetsIfPresent(leadMm);
                AxisVerify(leadMm,true);
            }else{
                Need(mode=="probe","unsupported axis mode");
                AxisDirectory();
                foreach(string file in AxisParts.Take(3))AxisPart(file,leadMm);
                var d=Create(2);
                AxisTrain(d,Insert(d,DB,0,0,0,true),leadMm);
                Save(d,AX);Seal(AX);
                d=Open(AX);
                Need(Near(AxisLead(d,"reopened"),leadMm,1e-7),"saved screw definition mismatch");
                AxisDrag(d,leadMm);
                CloseOwned();
            }
            VerifyBytes();
            Need(Directory.GetFileSystemEntries(dir).Length==artifacts.Count,"unexpected model files");
            Results.Add("sha256",artifacts);
        }
    }
}


