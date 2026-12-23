using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Numerics;
using System.Text.RegularExpressions;
using Map = System.Collections.Generic.Dictionary<string,object>;
using Number = MechRunbook.Motion.Canonical.Number;

namespace MechRunbook.Motion {
    // Exact decimal fractions for the stroke tests. Binary64 is used only for
    // geometric unit directions, COM scalars and the reported numerical rates.
    struct Ratio {
        readonly BigInteger n,d;
        Ratio(BigInteger a,BigInteger b) {n=a;d=b;}
        internal static Ratio Read(object raw) {
            string token=((Number)raw).Token;
            string[] halves=token.Split('E','e');
            int exp=halves.Length>1?int.Parse(halves[1],CultureInfo.InvariantCulture):0;
            int dot=halves[0].IndexOf('.');
            if(dot>=0)exp-=halves[0].Length-dot-1;
            Canonical.Need(exp>=-400 && exp<=400,"unsupported decimal exponent");
            BigInteger m=BigInteger.Parse(halves[0].Replace(".",""),CultureInfo.InvariantCulture);
            return new Ratio(m*BigInteger.Pow(10,Math.Max(0,exp)),BigInteger.Pow(10,Math.Max(0,-exp)));
        }
        public static implicit operator Ratio(int x){return new Ratio(x,1);}
        public static Ratio operator *(Ratio a,Ratio b){return new Ratio(a.n*b.n,a.d*b.d);}
        public static Ratio operator -(Ratio a,Ratio b){return new Ratio(a.n*b.d-b.n*a.d,a.d*b.d);}
        public static Ratio operator /(Ratio a,int b){return new Ratio(a.n,a.d*b);}
        internal Ratio Abs(){return new Ratio(BigInteger.Abs(n),d);}
        internal int Compare(Ratio b){return (n*b.d).CompareTo(b.n*d);}
    }

    public sealed class MateCall {
        public string Kind {get;private set;}
        public string Part {get;private set;}
        public string Parent {get;private set;}
        public double Parameter {get;private set;}
        public double Lower {get;private set;}
        public double Upper {get;private set;}
        readonly double[] axis;
        public double[] Axis {get{return axis==null?null:(double[])axis.Clone();}}
        internal MateCall(string kind,string part,string parent=null,double[] vector=null,
                          double number=0,double[] bounds=null) {
            Kind=kind;Part=part;Parent=parent;axis=vector;Parameter=number;
            if(bounds!=null){Lower=bounds[0];Upper=bounds[1];}
        }
    }

    internal sealed class Plan {
        internal string Digest,Base,Input,Name;
        internal double AngleTol,LengthTol;
        internal readonly List<string> Moving=new List<string>();
        internal readonly List<MateCall> Calls=new List<MateCall>();
        internal readonly Dictionary<string,double> Rates=new Dictionary<string,double>();
        readonly Dictionary<string,Ratio> exact=new Dictionary<string,Ratio>();
        internal readonly Dictionary<string,double[]> Axes=new Dictionary<string,double[]>();
        object[] mates,travel;
        int cursor,links;
        Ratio angular,length;

