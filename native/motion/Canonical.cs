using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;
using Map = System.Collections.Generic.Dictionary<string, object>;

namespace MechRunbook.Motion {
    // Keep Python's original numeric tokens. Reformatting doubles on .NET Framework
    // can change a digest even if the parsed quantity is almost unchanged.
    internal sealed class Canonical {
        internal sealed class Number {internal string Token; internal double Value;}
        static readonly Regex Token = new Regex(@"\G-?(0|[1-9][0-9]*)(\.[0-9]+)?([Ee][+-]?[0-9]+)?");
        readonly string text;
        int pos;
        Canonical(string json) {text=json;}
        internal static void Need(bool ok,string message){if(!ok)throw new InvalidDataException(message);}
        internal static string Json(object value){return new JavaScriptSerializer().Serialize(value);}
        internal static bool Finite(double value){return !double.IsInfinity(value) && !double.IsNaN(value);}
        void Space(){while(pos<text.Length && " \t\r\n".Contains(text[pos]))pos++;}
        bool Take(char c){Space();if(pos>=text.Length || text[pos]!=c)return false;pos++;return true;}
        string Str(){
            Need(Take('"'),"string required");
            int start=pos;
            // Only unescaped ASCII identifiers and labels occur in motion schema 1.
            while(pos<text.Length && text[pos]!='"'){
                char c=text[pos++];
                Need(c>=32 && c<=126 && c!='\\' && pos-start<=256,"unsupported string encoding or length");
            }
            string s=text.Substring(start,pos-start);
            Need(Take('"'),"unterminated string");return s;
        }
        object Value(int depth){
            Need(depth<10,"excessive nesting");
            if(Take('{')){
                var obj=new Map(StringComparer.Ordinal);
                if(!Take('}')){
                    do {
                        string k=Str();
                        Need(obj.Count<1024 && !obj.ContainsKey(k) && Take(':'),"duplicate or invalid member");
                        obj.Add(k,Value(depth+1));
                    }while(Take(','));
                    Need(Take('}'),"expected object end");
                }
                return obj;
            }
            if(Take('[')){
                var values=new List<object>();
                if(!Take(']')){
                    do {Need(values.Count<2048,"too many items");values.Add(Value(depth+1));}while(Take(','));
                    Need(Take(']'),"expected array end");
                }
                return values.ToArray();
            }
            if(pos<text.Length && text[pos]=='"')return Str();
            foreach(string word in new[]{"false","true","null"}){
                if(pos+word.Length<=text.Length && text.Substring(pos,word.Length)==word){
                    pos+=word.Length;return word=="null"?null:(object)(word=="true");
                }
            }
            Match m=Token.Match(text,pos);
            Need(m.Success && m.Length<=80,"invalid number");
            double x=double.Parse(m.Value,NumberStyles.Float,CultureInfo.InvariantCulture);
            Need(Finite(x) && (x!=0 || !Regex.IsMatch(m.Value.Split('e','E')[0],@"[1-9]")),"number out of range");
            pos+=m.Length;
            return new Number{Value=x,Token=m.Value};
        }
        static string Encode(object v){
            if(v is Map){
                var map=(Map)v;
                return "{"+string.Join(",",map.Keys.OrderBy(k=>k,StringComparer.Ordinal)
                    .Select(k=>Encode(k)+":"+Encode(map[k])))+"}";
            }
            if(v is object[])return "["+string.Join(",",((object[])v).Select(Encode))+"]";
            if(v is string)return "\""+v+"\"";
            if(v is Number)return ((Number)v).Token;
            if(v is bool)return (bool)v?"true":"false";
            return "null";
        }
        internal static Map Parse(string source,out string digest){
            Need(!string.IsNullOrWhiteSpace(source) && source.Length<=1048576,"expected a plan up to 1 MiB");
            var reader=new Canonical(source);
            var doc=reader.Value(0) as Map;reader.Space();
            Need(doc!=null && reader.pos==source.Length && doc.ContainsKey("plan_sha256"),"expected plan envelope");
            string supplied=doc["plan_sha256"] as string;
            doc.Remove("plan_sha256");
            using(var sha=SHA256.Create()){
                digest=BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(Encode(doc))))
                    .Replace("-","").ToLowerInvariant();
            }
            Need(supplied==digest,"plan_sha256 mismatch. Supply unchanged Python output.");
            return doc;
        }
    }
}
