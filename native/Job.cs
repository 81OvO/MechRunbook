using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;
using Map = System.Collections.Generic.Dictionary<string, object>;

namespace MechRunbook.Native {
    // Intentionally small grammar for this contract: strings are decoded before key comparison.
    // Avoid JavaScriptSerializer's permissive input syntax, implicit conversions and last-key-wins.
    internal sealed class StrictJson {
        readonly string s;
        int i;
        readonly JavaScriptSerializer decoder = new JavaScriptSerializer();
        static readonly Regex Number = new Regex(@"\G-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]+)?",RegexOptions.CultureInvariant);
        StrictJson(string text) { s=text; }
        void Skip(){ while(i<s.Length && " \t\r\n".IndexOf(s[i])>=0) i++; }
        bool Take(char c){ Skip(); if(i==s.Length || s[i]!=c) return false; i++; return true; }
        void Expect(char c){ if(!Take(c)) throw new InvalidDataException("invalid JSON near "+i); }
        string Str(){
            Expect('"'); int start=i-1;
            while(i<s.Length) {
                char c=s[i++];
                if(c=='"') return decoder.Deserialize<string>(s.Substring(start,i-start));
                if(c<' ') break;
                if(c!='\\') continue;
                if(i==s.Length || "\"\\/bfnrtu".IndexOf(s[i])<0) break;
                if(s[i++]=='u') {
                    for(int h=0;h<4;h++) Job.Need(i<s.Length && Uri.IsHexDigit(s[i++]),"invalid escape");
                }
            }
            throw new InvalidDataException("invalid JSON string");
        }
        object Value(int depth,int maxItems=1024){
            Job.Need(depth<=8,"nested JSON");
            if(Take('{')){
                var result=new Map(StringComparer.Ordinal);
                if(!Take('}')){
                    do {
                        string name=Str(); Expect(':');
                        Job.Need(!result.ContainsKey(name),"duplicate field");
                        result.Add(name,Value(depth+1,name=="pitch_mm"?1440:1024));
                    } while(Take(','));
                    Expect('}');
                }
                return result;
            }
            if(Take('[')){
                var values=new List<object>();
                if(!Take(']')){
                    do {Job.Need(values.Count<maxItems,"too many items"); values.Add(Value(depth+1));} while(Take(','));
                    Expect(']');
                }
                return values.ToArray();
            }
            if(i<s.Length && s[i]=='"') return Str();
            if(i+4<=s.Length && s.Substring(i,4)=="null"){i+=4;return null;}
            var m=Number.Match(s,i);
            Job.Need(m.Success && m.Length<128,"number expected");
            i+=m.Length;
            int integer;
            if(int.TryParse(m.Value,NumberStyles.AllowLeadingSign,CultureInfo.InvariantCulture,out integer))return integer;
            double x=double.Parse(m.Value,NumberStyles.Float,CultureInfo.InvariantCulture);
            Job.Need(Job.Finite(x) && (x!=0 || !Regex.IsMatch(m.Value.Split('e','E')[0],@"[1-9]")),"number out of range");
            return x;
        }
        internal static object Parse(string text){
            var p=new StrictJson(text);object data=p.Value(0);p.Skip();
            Job.Need(p.i==text.Length,"trailing JSON");
            return data;
        }
    }

