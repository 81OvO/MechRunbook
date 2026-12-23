using System;
using System.IO;
using System.Linq;
using System.Xml;
using System.Xml.Linq;
using System.Globalization;
using System.Collections.Generic;
using System.Runtime.Serialization.Json;
using System.Text;
using System.Text.RegularExpressions;

namespace MechRunbook.Controls {
    // The public configuration is immutable after validation. No executable commands.
    public sealed class Definition {
        public string Model {get; private set;}
        public int Pin {get; private set;}
        public int Pout {get; private set;}
        public int Steps {get; private set;}
        public double Interval {get; private set;}
        public int InputCount {get{return Inputs.Length;}}
        public int OutputCount {get{return Outputs.Length;}}
        internal sealed class Port {internal int Id; internal string Name;}
        internal readonly Port[] Inputs,Outputs;
        static readonly CultureInfo Culture=CultureInfo.InvariantCulture;
        static readonly UTF8Encoding Utf8=new UTF8Encoding(false,true);

        internal static void Require(bool value,string detail) {
            if(!value)throw new InvalidDataException(detail);
        }
        static string Read(string path,int max) {
            var f=new FileInfo(path);
            Require(f.Exists && f.Length>0 && f.Length<=max && (f.Attributes & FileAttributes.ReparsePoint)==0,"Missing, linked or oversized file");
            string data=Utf8.GetString(File.ReadAllBytes(path));
            return data[0]=='\uFEFF'?data.Substring(1):data;
        }
        public static Definition Load(string configPath) {
            return Parse(Read(configPath,1<<20));
        }
        internal static Definition Parse(string json) {
            var limits=new XmlDictionaryReaderQuotas{MaxDepth=6,MaxStringContentLength=256,MaxArrayLength=512};
            using(var reader=JsonReaderWriterFactory.CreateJsonReader(Utf8.GetBytes(json),limits)) {
                return new Definition(XDocument.Load(reader).Root);
            }
        }
        static void Kind(XElement e,string type) {
            Require(e!=null && (string)e.Attribute("type")==type,"Expected "+type);
        }
        static void Fields(XElement e,params string[] names) {
            Kind(e,"object");
            Require(e.Elements().Count()==names.Length && names.All(n=>e.Elements(n).Count()==1),
                    "Unexpected, missing or duplicate field");
        }
        static string Label(XElement e) {
            Kind(e,"string");
            Require(Regex.IsMatch(e.Value,@"\A[A-Za-z][A-Za-z0-9_]{0,47}\z") &&
                   !Regex.IsMatch(e.Value,@"\A(?i:con|nul|prn|aux|com[1-9]|lpt[1-9])\z"),"Invalid name");
            return e.Value;
        }
        static int Number(XElement e,int floor) {
            Kind(e,"number");
            int n=int.Parse(e.Value,NumberStyles.None,Culture);
            Require(n>=floor,"Integer out of range");
            return n;
        }
        static Port[] Ports(XElement e) {
            Kind(e,"array");
            Require(e.Elements().Any() && e.Elements().Count()<=128,"Expected 1 to 128 ports");
            return e.Elements().Select(item=>{
                Fields(item,"id","name");
                return new Port{Id=Number(item.Element("id"),1),Name=Label(item.Element("name"))};
            }).ToArray();
        }
        Definition(XElement e) {
            Fields(e,"model","pin","pout","step_s","steps","inputs","outputs");
            Model=Label(e.Element("model"));
            Pin=Number(e.Element("pin"),1); Pout=Number(e.Element("pout"),0);
            Steps=Number(e.Element("steps"),1);
            Kind(e.Element("step_s"),"number");
            Interval=double.Parse(e.Element("step_s").Value,NumberStyles.Float,Culture);
            Require(Interval>0 && !Double.IsInfinity(Interval*Steps),"Invalid time grid");
            Inputs=Ports(e.Element("inputs")); Outputs=Ports(e.Element("outputs"));
            var all=Inputs.Concat(Outputs).ToArray();
            Require(all.Select(p=>p.Id).Distinct().Count()==all.Length &&
                    all.Select(p=>p.Name).Distinct(StringComparer.OrdinalIgnoreCase).Count()==all.Length,"Duplicate port");
        }

        // Reject unsupported forms rather than guessing list IDs or reordering ports.
        internal void ValidateDeck(string path) {
            Require(String.Equals(Path.GetFileName(path),Model+".adm",StringComparison.OrdinalIgnoreCase),"Wrong ADM name");
            Match tag=null;
            var names=new Dictionary<int,string>();
            var inLists=new Dictionary<int,int[]>();
            var outLists=new Dictionary<int,int[]>();
            const RegexOptions re=RegexOptions.IgnoreCase|RegexOptions.CultureInvariant;
            bool ended=false;
            foreach(var raw in Read(path,16<<20).Split('\n')) {
                string s=raw.Trim();
                if(s.Length==0)continue;
                if(Regex.IsMatch(s,@"^end\s*[,;]?$",re)){ended=true;break;}
                if(s.StartsWith("!",StringComparison.Ordinal)) {
                    tag=Regex.Match(s,@"^!\s*adams_view_name\s*=\s*(['""])([^'""]+)\1$",re);
                    continue;
                }
                if(Regex.IsMatch(s,@"^(VARIABLE|PINPUT|POUTPUT)\b",re)) {
                    Match decl=Regex.Match(s,@"^(VARIABLE|PINPUT|POUTPUT)\s*/\s*([1-9][0-9]*)\s*,\s*(.+)$",re);
                    Require(decl.Success,"Invalid Controls declaration");
                    int id=int.Parse(decl.Groups[2].Value,Culture);
                    string kind=decl.Groups[1].Value.ToUpperInvariant();
                    if(kind=="VARIABLE")names.Add(id,tag!=null && tag.Success?tag.Groups[2].Value:null);
                    else {
                        Match ids=Regex.Match(decl.Groups[3].Value,@"^VARIABLES\s*=\s*([0-9]+(?:\s*,\s*[0-9]+)*)$",re);
                        Require(ids.Success,"Expected a complete VARIABLES list");
                        (kind=="PINPUT"?inLists:outLists).Add(id,ids.Groups[1].Value.Split(',').Select(x=>int.Parse(x,Culture)).ToArray());
                    }
                }
                tag=null;
            }
            Require(ended,"No END in ADM");
            foreach(var p in Inputs.Concat(Outputs)) {
                Require(names.ContainsKey(p.Id) && names[p.Id]==p.Name &&
                    names.Values.Count(n=>String.Equals(n,p.Name,StringComparison.OrdinalIgnoreCase))==1,"VARIABLE name or ID mismatch");
            }
            Require(inLists.ContainsKey(Pin) && inLists[Pin].SequenceEqual(Inputs.Select(p=>p.Id)),"PINPUT mismatch");
            Require(Pout==0?outLists.Count==1:outLists.ContainsKey(Pout),"Ambiguous or missing POUTPUT");
            Require((Pout==0?outLists.Single().Value:outLists[Pout]).SequenceEqual(Outputs.Select(p=>p.Id)),"POUTPUT order mismatch");
        }
    }
}
