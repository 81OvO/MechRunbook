using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using MechRunbook.Motion;
using Number = MechRunbook.Motion.Canonical.Number;
using Map = System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Linkage {
    public sealed class Step {
        public string Joint {get; private set;}
        public string Kind {get; private set;}
        public string First {get; private set;}
        public string Second {get; private set;}
        public double FirstXmm {get; private set;}
        public double SecondXmm {get; private set;}
        internal Step(string j,string kind,string first,string second,double x,double y){
            Joint=j;Kind=kind;First=first;Second=second;FirstXmm=x;SecondXmm=y;
        }
    }
    internal sealed class Plan {
        internal string Name,Mechanism,Digest;
        internal double Crank,Rod,Rocker,Ground,LengthTol,AngleTol,Scale;
        internal bool Slider {get{return Mechanism=="slider_crank";}}
        internal string Output {get{return Slider?"Slider":"Rocker";}}
        internal string[] Parts {get{return new[]{"Base","Crank","Rod",Output};}}
        internal readonly List<Step> Steps=new List<Step>();
        internal const double Rad=Math.PI/180;
        static void Need(bool ok,string why){Canonical.Need(ok,why);}
        static void Fields(Map obj,params string[] keys){
            Need(obj!=null && obj.Count==keys.Length && keys.All(obj.ContainsKey),"expected "+string.Join(",",keys));
        }
        static double Num(object v){
            var n=v as Number;Need(n!=null,"numeric dimension expected");return n.Value;
        }
        static bool One(object v){return v is Number && ((Number)v).Token=="1";}
        static void Vector(object value,params double[] expected) {
            var v=value as object[];
            Need(v!=null && v.Length==expected.Length && v.Select(Num).SequenceEqual(expected),
                "joint geometry or world axis differs from design");
        }
        void Joint(object raw,string joint,string first,string second,double x,double y) {
            var m=raw as Map;
            Fields(m,"name","kind","first","second","first_mm","second_mm","axis");
            bool guide=joint=="Guide";
            Need(Equals(m["name"],joint) && Equals(m["kind"],guide?"prismatic":"revolute")
                && Equals(m["first"],first) && Equals(m["second"],second),"expected joint "+joint);
            Vector(m["first_mm"],x,0);Vector(m["second_mm"],y,0);
            Vector(m["axis"],guide?1:0,0,guide?0:1);
            Steps.Add(new Step(joint,"concentric",first,second,x,y));
            // B closes a loop whose axial placement is already defined.
            if(joint!="B")Steps.Add(new Step(joint,guide?"parallel":"coincident",first,second,x,y));
        }
        internal static Plan Read(string json){
            var p=new Plan();var doc=Canonical.Parse(json,out p.Digest);
            Fields(doc,"schema","tool","operation","status","mode","name","mechanism","dimensions_mm",
                "angle_tol_deg","length_tol_mm","design_dof","joints","native_status","motion_verified","engineering_release");
            Need(One(doc["schema"]) && One(doc["design_dof"]) && Equals(doc["mode"],"movable") &&
                Equals(doc["tool"],"sw linkage-plan") && Equals(doc["operation"],"linkage-plan") &&
                Equals(doc["status"],"PLANNED") && Equals(doc["native_status"],"NOT_RUN") &&
                Equals(doc["motion_verified"],false) && Equals(doc["engineering_release"],false),
                "expected unverified, movable single-DOF linkage plan");
            p.Name=doc["name"] as string;
            Need(p.Name!=null && Regex.IsMatch(p.Name,@"\A[A-Za-z][A-Za-z0-9_]{0,47}\z") &&
                !Regex.IsMatch(p.Name,@"(?:\A(CON|AUX|NUL|PRN|COM[1-9]|LPT[1-9])|_snapshot)\z",
                    RegexOptions.CultureInvariant|RegexOptions.IgnoreCase),"invalid name");
            p.Mechanism=doc["mechanism"] as string;
            Need(p.Slider || p.Mechanism=="four_bar","unsupported mechanism");
            var dim=doc["dimensions_mm"] as Map;
            if(p.Slider)Fields(dim,"crank","rod");
            else Fields(dim,"crank","ground","coupler","rocker");
            var lengths=dim.Values.Select(Num).ToArray();
            p.Scale=lengths.Max();double guard=p.Scale*1e-9;
            Need(lengths.Min()>=1e-6 && p.Scale<=1e9 && lengths.Min()>guard,"outside numerical domain");
            p.AngleTol=Num(doc["angle_tol_deg"]);p.LengthTol=Num(doc["length_tol_mm"]);
            p.Crank=Num(dim["crank"]);p.Rod=Num(dim[p.Slider?"rod":"coupler"]);
            Need(p.AngleTol>0 && p.AngleTol<90 && p.LengthTol>0 && p.LengthTol<p.Crank,
                "tolerances cannot resolve crank motion");
            if(p.Slider)Need(p.Rod-p.Crank>guard,"slider crank reaches toggle");
            else {
                p.Ground=Num(dim["ground"]);p.Rocker=Num(dim["rocker"]);
                Need(Math.Min(p.Ground-p.Crank-Math.Abs(p.Rod-p.Rocker),
                    p.Rod+p.Rocker-p.Ground-p.Crank)>guard,"four bar cannot maintain strict upper branch");
            }
            var j=doc["joints"] as object[];
            Need(j!=null && j.Length==5,"expected one ground and four joints");
            var anchor=j[0] as Map;Fields(anchor,"name","kind","part");
            Need(Equals(anchor["name"],"Ground") && Equals(anchor["part"],"Base") &&
                Equals(anchor["kind"],"fixed"),"fix base only");
            p.Joint(j[1],"O","Base","Crank",0,0);
            p.Joint(j[2],"A","Crank","Rod",p.Crank,0);
            p.Joint(j[4],p.Slider?"Guide":"D","Base",p.Output,p.Ground,0);
            p.Joint(j[3],"B","Rod",p.Output,p.Rod,p.Rocker);
            return p;
        }
        // Solve the design analytically, without touching any CAD object.
        internal Dictionary<string,double[]> Poses(double phase,out double error){
            double theta=(phase%360)*Rad;
            double ax=Crank*Math.Cos(theta),ay=Crank*Math.Sin(theta);
            double bx,by,phi;
            if(Slider){
                bx=ax+Math.Sqrt((Rod-ay)*(Rod+ay));by=0;phi=0;
                Need(bx>ax,"lost right slider branch");
            }else{
                double dx=Ground-ax,dy=-ay,s=Math.Sqrt(dx*dx+dy*dy);
                double along=((Rod-Rocker)*(Rod+Rocker)+s*s)/(2*s);
                double height=Math.Sqrt((Rod-along)*(Rod+along));
                bx=ax+(along*dx-height*dy)/s;
                by=ay+(along*dy+height*dx)/s;
                phi=Math.Atan2(by,bx-Ground);
                Need(by>0 && phi>0 && phi<Math.PI,"lost upper branch");
            }
            double beta=Math.Atan2(by-ay,bx-ax);
            double ex=ax+Rod*Math.Cos(beta)-bx,ey=ay+Rod*Math.Sin(beta)-by;
            error=Math.Sqrt(ex*ex+ey*ey);
            if(!Slider){
                ex=Ground+Rocker*Math.Cos(phi)-bx;ey=Rocker*Math.Sin(phi)-by;
                error=Math.Max(error,Math.Sqrt(ex*ex+ey*ey));
            }
            Need(error<=Math.Min(LengthTol,Scale*1e-10),"closure residual exceeds tolerance");
            return new Dictionary<string,double[]>{
                {"Base",new[]{0.0,0.0,0.0}},{"Crank",new[]{0.0,0.0,phase}},
                {"Rod",new[]{ax,ay,beta/Rad}},{Output,new[]{Slider?bx:Ground,0.0,phi/Rad}}
            };
        }
        internal string Simulate(bool full){
            var samples=new List<object>();double worst=0;
            for(int q=0;q<=360;q++){
                double error;var poses=Poses(q,out error);
                worst=Math.Max(worst,error);
                if(full || q%45==0)samples.Add(new {phase_deg=q,bodies=poses,residual_mm=error});
            }
            return Canonical.Json(new{schema=1,tool="sw.linkage-preview",status="SIMULATED",mechanism=Mechanism,
                name=Name,plan_sha256=Digest,design_dof=3*(Parts.Length-1)-2*4,
                fixed_part="Base",floating=Parts.Skip(1).ToArray(),commands=Steps,
                branch=Slider?"right":"upper",samples,checked_positions=361,maximum_closure_mm=worst,
                scope="planar design and algebraic positions only",native_status="NOT_RUN",
                cad_started=false,motion_verified=false,client_drag_verified=false,engineering_release=false});
        }
    }
}