        static void Check(bool test,string why){Canonical.Need(test,why);}
        static void Fields(Map m,params string[] keys){
            Check(m!=null && m.Count==keys.Length && keys.All(m.ContainsKey),"expected fields "+string.Join(",",keys));
        }
        static double Num(object raw){
            var number=raw as Number;Check(number!=null,"expected number");return number.Value;
        }
        static string Id(object v) {
            string id=v as string;
            Check(id!=null && Regex.IsMatch(id,@"\A[A-Za-z][A-Za-z0-9_]{0,47}\z") &&
                !Regex.IsMatch(id,@"\A(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])\z",
                RegexOptions.IgnoreCase|RegexOptions.CultureInvariant),"unsafe component identifier");
            return id;
        }
        static object[] ArrayOf(object v,int lo,int hi){
            object[] a=v as object[];Check(a!=null&&a.Length>=lo&&a.Length<=hi,"invalid array size");return a;
        }
        static object[] Bounds(object v){
            var a=ArrayOf(v,2,2);
            Check(Num(a[0])<=0 && Num(a[1])>=0 && Num(a[0])<Num(a[1]),"limits must include zero and allow travel");
            return a;
        }
        static double Dot(double[] a,double[] b){return a.Zip(b,(x,y)=>x*y).Sum();}
        static bool Same(object left,object right){
            if(left is Number && right is Number)return ((Number)left).Token==((Number)right).Token;
            if(left is object[] && right is object[]){
                var a=(object[])left;var b=(object[])right;
                return a.Length==b.Length && a.Zip(b,Same).All(x=>x);
            }
            return Equals(left,right);
        }
        void Mate(string kind,string part,string parent=null,string key=null,object value=null){
            Check(cursor<mates.Length,"incomplete mate list");
            var raw=mates[cursor++] as Map;
            var expected=new Map{{"kind",kind},{"part",part}};
            if(parent!=null)expected.Add("parent",parent);
            if(key!=null)expected.Add(key,value);
            Fields(raw,expected.Keys.ToArray());
            Check(expected.All(kv=>Same(raw[kv.Key],kv.Value)),"unexpected mate or order for "+part);
        }
        void Add(Map p,Map rates,Map byId){
            string id=Id(p["id"]),kind=(string)p["kind"];
            bool input=id==Input,slide=kind=="prismatic";
            string parent=input?null:Id(p["parent"]);
            if(kind=="rigid"){
                Check(!input,"rigid input");Fields(p,"kind","id","parent");
                Mate(kind,id,parent);Calls.Add(new MateCall("lock",id,parent));return;
            }
            Check(kind=="revolute" || slide,"unsupported joint");
            if(input){Check(!slide,"input must rotate");Fields(p,"kind","id","axis");}
            else {
                Check(byId[parent] is Map && (string)((Map)byId[parent])["kind"]=="revolute",
                    "transmission parent must rotate");
                if(slide)Fields(p,"kind","id","axis","parent","pitch_mm_per_rev","limits_mm");
                else Fields(p,"kind","id","axis","parent","ratio");
            }
            var axis=ArrayOf(p["axis"],3,3).Select(Num).ToArray();
            Check(Math.Abs(Math.Sqrt(Dot(axis,axis))-1)<=1e-9,"world axis must be unit length");
            Axes.Add(id,axis);
            Mate(kind,id,Base,"axis",p["axis"]);
            Calls.Add(new MateCall("concentric",id,Base,axis));
            Calls.Add(new MateCall(slide?"parallel":"coincident",id,Base,axis));
            double rate=1;
            Ratio precise=1;
            if(input){
                Mate("limit_angle",id,Base,"limits_deg",travel);
                Calls.Add(new MateCall("limit_angle",id,Base,axis,0,travel.Select(Num).ToArray()));
            }else{
                string field=slide?"pitch_mm_per_rev":"ratio",coupling=slide?"rack_pinion":"gear";
                double value=Num(p[field]);Check(value!=0,"zero transmission");
                rate=Rates[parent]*value/(slide?360:1);
                precise=exact[parent]*Ratio.Read(p[field])/(slide?360:1);
                Mate(coupling,id,parent,field,p[field]);
                Calls.Add(new MateCall(coupling,id,parent,axis,value));links++;
                if(slide){
                    Check(Math.Abs(Dot(axis,Axes[parent]))<=1e-9,"rack must be normal to pinion axis");
                    var bounds=Bounds(p["limits_mm"]);
                    Mate("limit_distance",id,Base,"limits_mm",bounds);
                    foreach(object t in travel){
                        var x=precise*Ratio.Read(t);
                        Check(x.Compare(Ratio.Read(bounds[0]))>=0 && x.Compare(Ratio.Read(bounds[1]))<=0,
                              "rack stroke exceeds limits");
                    }
                    Calls.Add(new MateCall("limit_distance",id,Base,axis,0,bounds.Select(Num).ToArray()));
                }
            }
            var low=Ratio.Read(travel[0]).Abs();var high=Ratio.Read(travel[1]).Abs();
            var span=low.Compare(high)>0?low:high;
            Check((precise.Abs()*span).Compare((slide?length:angular)*2)>0,"motion smaller than resolution");
            Check(rate!=0 && Canonical.Finite(rate) && Math.Abs(Num(rates[id])/rate-1)<=1e-12,"rate mismatch");
            foreach(object t in travel){
                double x=rate*Num(t);Check(Canonical.Finite(x) && (x!=0 || Num(t)==0),"invalid excursion");
            }
            Rates.Add(id,rate);exact.Add(id,precise);
        }
        void Load(Map doc){
            Fields(doc,"schema","name","mode","base","input","travel_deg","angle_tol_deg","length_tol_mm",
                "parts","tool","operation","status","native_status","motion_verified","engineering_release",
                "rates","mates","design_dof");
            Check(Equals(doc["mode"],"movable"),"only movable plans supported. Fixed snapshots are rejected.");
            Check(((Number)doc["schema"]).Token=="1" && ((Number)doc["design_dof"]).Token=="1" &&
                Equals(doc["tool"],"sw motion-plan") && Equals(doc["operation"],"motion-plan") &&
                Equals(doc["status"],"PLANNED") && Equals(doc["native_status"],"NOT_RUN") &&
                Equals(doc["motion_verified"],false) && Equals(doc["engineering_release"],false),
                "expected an unverified single-input motion plan");
            Name=Id(doc["name"]);Base=Id(doc["base"]);Input=Id(doc["input"]);
            Check(!Name.EndsWith("_snapshot",StringComparison.OrdinalIgnoreCase),"snapshot name reserved");
            travel=Bounds(doc["travel_deg"]);AngleTol=Num(doc["angle_tol_deg"]);LengthTol=Num(doc["length_tol_mm"]);
            Check(AngleTol>0 && LengthTol>0,"invalid tolerances");
            angular=Ratio.Read(doc["angle_tol_deg"]);length=Ratio.Read(doc["length_tol_mm"]);
            var rates=doc["rates"] as Map;Check(rates!=null,"expected rates");
            mates=ArrayOf(doc["mates"],3,769);
            Mate("fixed",Base);Calls.Add(new MateCall("fix",Base));
            Map nodes=new Map();
            var children=new Dictionary<string,List<string>>();
            var ids=new HashSet<string>(StringComparer.OrdinalIgnoreCase){Base};
            foreach(object raw in ArrayOf(doc["parts"],1,256)){
                Map p=raw as Map;Check(p!=null,"missing component");string id=Id(p["id"]);
                Check(ids.Add(id),"repeated component or ground");
                nodes.Add(id,p);Moving.Add(id);Calls.Add(new MateCall("float",id));
                if(id!=Input){
                    string parent=Id(p["parent"]);
                    if(!children.ContainsKey(parent))children.Add(parent,new List<string>());
                    children[parent].Add(id);
                }
            }
            Check(nodes.ContainsKey(Input),"missing input");
            var queue=new Queue<string>();queue.Enqueue(Input);int seen=0;
            if(children.ContainsKey(Base))foreach(var child in children[Base]){
                Check((string)((Map)nodes[child])["kind"]=="rigid","only rigid attachments to base");
                queue.Enqueue(child);
            }
            while(queue.Count!=0){
                string id=queue.Dequeue();seen++;
                Add((Map)nodes[id],rates,nodes);
                if(children.ContainsKey(id))foreach(var child in children[id])queue.Enqueue(child);
            }
            Check(seen==nodes.Count && cursor==mates.Length && rates.Count==Rates.Count && Rates.Count-links==1,
                "cyclic, disconnected or redundant plan");
        }
        internal static Plan Read(string json){
            var p=new Plan();p.Load(Canonical.Parse(json,out p.Digest));return p;
        }
        internal string Simulate(){
            var positions=new List<object>();
            foreach(double deg in new[]{0,Num(travel[0]),Num(travel[1]),0}){
                var values=Rates.ToDictionary(row=>row.Key,row=>deg*row.Value);
                positions.Add(new{input_deg=deg,relative_coordinates=values});
            }
            return Canonical.Json(new{schema=1,tool="sw.mate-preview",status="SIMULATED",name=Name,
                plan_sha256=Digest,design_dof=Rates.Count-links,rates=Rates,commands=Calls,samples=positions,
                scope="constraint recipe and algebraic endpoints only",cad_started=false,native_status="NOT_RUN",
                geometry_verified=false,motion_verified=false,engineering_release=false});
        }
    }
}