    // Uniform clockwise pitch radii starting on +Y. The pitch curve is the
    // centre locus of the specified roller. It is not the manufactured rim.
    // Keep the derivatives in radians even though t is a fraction of a span.
    internal sealed class RadialCam {
        internal readonly double[] Pitch;
        internal readonly double Roller,Center;
        internal readonly double[][] Rim;
        internal double Length,Core,Area,MomentX,MomentY;
        readonly double delta;
        internal struct Sample {
            internal double Radius,NormalX,NormalY,X,Y;
        }
        struct Segment {
            readonly double start,b,c,d,scale;
            internal Segment(double[] pitch,int i,double invStep){
                int n=pitch.Length;
                start=pitch[i];scale=invStep;
                double next=pitch[(i+1)%n],endSlope=(pitch[(i+2)%n]-start)/2;
                b=(next-pitch[(i+n-1)%n])/2;
                c=3*(next-start)-2*b-endSlope;d=b+endSlope-2*(next-start);
            }
            internal double Radius(double t){return start+t*(b+t*(c+t*d));}
            internal double Slope(double t){return (b+t*(2*c+t*3*d))*scale;}
            internal double Second(double t){return (2*c+t*6*d)*scale*scale;}
            void Include(double t,double lo,double hi,ref double min,ref double max){
                if(t>lo && t<hi){
                    double r=Radius(t);
                    min=Math.Min(min,r);max=Math.Max(max,r);
                }
            }
            // Exact radial extrema in this cubic. Avoid cancellation when
            // one root of b + 2*c*t + 3*d*t^2 is much nearer zero.
            internal void Range(double lo,double hi,out double min,out double max){
                double a=Radius(lo),z=Radius(hi);
                min=Math.Min(a,z);max=Math.Max(a,z);
                if(d==0){
                    if(c!=0)Include(-b/(2*c),lo,hi,ref min,ref max);
                    return;
                }
                double discriminant=c*c-3*b*d;
                if(discriminant<0)return;
                double q=-c-(c>=0?1:-1)*Math.Sqrt(discriminant);
                Include(q/(3*d),lo,hi,ref min,ref max);
                if(q!=0)Include(b/q,lo,hi,ref min,ref max);
            }
            // Enclose the two offset inequalities over the entire interval.
            // If the interval is too broad to decide, bisect or fail closed.
            internal bool Safe(double lo,double hi,double roller,int depth){
                double low,high;
                Range(lo,hi,out low,out high);
                double left=Slope(lo),right=Slope(hi),p=Math.Min(left,right),q=Math.Max(left,right);
                if(d!=0){
                    double vertex=-c/(3*d);
                    if(vertex>lo && vertex<hi){
                        double v=Slope(vertex);
                        p=Math.Min(p,v);q=Math.Max(q,v);
                    }
                }
                double small=p<=0 && q>=0?0:Math.Min(Math.Abs(p),Math.Abs(q));
                double large=Math.Max(Math.Abs(p),Math.Abs(q));
                double minSecond=Math.Min(Second(lo),Second(hi));
                double curvatureTop=high*high+2*large*large-Math.Min(low*minSecond,high*minSecond);
                if(low*low>roller*Math.Sqrt(high*high+large*large) &&
                    curvatureTop*roller<(1-1e-6)*Math.Pow(low*low+small*small,1.5))return true;
                if(depth==0)return false;
                double mid=(lo+hi)/2,r=Radius(mid),dr=Slope(mid),speed=Math.Sqrt(r*r+dr*dr);
                if(r*r<=roller*speed || (r*r+2*dr*dr-r*Second(mid))*roller>=(1-1e-6)*speed*speed*speed)return false;
                return Safe(lo,mid,roller,depth-1) && Safe(mid,hi,roller,depth-1);
            }
        }
        Sample Evaluate(int k,double t){
            var span=new Segment(Pitch,k,1/delta);
            double r=span.Radius(t),dr=span.Slope(t),ddr=span.Second(t);
            double speed=Math.Sqrt(r*r+dr*dr);
            Job.Need(r>Roller+1e-5 && r<Center,"cam pitch radius outside working envelope");
            double curvature=(r*r+2*dr*dr-r*ddr)/(speed*speed*speed);
            Job.Need(1-Roller*curvature>1e-6 && r*r>Roller*speed,"cam undercut or radial fold");
            double angle=(k+t)*delta,x=Math.Sin(angle),y=Math.Cos(angle);
            double nx=(r*x-dr*y)/speed,ny=(r*y+dr*x)/speed;
            return new Sample{Radius=r,NormalX=nx,NormalY=ny,X=r*x-Roller*nx,Y=r*y-Roller*ny};
        }
        internal Sample Contact(double x,double y){
            double angle=Math.Atan2(x,y);
            double index=(angle<0?angle+2*Math.PI:angle)/delta;
            int k=Math.Min((int)index,Pitch.Length-1);
            return Evaluate(k,index-k);
        }
        internal RadialCam(Map part,double halfWidth){
            Center=halfWidth;
            Roller=Job.Num(part["roller_radius_mm"],.005);
            Pitch=Job.ArrayOf(part["pitch_mm"],72,1440).Select(x=>Job.Num(x,0)).ToArray();
            Job.Need(Pitch.Max()-Pitch.Min()>1e-5,"constant pitch is not a radial cam");
            int n=Pitch.Length;
            Rim=new double[n][];
            delta=2*Math.PI/n;
            Core=Center;
            for(int i=0;i<n;i++){
                var span=new Segment(Pitch,i,1/delta);
                double low,high;
                span.Range(0,1,out low,out high);
                Job.Need(low>Roller+1e-5 && high<Center,"interpolated pitch outside working envelope");
                Job.Need(span.Safe(0,1,Roller,18),"cam undercut, fold or unresolved curvature");
                Core=Math.Min(Core,low-Roller);
            }
            var previous=new Sample();
            // Sample both ends of every cubic because curvature is one-sided
            // at the knots. This screen cannot certify the CAD spline.
            for(int i=0;i<n;i++)for(int j=0;j<=4;j++){
                var point=Evaluate(i,j*.25);
                Core=Math.Min(Core,point.Radius-Roller);
                if(j==0)Rim[i]=new[]{Center+point.X,Center+point.Y};
                else Job.Need(previous.X*point.Y-previous.Y*point.X<0,"nonmonotonic cam path");
                previous=point;
            }
            // Clockwise polygon area and first moments are nominal. The real
            // native surface is checked against the interpolation points.
            for(int i=0;i<n;i++){
                var a=Rim[i];var b=Rim[(i+1)%n];
                double dx=a[0]-b[0],dy=a[1]-b[1];
                double twice=(b[0]-Center)*(a[1]-Center)-(b[1]-Center)*(a[0]-Center);
                Length+=Math.Sqrt(dx*dx+dy*dy);
                Area+=twice/2;
                MomentX+=twice*(a[0]+b[0]+Center)/6;
                MomentY+=twice*(a[1]+b[1]+Center)/6;
            }
            Job.Need(Area>0 && Length>0,"invalid radial profile");
        }
    }

