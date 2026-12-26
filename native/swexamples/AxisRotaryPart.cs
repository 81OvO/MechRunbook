using System;
using System.Linq;
using System.IO;
using System.Globalization;
using System.Collections.Generic;
using System.Text.RegularExpressions;
using SolidWorks.Interop.sldworks;
using D=System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Native {
    internal sealed partial class ExampleModels {
        const string SwingFrame="Anchor.SLDPRT", SwingPrior="LeverA.SLDPRT", SwingLever="LeverB.SLDPRT",
            SwingTop="Pivot.SLDASM", SwingSpec="rotary.json";
        static readonly string[] SwingOutput={SwingFrame,SwingLever,SwingTop};
        static readonly string[] SwingOriginal={SwingFrame,SwingPrior,SwingTop};
        const double RadSwing=Math.PI/180;
        sealed class SwingDesign {
            internal readonly double R,W,T,Beta,Q,First,Second;
            internal readonly string Revision;
            internal double H {get{return W*.25;}}
            internal double Pin {get{return W*.18;}}
            internal double Roller {get{return W*.1;}}
            internal double Reach {get{return R*.55;}}
            internal double B {get{return Reach+W;}}
            internal double X {get{return Reach*Math.Cos(Beta*RadSwing)-(W/2+Roller)*Math.Sin(Beta*RadSwing);}}
            internal double Y {get{return Reach*Math.Sin(Beta*RadSwing)+(W/2+Roller)*Math.Cos(Beta*RadSwing);}}
            internal double[] Anchor {get{return new[]{-W,B,H};}}
            internal double[] Corner {get{return new[]{R+W/2,W/2,0d};}}
            internal double[] Post(int sign){return new[]{X,sign*Y,Roller};}
            internal double Span(double q){
                double a=q*RadSwing, x=Corner[0]*Math.Cos(a)-Corner[1]*Math.Sin(a)+W,
                    y=Corner[0]*Math.Sin(a)+Corner[1]*Math.Cos(a)-B;
                return Math.Sqrt(x*x+y*y);
            }
            internal double Volume(string file,double t){
                if(file==SwingFrame)return (B+W)*2*B*H+Math.PI*(Pin*Pin+2*Roller*Roller)*(T+2);
                double hole=(file==SwingPrior?First:Second)/2;
                return ((R+W)*W-Math.PI*((Pin+.1)*(Pin+.1)+hole*hole))*t;
            }
            internal SwingDesign(string text){
                var d=(D)StrictJson.Parse(text);
                Func<string,double> number=k=>{
                    Need(d[k] is int || d[k] is double,"numeric parameter "+k);
                    double x=Convert.ToDouble(d[k],CultureInfo.InvariantCulture);
                    Need(Job.Finite(x),"nonfinite "+k);return x;
                };
                Revision=d["revision"] as string;
                Need(d.Count==9 && (d["schema"] is int && (int)d["schema"]==1) && Revision!=null &&
                    Regex.IsMatch(Revision,@"\A[A-Za-z][A-Za-z0-9_-]{0,39}\z"),"rotary schema or revision");
                R=number("radius_mm");W=number("width_mm");T=number("thickness_mm");
                Beta=number("half_angle_deg");Q=number("saved_deg");
                First=number("initial_bore_mm");Second=number("replacement_bore_mm");
                Need(W>=16 && W<=80 && R>=4*W && R<=8*W && T>=3 && T<=W*.6 &&
                    First>=2 && Second>=2 && Math.Max(First,Second)<=W*.6 &&
                    Beta>=15 && Beta<=55 && Math.Abs(Q)>=3 && Math.Abs(Q)<=Beta-5 &&
                    Span(Beta)<Span(Q) && Span(Q)<Span(-Beta),"outside supported rotary family");
            }
        }
        SwingDesign swing;
        readonly List<object> swingEvents=new List<object>();
        void SwingRecord(string kind,object data){
            var record=new{kind,data};
            trace("rotary",record);swingEvents.Add(record);
        }
        IDimension SwingDepth(IModelDoc2 d,double target){
            var plate=Features(d).Single(f=>f.Name=="MR_Plate");
            Healthy(plate);
            var matches=new List<IDimension>();
            int n=0;
            for(var v=plate.GetFirstDisplayDimension() as IDisplayDimension;v!=null;
                v=plate.GetNextDisplayDimension(v) as IDisplayDimension){
                Need(++n<=16,"unexpected plate dimension inventory");
                var p=(IDimension)v.GetDimension2(0);
                if(p!=null && Near(1000*p.SystemValue,target))matches.Add(p);
            }
            Need(matches.Count==1,"cannot identify a unique plate depth");
            return matches.Single();
        }
        static string SwingGlobal(double target){
            return "\"MR_Gauge\" = "+target.ToString("0.############",CultureInfo.InvariantCulture)+"mm";
        }
        void SwingMeasure(IModelDoc2 d,string file,string phase,double depth){
            Active(d);
            var body=Body(d);
            double v=((double[])body.GetMassProperties(1))[3]*1e9;
            var spans=Enumerable.Range(0,3).Select(i=>AxisSpan(body,i)).ToArray();
            var features=Features(d).Where(f=>f.Name.StartsWith("MR_",StringComparison.Ordinal) &&
                !f.Name.EndsWith("_Profile",StringComparison.Ordinal)).Select(f=>{
                    Healthy(f);return new{name=f.Name,type=f.GetTypeName2(),id=f.GetID()};
                }).ToArray();
            var q=(IEquationMgr)d.GetEquationMgr();
            bool frame=file==SwingFrame;
            Need(!q.LinkToFile && q.GetDisabledEquationCount()==0 && q.GetCount()==(frame?0:2),"equation inventory");
            var equations=Enumerable.Range(0,q.GetCount()).Select(i=>{
                double value=q.Value[i];int status=q.Status;
                Need(status==i && Job.Finite(value),"equation not solved");
                return new{index=i,expression=q.Equation[i],value,status,global=q.GlobalVariable[i]};
            }).ToArray();
            var dimension=frame?null:SwingDepth(d,depth);
            string role=AxisText(d,"MR_Role"),revision=AxisText(d,"MR_Issue");
            var row=new{phase,file,features,role,revision,equations,spans_mm=spans,volume_mm3=v,
                depth_mm=dimension==null?(double?)null:dimension.SystemValue*1000,
                dimension=dimension==null?null:dimension.FullName};
            SwingRecord("part",row);
            // The approved millimetre templates return both IEquationMgr values
            // in mm. IDimension.SystemValue is measured separately in metres.
            Need(frame || equations.All(e=>Near(e.value,depth,.00001)),"rotary gauge value or unit mismatch");
            Need(revision==swing.Revision && Near(v,swing.Volume(file,depth),.02) &&
                Near(spans[0],frame?swing.B+swing.W:swing.R+swing.W) && Near(spans[1],frame?2*swing.B:swing.W) &&
                Near(spans[2],frame?swing.H+swing.T+2:depth) && features.Length==(frame?3:2) &&
                (frame || (equations[0].global && !equations[1].global &&
                    equations[1].expression.Contains("MR_Gauge"))),"feature or linked dimension mismatch");
        }
        void SwingPart(string file){
            var d=Create(1);
            var s=swing;
            bool frame=file==SwingFrame;
            AxisProperty(d,"MR_Issue",s.Revision);
            AxisProperty(d,"MR_Role",frame?"fixed_support":file==SwingPrior?"prior_lever":"replacement_lever");
            var color=frame?new[]{.18,.29,.38}:file==SwingPrior?new[]{.88,.48,.14}:new[]{.05,.62,.66};
            d.MaterialPropertyValues=color.Concat(new[]{.35,.72,.45,.35,0,0}).ToArray();
            if(frame){
                Sketch(d,"MR_Foot",sk=>Block(sk,-s.W,s.B,-s.B,s.B),s.H);
                Sketch(d,"MR_Pivot",sk=>Circle(sk,0,0,s.Pin),s.H+s.T+2);
                Sketch(d,"MR_EndStops",sk=>{
                    Circle(sk,s.X,s.Y,s.Roller);Circle(sk,s.X,-s.Y,s.Roller);
                },s.H+s.T+2);
                Rebuild(d);SwingMeasure(d,file,"built",s.T);
            }else{
                Sketch(d,"MR_Plate",sk=>Block(sk,-s.W/2,s.R+s.W/2,-s.W/2,s.W/2),s.T);
                Sketch(d,"MR_Bores",sk=>{
                    Circle(sk,0,0,s.Pin+.1);Circle(sk,s.R,0,(file==SwingPrior?s.First:s.Second)/2);
                },0,false,true);
                Rebuild(d);
                var link=SwingDepth(d,s.T).FullName.Split('@');
                Need(link.Length>=2 && link[1]=="MR_Plate" && !link[0].Contains("\""),"plate dimension identity");
                var eq=(IEquationMgr)d.GetEquationMgr();
                string equation="\""+link[0]+"@MR_Plate\" = \"MR_Gauge\"";
                Need(eq.Add2(-1,SwingGlobal(s.T),true)==0 && eq.Add2(-1,equation,true)==1,"cannot link native gauge");
                eq.EvaluateAll();Rebuild(d);SwingMeasure(d,file,"linked",s.T);
                foreach(double t in new[]{s.T+.5,s.T}){
                    Active(d,true);
                    eq.Equation[0]=SwingGlobal(t);eq.EvaluateAll();Rebuild(d);
                    SwingMeasure(d,file,t==s.T?"restored":"trial",t);
                }
            }
            Save(d,file);Seal(file);
            SwingMeasure(Open(file),file,"reopened",s.T);
            CloseOwned();VerifyBytes();
        }
    }
}

