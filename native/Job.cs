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
        object Value(int depth){
            Job.Need(depth<=8,"nested JSON");
            if(Take('{')){
                var result=new Map(StringComparer.Ordinal);
                if(!Take('}')){
                    do {
                        string name=Str(); Expect(':');
                        Job.Need(!result.ContainsKey(name),"duplicate field");
                        result.Add(name,Value(depth+1));
                    } while(Take(','));
                    Expect('}');
                }
                return result;
            }
            if(Take('[')){
                var values=new List<object>();
                if(!Take(']')){
                    do {Job.Need(values.Count<1024,"too many items"); values.Add(Value(depth+1));} while(Take(','));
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

    internal sealed class Job {
        internal string Operation,Name,Driver,Unit,Source,Hash;
        internal double Width,Height,Depth,Area,X,Y;
        internal bool Disk {get;private set;}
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
                j.Disk=allowDisk && p.ContainsKey("profile");
                if(j.Disk){
                    Obj(p,"profile","name","width_mm","height_mm","thickness_mm","holes");
                    Need(Equals(p["profile"],"disk"),"unknown part profile");
                }else Obj(p,"name","width_mm","height_mm","thickness_mm","holes");
                j.Name=Id(p["name"]);
                j.Width=Num(p["width_mm"]); j.Height=Num(p["height_mm"]); j.Depth=Num(p["thickness_mm"]);
                Need(!j.Disk || j.Width==j.Height,"expected disk diameter");
                j.Area=j.Disk?Math.PI*j.Width*j.Width/4:j.Width*j.Height; j.X=j.Area*j.Width/2; j.Y=j.Area*j.Height/2;
                foreach(object hole in ArrayOf(p["holes"],0,256)){
                    Map h=Obj(hole,"x_mm","y_mm","diameter_mm");
                    double x=Num(h["x_mm"],0),y=Num(h["y_mm"],0),r=Num(h["diameter_mm"])/2;
                    Need(Math.Min(Math.Min(x,j.Width-x),Math.Min(y,j.Height-y))-r>1e-8,"hole intersects plate boundary");
                    if(j.Disk)Need(Math.Sqrt(Math.Pow(x-j.Width/2,2)+Math.Pow(y-j.Height/2,2))+r<j.Width/2-1e-8,
                        "hole intersects disk boundary");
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