    internal sealed class Job {
        internal string Operation,Name,Driver,Unit,Source,Hash;
        internal double Width,Height,Depth,Area,X,Y;
        internal bool Disk {get;private set;}
        internal RadialCam Cam {get;private set;}
        internal double[] Steps;
        internal readonly List<double[]> Holes=new List<double[]>();
        internal readonly Dictionary<string,string> Files=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
        internal static readonly UTF8Encoding Utf8 = new UTF8Encoding(false,true);
        internal static string Json(object data){return new JavaScriptSerializer{MaxJsonLength=16777216}.Serialize(data);}
        internal static bool Finite(double n){return !(double.IsInfinity(n)||double.IsNaN(n));}
        internal static void Need(bool test,string why){if(!test)throw new InvalidDataException(why);}
        internal static Map Obj(object value,params string[] fields){
            var v=value as Map;
            Need(v!=null && v.Count==fields.Length && fields.All(v.ContainsKey),"expected fields: "+string.Join(",",fields));
            return v;
        }
        internal static object[] ArrayOf(object obj,int lo,int hi){
            var ar=obj as object[];
            Need(ar!=null && ar.Length>=lo && ar.Length<=hi,"invalid array length");
            return ar;
        }
        internal static double Num(object n,double lo=.01,double hi=10000){
            Need(n is double || n is int,"expected number");
            double x=Convert.ToDouble(n,CultureInfo.InvariantCulture);
            Need(x>=lo && x<=hi,"value outside supported range");
            return x;
        }
        internal static string Id(object v,bool file=false){
            string n=v as string;
            string pattern=file?@"\A[A-Za-z0-9][A-Za-z0-9_.-]{0,78}\.(?i:SLDASM|SLDPRT)\z":@"\A[A-Za-z][A-Za-z0-9_]{0,47}\z";
            Need(n!=null && Regex.IsMatch(n,pattern,RegexOptions.CultureInvariant) && !n.Contains("..") &&
                !Regex.IsMatch(n,@"\A(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\.|\z)",RegexOptions.IgnoreCase|RegexOptions.CultureInvariant),
                "invalid name");
            return n;
        }
        internal static Job Decode(string text,bool allowDisk=false) {
            var doc=StrictJson.Parse(text) as Map;
            Need(doc!=null && doc.ContainsKey("operation") && doc.ContainsKey("schema") && Equals(doc["schema"],1),"schema 1 expected");
            Job j=new Job { Operation=doc["operation"] as string };
            if(j.Operation=="part"){
                Obj(doc,"schema","operation","part");
                Map p=doc["part"] as Map;
                Need(p!=null,"missing part definition");
                bool radial=allowDisk && p.ContainsKey("profile") && Equals(p["profile"],"radial_cam");
                j.Disk=allowDisk && p.ContainsKey("profile") && !radial;
                if(radial){
                    Obj(p,"profile","name","width_mm","height_mm","thickness_mm","holes","pitch_mm","roller_radius_mm");
                }else if(j.Disk){
                    Obj(p,"profile","name","width_mm","height_mm","thickness_mm","holes");
                    Need(Equals(p["profile"],"disk"),"unknown part profile");
                }else Obj(p,"name","width_mm","height_mm","thickness_mm","holes");
                j.Name=Id(p["name"]);
                j.Width=Num(p["width_mm"]); j.Height=Num(p["height_mm"]); j.Depth=Num(p["thickness_mm"]);
                Need(!j.Disk || j.Width==j.Height,"expected disk diameter");
                j.Area=j.Disk?Math.PI*j.Width*j.Width/4:j.Width*j.Height; j.X=j.Area*j.Width/2; j.Y=j.Area*j.Height/2;
                if(radial){
                    Need(j.Width==j.Height,"expected square cam envelope");
                    j.Cam=new RadialCam(p,j.Width/2);
                    j.Area=j.Cam.Area;j.X=j.Cam.MomentX;j.Y=j.Cam.MomentY;
                }
                foreach(object hole in ArrayOf(p["holes"],0,256)){
                    Map h=Obj(hole,"x_mm","y_mm","diameter_mm");
                    double x=Num(h["x_mm"],0),y=Num(h["y_mm"],0),r=Num(h["diameter_mm"])/2;
                    Need(Math.Min(Math.Min(x,j.Width-x),Math.Min(y,j.Height-y))-r>1e-8,"hole intersects plate boundary");
                    if(j.Disk)Need(Math.Sqrt(Math.Pow(x-j.Width/2,2)+Math.Pow(y-j.Height/2,2))+r<j.Width/2-1e-8,
                        "hole intersects disk boundary");
                    if(radial)Need(Math.Sqrt(Math.Pow(x-j.Width/2,2)+Math.Pow(y-j.Height/2,2))+r<j.Cam.Core-1e-8,
                        "hole outside guaranteed cam core");
                    foreach(var other in j.Holes){
                        double dx=x-other[0],dy=y-other[1];
                        Need(Math.Sqrt(dx*dx+dy*dy)-r-other[2]>1e-8,"holes collide or touch");
                    }
                    j.Holes.Add(new[]{x,y,r});
                    double area=Math.PI*r*r;
                    j.Area-=area; j.X-=x*area; j.Y-=y*area;
                }
                Need(j.Area>0,"zero area");j.X/=j.Area; j.Y/=j.Area;
            } else {
                Obj(doc,"schema","operation","assembly","driver");
                Need(new[]{"inspect","drive","rebuild","interference"}.Contains(j.Operation),"unknown operation");
                Map a=Obj(doc["assembly"],"entry","files");
                j.Name=Id(a["entry"],true);
                Need(j.Name.EndsWith(".SLDASM",StringComparison.OrdinalIgnoreCase),"assembly name expected");
                foreach(var file in ArrayOf(a["files"],2,1024)){
                    Map row=Obj(file,"name","sha256");
                    string name=Id(row["name"],true),hash=row["sha256"] as string;
                    Need(!j.Files.ContainsKey(name) && (j.Files.Count==0 ? name==j.Name : name.EndsWith(".SLDPRT",StringComparison.OrdinalIgnoreCase)),
                         "one root assembly first, distinct flat parts after it");
                    Need(hash!=null && Regex.IsMatch(hash,@"\A[0-9a-f]{64}\z"),"expected lower-case SHA-256");
                    j.Files.Add(name,hash);
                }
                if(doc["driver"]!=null){
                    Need(j.Operation=="drive" || j.Operation=="interference","driver not allowed");
                    var d=Obj(doc["driver"],"name","unit","values");
                    j.Driver=Id(d["name"]); j.Unit=d["unit"] as string;
                    Need(new[]{"deg","mm","scalar"}.Contains(j.Unit),"driver unit");
                    j.Steps=ArrayOf(d["values"],1,512).Select(x=>Num(x,-1e6,1e6)).ToArray();
                }else Need(j.Operation!="drive","driver required");
            }
            return j;
        }
        internal static string Local(string raw){
            Need(!string.IsNullOrWhiteSpace(raw) && !raw.StartsWith(@"\\") && !raw.StartsWith("//"),"local path required");
            string p=Path.GetFullPath(raw);
            Need(p.Length>=3 && p[1]==':' && p.IndexOf(':',2)<0 &&
                new DriveInfo(Path.GetPathRoot(p)).DriveType==DriveType.Fixed,"fixed local disk required");
            return p;
        }
        internal static void Regular(string path,bool directory){
            var flags=File.GetAttributes(path);
            Need((flags & FileAttributes.ReparsePoint)==0 && ((flags & FileAttributes.Directory)!=0)==directory,"invalid file type");
            for(var d=Directory.GetParent(path);d!=null;d=d.Parent)
                Need(d.Exists && (d.Attributes&FileAttributes.ReparsePoint)==0,"invalid parent");
        }
        internal static string Sha(Stream stream){
            using(var sha=SHA256.Create())return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","").ToLowerInvariant();
        }
        internal static string Sha(string file){ using(var f=File.OpenRead(file))return Sha(f); }
        internal static Job Load(string raw,bool allowDisk=false){
            string path=Local(raw);
            Regular(path,false);
            Need(Path.GetFileName(path)=="job.json","expected job.json");
            using(var input=File.OpenRead(path)){
                Need(input.Length>0 && input.Length<=1048576,"job must contain 1..1048576 bytes");
                string digest=Sha(input); input.Position=0;
                string text;
                using(var reader=new StreamReader(input,Utf8,false))text=reader.ReadToEnd();
                var j=Decode(text,allowDisk);
                j.Hash=digest;
                j.Source=Path.GetDirectoryName(path);
                j.CheckModels(Path.Combine(j.Source,"model"));
                return j;
            }
        }
        internal void CheckModels(string folder){
            if(Operation=="part")return;
            Regular(folder,true);
            var names=Directory.EnumerateFileSystemEntries(folder).Take(Files.Count+1).Select(Path.GetFileName).ToArray();
            Need(names.Length==Files.Count && new HashSet<string>(names,StringComparer.Ordinal).SetEquals(Files.Keys),"model inventory mismatch");
            long total=0;
            foreach(var kv in Files){
                string path=Path.Combine(folder,kv.Key);Regular(path,false);
                using(var f=File.OpenRead(path)){
                    Need(f.Length>0 && f.Length<=1073741824L-total,"empty or oversized model set");
                    total+=f.Length;
                    Need(Sha(f)==kv.Value,"model SHA-256 mismatch: "+kv.Key);
                }
            }
        }
        internal object Brief(){
            return new {schema=1,tool="sw.validate",status="VALIDATED",operation=Operation,job_sha256=Hash,
                name=Name,model_files=Files.Count,positions=Steps==null?(Operation=="part"?0:1):Steps.Length,
                part=Operation=="part"?(object)new {holes=Holes.Count,area_mm2=Area,volume_mm3=Area*Depth,centroid_mm=new[]{X,Y,Depth/2}}:null,
                scope="contract_and_bytes",cad_started=false,cad_verified=false,engineering_release=false};
        }
    }
}
