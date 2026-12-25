using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        bool fiveDelivery;
        readonly List<object> fiveDepth=new List<object>();
        Dictionary<string,double[]> fivePosition;

        IDimension FiveMeasure(IModelDoc2 d,string phase,double target){
            Active(d,phase!="reopened");
            var feature=Features(d).Single(f=>f.Name=="MR_Arm");
            Healthy(feature);
            var dims=new List<IDimension>();
            int count=0;
            for(var v=feature.GetFirstDisplayDimension() as IDisplayDimension;v!=null;
                v=feature.GetNextDisplayDimension(v) as IDisplayDimension){
                Need(++count<=16,"unexpected extrusion dimension inventory");
                var p=(IDimension)v.GetDimension2(0);
                if(p!=null && Near(1000*p.SystemValue,target))dims.Add(p);
            }
            trace("five_dimension_candidates",new{phase,count,matches=dims.Count});
            Need(dims.Count==1,"expected one driving extrusion depth");
            var dim=dims.Single();
            var b=Body(d);
            var row=new{phase,file=FiveCR,feature=feature.Name,id=feature.GetID(),dimension=dim.FullName,
                depth_mm=dim.SystemValue*1000,span_mm=Enumerable.Range(0,3).Select(i=>AxisSpan(b,i)).ToArray(),
                volume_mm3=((double[])b.GetMassProperties(2700))[3]*1e9};
            trace("five_depth",row);fiveDepth.Add(row);
            Need(!String.IsNullOrEmpty(row.dimension) && Near(row.depth_mm,target) &&
                Near(row.span_mm[0],114) && Near(row.span_mm[1],14) && Near(row.span_mm[2],target) &&
                Near(row.volume_mm3,FiveVolume(FiveCR)*target/6,.01),"driving depth or solid mismatch");
            return dim;
        }
        void FiveTrial(IModelDoc2 d){
            Need(fiveDelivery && String.IsNullOrEmpty(d.GetPathName()) && d.GetType()==1,"new coupler required");
            var dim=FiveMeasure(d,"nominal",6);
            foreach(var target in new[]{5.5,6}){
                Active(d,true);
                double from=dim.SystemValue*1000;
                string dimension=dim.FullName;
                int status=dim.SetSystemValue3(target*.001,1,null);
                trace("five_set_depth",new{from_mm=from,to_mm=target,dimension,status});
                Need(status==0,"extrusion edit refused");
                Rebuild(d);
                dim=FiveMeasure(d,target==6?"restored":"trial",target);
            }
        }

        // Write access is restricted to the newly generated flexible assembly.
        // No input from another run or directory is ever opened for writing.
        IModelDoc2 FiveEditable(){
            guard();VerifyBytes();
            Need(fiveDelivery && sw.GetDocumentCount()==0 && artifacts.Count==FiveFiles.Length &&
                artifacts[FiveTop]!=artifacts[FiveControl],"freshly built assembly required");
            int e=0,w=0;
            var d=(IModelDoc2)sw.OpenDoc6(At(FiveTop),2,1|64,"",ref e,ref w);
            trace("five_open_position",new{file=FiveTop,original=artifacts[FiveTop],e,w});
            Need(e==0 && (w&~(2|32|8192))==0 && d!=null && d.GetType()==2 &&
                Eq(d.GetPathName(),At(FiveTop)) && !d.IsOpenedReadOnly(),"cannot edit new flexible assembly");
            created.Add(d);
            Active(d,true);
            Need(Items((object)sw.GetDocuments()).Cast<IModelDoc2>().All(Owned),"unowned reference");
            Rebuild(d);
            return d;
        }
        Dictionary<string,double[]> FivePosition(IModelDoc2 d){
            Need(Eq(d.GetPathName(),At(FiveTop)) &&
                Items((object)sw.GetDocuments()).Cast<IModelDoc2>().All(Owned),"unexpected assembly for pose");
            var keys=new[]{"sub","base","left","right","left_link","right_link"};
            var files=new[]{FiveSub,FiveBase,FiveL,FiveR,FiveCL,FiveCR};
            var poses=new Dictionary<string,double[]>();
            for(int i=0;i<keys.Length;i++){
                var c=Find(d,files[i]);
                var pose=Pose(c);
                Need(Eq(c.GetPathName(),At(files[i])) && Eq(((IModelDoc2)c.GetModelDoc2()).GetPathName(),At(files[i])) &&
                    !c.IsSuppressed() && pose.All(Job.Finite),"unexpected five-bar occurrence");
                poses.Add(keys[i],pose);
            }
            return poses;
        }
        void FiveSavePosition(IModelDoc2 d){
            Active(d,true);
            fivePosition=FivePosition(d);
            trace("five_before_save",new{poses=fivePosition,original=artifacts[FiveTop]});
            Need(Math.Max(Math.Abs(Angle(fivePosition["left"])-30),Math.Abs(Angle(fivePosition["right"])-150))>1,
                 "no displaced position");
            AxisReseal(d,FiveTop);
        }
        void FiveSaved(IModelDoc2 d){
            Active(d);Need(d.IsOpenedReadOnly(),"position must be read back without write access");
            var poses=FivePosition(d);
            var root=Find(d,FiveSub);
            var row=new{file=FiveTop,poses,solving=root.Solving,top_mates=FiveMates(d,false),
                sub_mates=FiveMates((IModelDoc2)root.GetModelDoc2(),true)};
            trace("five_saved",row);fiveData.Add("saved",row);
            Need(root.Solving==1 && root.IsFixed() &&
                 Math.Max(Math.Abs(Angle(poses["left"])-30),Math.Abs(Angle(poses["right"])-150))>1,
                 "lost flexible position");
            if(fivePosition!=null)foreach(var p in poses)
                Need(p.Value.Zip(fivePosition[p.Key],(a,b)=>Near(a,b,.000001)).All(ok=>ok),"pose changed on reopen "+p.Key);
        }

        void FiveBill(IModelDoc2 d,IView v){
            Active(d);
            var model=(IModelDoc2)v.ReferencedDocument;
            var feature=Features(d).Single(f=>f.GetTypeName2()=="BomFeat");
            var bill=(IBomFeature)feature.GetSpecificFeature2();
            var bom=Items((object)bill.GetTableAnnotations()).Cast<IBomTableAnnotation>().Single();
            var t=(ITableAnnotation)bom;
            var cols=Enumerable.Range(0,t.ColumnCount).Select(i=>t.GetColumnType2(i,false)).ToArray();
            int item=Array.IndexOf(cols,ItemNumberColumn),quantity=Array.IndexOf(cols,QuantityColumn),
                code=Array.IndexOf(cols,PartNumberColumn),custom=Array.FindIndex(cols,AxisPropertyColumn);
            var widths=Enumerable.Range(0,t.ColumnCount).Select(i=>t.GetColumnWidth(i)).ToArray();
            var heights=Enumerable.Range(0,t.RowCount).Select(i=>t.GetRowHeight(i)).ToArray();
            var pos=(double[])((IAnnotation)t.GetAnnotation()).GetPosition();
            string property=custom<0?null:bom.GetColumnCustomProperty(custom);
            var head=new{name=feature.Name,type=bill.TableType,property,columns=cols,widths,heights,position=pos,
                view=v.GetName2(),linked=v.GetKeepLinkedToBOM(),table=v.GetKeepLinkedToBOMName(),t.TitleVisible,t.AnchorType};
            trace("five_bom_header",head);
            Need(head.type==1 && cols.Length==4 && item>=0 && quantity>=0 && code>=0 && custom>=0 &&
                 property=="MR_Role" && head.linked && head.table==feature.Name &&
                 t.RowCount==6 && !t.TitleVisible && t.AnchorType==1,"invalid five-bar bill");
            var leaves=Items((object)((IAssemblyDoc)model).GetComponents(false)).Cast<IComponent2>()
                .Where(c=>Eq(Path.GetExtension(c.GetPathName()),".SLDPRT")).ToArray();
            Need(leaves.Length==5 && leaves.All(c=>Owned((IModelDoc2)c.GetModelDoc2())),"bill assembly references");
            var remaining=leaves.ToDictionary(c=>c.GetPathName(),StringComparer.OrdinalIgnoreCase);
            var numbers=new HashSet<string>();
            var rows=new List<object>();
            for(int i=0;i<t.RowCount;i++){
                string number,partNumber;
                int count=bom.GetComponentsCount2(i,"",out number,out partNumber);
                var cells=Enumerable.Range(0,t.ColumnCount).Select(j=>t.get_DisplayedText2(i,j,false)).ToArray();
                trace("five_bom_cells",new{i,number,partNumber,count,cells});
                if(count<=0)continue;
                var components=Items((object)bom.GetComponents2(i,"")).Cast<IComponent2>()
                    .Select(c=>new{instance=c.Name2,path=c.GetPathName()}).ToArray();
                var row=new{i,number,partNumber,count,role=cells[custom],cells,components};
                trace("five_bom_row",row);
                Need(count==1 && components.Length==1 && remaining.ContainsKey(components[0].path) &&
                     !String.IsNullOrEmpty(number) && numbers.Add(number) && cells[item]==number &&
                     cells[quantity]=="1" && cells[code]==partNumber,"invalid five-bar bill item");
                var leaf=remaining[components[0].path];
                Need(leaf.Name2==components[0].instance && Eq(components[0].path,At(partNumber+".SLDPRT")) &&
                     row.role==AxisText((IModelDoc2)leaf.GetModelDoc2(),"MR_Role"),"bill occurrence or role mismatch");
                remaining.Remove(components[0].path);rows.Add(row);
            }
            Need(rows.Count==5 && remaining.Count==0,"missing five-bar bill rows");
            var data=new{head.name,head.type,head.property,head.columns,head.widths,head.heights,head.position,
                head.view,head.linked,head.table,head.TitleVisible,head.AnchorType,rows};
            trace("five_bom",data);fiveData.Add("bom",data);
        }
    }
}
