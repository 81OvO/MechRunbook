using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        void FiveEnableFlex(){
            guard();VerifyBytes();
            Need(sw.GetDocumentCount()==0 && artifacts[FiveControl]==artifacts[FiveTop],"expected untouched clone");
            int e=0,w=0;
            var d=(IModelDoc2)sw.OpenDoc6(At(FiveTop),2,1|64,"",ref e,ref w);
            trace("five_edit_copy",new{file=FiveTop,source=FiveControl,original=artifacts[FiveControl],e,w});
            Need(d!=null && Eq(d.GetPathName(),At(FiveTop)) && e==0 && (w&~(2|32|8192))==0 &&
                !d.IsOpenedReadOnly(),"cannot open copied control");
            created.Add(d);Active(d,true);
            Need(Items((object)sw.GetDocuments()).Cast<IModelDoc2>().All(Owned),"foreign drive reference");
            Rebuild(d);
            var root=Find(d,FiveSub);
            string config=root.ReferencedConfiguration;
            d.ClearSelection2(true);
            Need(root.Solving==0 && root.IsFixed() && root.Select4(false,null,false),"select rigid subassembly");
            var sel=(ISelectionMgr)d.SelectionManager;
            Need(sel.GetSelectedObjectCount2(-1)==1 && Eq(((IComponent2)sel.GetSelectedObject6(1,-1)).GetPathName(),
                At(FiveSub)),"wrong selection");
            Active(d,true);
            bool ok=((IAssemblyDoc)d).CompConfigProperties6(2,1,true,true,config,false,false,1);
            d.ClearSelection2(true);
            Rebuild(d);
            root=Find(d,FiveSub);
            var row=new{file=FiveTop,config,ok,solving=root.Solving,grounded=root.IsFixed(),ref_config=root.ReferencedConfiguration};
            trace("five_set_flexible",row);
            Need(ok && row.solving==1 && row.grounded && row.ref_config==config,"flexible solve did not persist");
            AxisReseal(d,FiveTop);
            Need(artifacts[FiveControl]!=artifacts[FiveTop],"identical rigid and flexible files");
        }

        object[] FiveMates(IModelDoc2 d,bool sub){
            var names=sub?new[]{"PivotL","SeatL","PivotR","SeatR"}:
                new[]{"ElbowL","DepthL","ElbowR","DepthR","Closure"};
            var rows=Mates(d).Select(f=>{
                Healthy(f);
                var m=(IMate2)f.GetSpecificFeature2();
                Need(m.GetMateEntityCount()==2,"unexpected linkage mate");
                var refs=Enumerable.Range(0,2).Select(i=>((IComponent2)((IMateEntity2)m.MateEntity(i)).ReferenceComponent).Name2).ToArray();
                bool plane=f.Name.StartsWith("MR_Seat",StringComparison.Ordinal) || f.Name.StartsWith("MR_Depth",StringComparison.Ordinal);
                Need(refs[0]!=refs[1] && m.Type==(plane?Coincident:Concentric),"incorrect linkage constraint");
                bool locked=!plane && ((IConcentricMateFeatureData)f.GetDefinition()).LockRotation;
                Need(!locked,"locked linkage pivot");
                return new{name=f.Name,id=f.GetID(),type=m.Type,refs,healthy=true,locked};
            }).ToArray();
            Need(rows.Length==names.Length && names.All(s=>rows.Count(r=>r.name=="MR_"+s)==1),"linkage mate inventory");
            return rows.Cast<object>().ToArray();
        }
        void FiveInspect(IModelDoc2 d,string phase,string file){
            var a=(IAssemblyDoc)d;
            var root=Find(d,FiveSub);
            var members=Items((object)a.GetComponents(false)).Cast<IComponent2>().ToArray();
            Need(!a.HasUnloadedComponents() && a.GetLightWeightComponentCount()==0 && members.Length==6 &&
                a.GetComponentCount(true)==3 && members.Select(c=>Path.GetFileName(c.GetPathName())).OrderBy(x=>x)
                .SequenceEqual(FiveFiles.Take(6).OrderBy(x=>x)),"five-bar assembly inventory");
            var components=members.Select(c=>{
                var p=(IComponent2)c.GetParent();
                string part=Path.GetFileName(c.GetPathName());
                bool nested=part==FiveBase || part==FiveL || part==FiveR;
                var child=(IModelDoc2)c.GetModelDoc2();
                var entry=new{id=c.Name2,file=part,path=c.GetPathName(),model=child.GetPathName(),parent=p==null?null:p.Name2,
                    grounded=c.IsFixed(),status=c.GetConstrainedStatus(),suppression=c.GetSuppression2(),
                    config=c.ReferencedConfiguration,pose=Pose(c)};
                trace("five_component",entry);
                Need(Eq(entry.path,At(part)) && Eq(entry.model,At(part)) && !c.IsVirtual && !c.IsHidden(false) &&
                    !c.IsSuppressed() && (entry.suppression==2 || entry.suppression==3) &&
                    (entry.status==2 || entry.status==3) && (nested?entry.parent==root.Name2:p==null) &&
                    (nested || entry.grounded==(part==FiveSub)) && entry.pose.All(Job.Finite) &&
                    Near(entry.pose[12],1),"unexpected member "+part);
                if(part!=FiveSub)FiveReadPart(child,part,phase);
                return entry;
            }).ToArray();
            var row=new{phase,file,solving=root.Solving,components,top_mates=FiveMates(d,false),
                sub_mates=FiveMates((IModelDoc2)root.GetModelDoc2(),true)};
            trace("five_snapshot",row);fiveSnapshots.Add(row);
            Need(row.solving==(file==FiveTop?1:0),"incorrect solve mode");
        }
        void FiveInterference(IModelDoc2 d,string phase,int segment){
            Active(d);d.ClearSelection2(true);
            var detector=(IInterferenceDetectionMgr)((IAssemblyDoc)d).InterferenceDetectionManager;
            try{
                detector.TreatCoincidenceAsInterference=false;detector.TreatSubAssembliesAsComponents=false;
                detector.ShowIgnoredInterferences=true;detector.MakeInterferingPartsTransparent=false;
                int returned=Items((object)detector.GetInterferences()).Length;
                var row=new{phase,segment,count=detector.GetInterferenceCount(),returned,
                    coincidence=detector.TreatCoincidenceAsInterference,subassemblies=detector.TreatSubAssembliesAsComponents};
                trace("five_interference",row);fiveChecks.Add(row);
                Need(row.count==0 && returned==0 && !row.coincidence && !row.subassemblies,"five-bar interference");
            } finally {detector.Done();}
        }
        internal void FiveRun(string mode,string source){
            bool issue=mode=="five-issue",reopen=mode=="five-reopen";
            Need(((mode=="five-build" || issue) && source==null) ||
                 ((mode=="five-verify" || reopen) && source!=null),"invalid linkage operation");
            Need(sw.GetDocumentCount()==0,"idle session expected");
            if(mode=="five-build" || issue){
                if(!Directory.Exists(dir))AxisDirectory();
                Need(Directory.GetFileSystemEntries(dir).Length==0 && artifacts.Count==0,"new project required");
                FiveBuild();
            }
            Need(FiveFiles.All(artifacts.ContainsKey) && artifacts[FiveControl]!=artifacts[FiveTop],"incomplete linkage project");
            VerifyBytes();
            if(fiveDelivery){
                FiveMeasure(Open(FiveCR),"reopened",6);
                CloseOwned();VerifyBytes();
                fiveData.Add("depth",fiveDepth);
            }
            foreach(string file in new[]{FiveControl,FiveTop}){
                string phase=file==FiveControl?"rigid":"flexible";
                bool write=issue && file==FiveTop;
                var d=write?FiveEditable():Open(file);
                Need(Items((object)sw.GetDocuments()).Cast<IModelDoc2>().All(Owned),"foreign model");
                FiveInspect(d,phase,file);
                if(reopen){
                    if(file==FiveTop)FiveSaved(d);
                    CloseOwned();VerifyBytes();
                    continue;
                }
                FiveDrag(d,phase,file,write);
                var root=Find(d,FiveSub);
                Need(root.Solving==(file==FiveTop?1:0),"solve mode changed during motion");
                trace("five_after_motion",new{phase,solving=root.Solving,top_mates=FiveMates(d,false),
                    sub_mates=FiveMates((IModelDoc2)root.GetModelDoc2(),true)});
                if(write){
                    FiveSavePosition(d);
                    FiveSaved(Open(FiveTop));
                }
                CloseOwned();VerifyBytes();
            }
            fiveData.Add("geometry",new{left=new[]{-60,0},right=new[]{60,0},a=40,b=40,c=100,d=100});
            fiveData.Add("samples",fiveSamples);fiveData.Add("interference",fiveChecks);fiveData.Add("snapshots",fiveSnapshots);
        }
    }
}
