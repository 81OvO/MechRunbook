using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        void SwingInterference(IModelDoc2 d,string phase){
            Active(d);d.ClearSelection2(true);
            var check=(IInterferenceDetectionMgr)((IAssemblyDoc)d).InterferenceDetectionManager;
            try{
                check.TreatCoincidenceAsInterference=false;check.TreatSubAssembliesAsComponents=false;
                check.ShowIgnoredInterferences=true;check.MakeInterferingPartsTransparent=false;
                int returned=Items((object)check.GetInterferences()).Length;
                int count=check.GetInterferenceCount();
                SwingRecord("interference",new{phase,count,returned,coincidence=check.TreatCoincidenceAsInterference});
                Need(count==0 && returned==0 && !check.TreatCoincidenceAsInterference,"rotary interference");
            }finally{check.Done();}
        }
        double SwingGap(double[] pose,int side){
            // Transform the ground post to the measured lever frame. Distances in mm.
            var post=swing.Post(side);
            double dx=post[0]-1000*pose[9],dy=post[1]-1000*pose[10];
            double x=dx*pose[0]+dy*pose[1],y=dx*pose[3]+dy*pose[4];
            double u=Math.Max(0,Math.Max(-swing.W/2-x,x-swing.R-swing.W/2));
            double v=Math.Max(0,Math.Abs(y)-swing.W/2);
            return Math.Sqrt(u*u+v*v)-post[2];
        }
        void SwingDrag(IModelDoc2 d,string file,string phase,int sign,bool back){
            Active(d);
            Need(d.IsOpenedReadOnly() && Eq(d.GetPathName(),At(SwingTop)),"drag on reopened working copy only");
            var mu=(IMathUtility)sw.GetMathUtility();
            var pivot=mu.CreatePoint(new[]{0d,0,0});var axis=mu.CreateVector(new[]{0d,0,1});
            var a=(IAssemblyDoc)d;
            var arm=Find(d,file);
            var frame=Find(d,SwingFrame);
            var before=ReadLinks(d);
            Need(before.Length==3 && before.All(m=>!m.locked && m.Connects(SwingFrame,file)),
                "unavailable or locked rotary connection");
            double start=Angle(Pose(arm)),end=back?swing.Q:sign*swing.Beta;
            Need(Near(start,back?sign*swing.Beta:swing.Q,.03),"drag start mismatch");
            var samples=new List<object>();
            int direction=back?-sign:sign,over=0;
            double command=start,previous=start,previousTarget=start,held=start;
            Action<string,bool?> capture=(step,reply)=>{
                guard();
                var moving=Find(d,file);var support=Find(d,SwingFrame);
                var p=Pose(moving);var root=Pose(support);
                double angle=Angle(p);
                var sample=new{step,command_deg=command,reply,pose=p,ground=root,angle_deg=angle,
                    phase,file,sign,back,arm_id=moving.GetID(),frame_id=support.GetID(),
                    arm_fixed=moving.IsFixed(),frame_fixed=support.IsFixed(),
                    gap_minus_mm=SwingGap(p,-1),gap_plus_mm=SwingGap(p,1),span_mm=swing.Span(angle)};
                trace("rotary_sample",sample);samples.Add(sample);
                Need(!sample.arm_fixed && sample.frame_fixed && sample.arm_id==arm.GetID() &&
                    sample.frame_id==frame.GetID(),"rotary grounding or occurrence changed during drag");
                SwingPose(root,true,0);SwingPose(p,false,angle);
                double target=Math.Min(swing.Beta,Math.Max(-swing.Beta,command));
                Need(Math.Abs(angle)<=swing.Beta+.02 && sample.gap_minus_mm>=-.02 &&
                    sample.gap_plus_mm>=-.02,"mechanical stop exceeded");
                Need(Near(angle,target,.03),"lever stalled, reversed or missed its commanded angle");
                if(step=="held"){
                    Need(reply==true || Math.Abs(command)>=swing.Beta-1e-6,"interior drag refused");
                    Need((target-previousTarget)*direction<=.03 || (angle-previous)*direction>0,
                        "rotary direction or progress mismatch");
                    if(!back && sign*command>swing.Beta+1e-6)over++;
                    held=angle;
                }else if(step!="initial"){
                    Need(Near(angle,held,.01) && Near(angle,previous,.01),"release or rebuild drift");
                }
                previous=angle;previousTarget=target;
            };
            capture("initial",null);
            d.ClearSelection2(true);
            var drag=(IDragOperator)a.GetDragOperator();
            Need(!arm.IsFixed() && drag.AddComponent(arm,false),"lever unavailable for native drag");
            drag.CollisionDetectionEnabled=false;drag.DynamicClearanceEnabled=false;
            drag.TransformType=1;drag.DragMode=0;
            bool begun=drag.BeginDrag(),ended=false;
            Need(begun,"native drag did not start");
            try{
                var targets=back?new[]{end}:new[]{end-sign,end-sign*.25,end,end+sign*.4,end+sign*3,end+sign*6};
                foreach(double target in targets){
                    while((target-command)*direction>1e-8){
                        double delta=direction*Math.Min(3,Math.Abs(target-command));
                        bool ok=drag.Drag((MathTransform)mu.CreateTransformRotateAxis(pivot,axis,delta*RadSwing));
                        command+=delta;
                        capture("held",ok);
                    }
                }
            } finally {ended=drag.EndDrag();}
            Need(ended,"native drag did not finish");
            capture("released",null);Rebuild(d);capture("rebuilt",null);
            var after=ReadLinks(d);
            SwingRecord("drag",new{phase,file,sign,back,begun,ended,samples,source="drag_api",links=after});
            Need(Job.Json(before)==Job.Json(after),"mate state changed during rotary drag");
            var final=Pose(Find(d,file));
            Need(Near(Angle(final),end,.03),"drag endpoint mismatch");
            Need(back || (over>=3 && Near(command,end+6*sign,.00001) && Math.Abs(SwingGap(final,sign))<=.05),
                "missing overpush or contact with intended end stop");
            SwingInterference(d,phase);
        }
        void SwingMotion(IModelDoc2 d,string file,string phase){
            SwingInspect(d,file,phase);SwingInterference(d,phase);
            foreach(int sign in new[]{1,-1}){
                SwingDrag(d,file,phase,sign,false);SwingDrag(d,file,phase,sign,true);
            }
        }
        void SwingExercise(string phase){
            VerifyBytes();
            SwingMeasure(Open(SwingFrame),SwingFrame,phase,swing.T);CloseOwned();
            SwingMeasure(Open(SwingLever),SwingLever,phase,swing.T);CloseOwned();
            var d=Open(SwingTop);
            SwingMotion(d,SwingLever,phase);
            CloseOwned();VerifyBytes();
        }
        void SwingIssue(string history){
            foreach(var file in new[]{SwingFrame,SwingPrior,SwingLever})SwingPart(file);
            var d=Create(2);
            Insert(d,SwingFrame,0,0,0,true);
            SwingConnect(d,SwingPrior);
            Save(d,SwingTop);Seal(SwingTop);
            d=Open(SwingTop);
            SwingMotion(d,SwingPrior,"original");CloseOwned();VerifyBytes();
            var frozen=SwingOriginal.ToDictionary(file=>file,file=>artifacts[file]);
            Need(!Directory.Exists(history) && !File.Exists(history),"fresh history required");
            Directory.CreateDirectory(history);Job.Regular(history,true);
            foreach(string file in new[]{SwingTop,SwingFrame})File.Copy(At(file),Path.Combine(history,file),false);
            // Write only the new local assembly. The original part and issue remain archived.
            guard();
            Need(sw.GetDocumentCount()==0,"documents remained open");
            int e=0,w=0;
            d=(IModelDoc2)sw.OpenDoc6(At(SwingTop),2,1|64,"",ref e,ref w);
            trace("rotary_edit",new{file=SwingTop,e,w});
            Need(d!=null && e==0 && (w&~(2|32|8192))==0 && !d.IsOpenedReadOnly() &&
                Eq(d.GetPathName(),At(SwingTop)) && d.GetType()==2,"cannot edit generated pivot assembly");
            created.Add(d);Active(d,true);Rebuild(d);
            SwingInspect(d,SwingPrior,"before_change");
            SwingRemove(d);
            SwingConnect(d,SwingLever);
            SwingInspect(d,SwingLever,"repaired");
            AxisReseal(d,SwingTop);
            VerifyBytes();Job.Regular(history,true);
            File.Move(At(SwingPrior),Path.Combine(history,SwingPrior));
            artifacts.Remove(SwingPrior);
            Need(Manifest(history,SwingOriginal).All(p=>p.Value==frozen[p.Key]),"previous issue changed");
            VerifyBytes();
        }
        internal void RunRotary(string mode,string source){
            bool issue=mode=="rotary-issue";
            Need(issue || mode=="rotary-reopen","unknown pivot operation");
            var files=(issue?new string[0]:SwingOutput).Concat(new[]{SwingSpec}).ToArray();
            var input=Manifest(source,files);
            string spec=Path.Combine(source,SwingSpec);
            Need(new FileInfo(spec).Length<=8192,"rotary parameter file too large");
            swing=new SwingDesign(File.ReadAllText(spec,Job.Utf8));
            Need(Job.Sha(spec)==input[SwingSpec],"parameters changed");
            AxisDirectory();
            var root=Path.GetDirectoryName(dir);
            string history=Path.Combine(root,"prior"),copy=Path.Combine(root,"relocated");
            if(issue)SwingIssue(history);
            else foreach(var file in SwingOutput)TakeCopy(source,file,input[file]);
            SwingExercise("saved");
            var other=new ExampleModels(sw,guard,cleanup,trace,copy,templates);
            other.swing=swing;
            try{
                other.AxisDirectory();
                foreach(var file in SwingOutput)other.TakeCopy(dir,file,artifacts[file]);
                other.SwingExercise("relocated");
                swingEvents.AddRange(other.swingEvents);
            }finally{other.CloseOwned();}
            VerifyBytes();other.VerifyBytes();
            var output=Manifest(dir,SwingOutput);
            var previous=issue?Manifest(history,SwingOriginal):new Dictionary<string,string>();
            Need(output.All(row=>row.Value==artifacts[row.Key] && row.Value==other.artifacts[row.Key]) &&
                (issue?previous[SwingTop]!=output[SwingTop] && previous[SwingFrame]==output[SwingFrame]:
                     output.All(row=>input[row.Key]==row.Value)) &&
                Job.Json(input)==Job.Json(Manifest(source,files)),"rotary source, history or output changed");
            Results.Add("rotary",new{input,previous,revision=swing.Revision,records=swingEvents,
                relocated=Manifest(copy,SwingOutput)});
            Results.Add("sha256",artifacts);
        }
    }
}

