using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using D=System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Live {
    // Copy keys name a unique, measured part-local surface within EXACT input
    // bytes. Native persist references remain opaque, current-document handles.
    internal static class CadFaceKey {
        static bool Finite(double v){ return !Double.IsNaN(v) && !Double.IsInfinity(v); }
        static string Number(double v,int digits) {
            CadInput.Check(Finite(v),"Invalid face measurement");
            double rounded=Math.Round(v,digits,MidpointRounding.AwayFromZero);
            return rounded==0?"0":rounded.ToString("R",CultureInfo.InvariantCulture);
        }
        static string Length(double v){return Number(v,6);}
        internal static string Copy(string file,string configuration,string assembly,object assemblyHash,object partHash,
                                    D row,int edges,int loops) {
            CadInput.Check(CadInput.Digest(assemblyHash) && CadInput.Digest(partHash),"Missing face input digest");
            string kind=(string)row["surface"];
            var d=(double[])row["direction"];
            var p=(double[])row["point_mm"];
            double area=(double)row["area_mm2"];
            CadInput.Check((kind=="plane" || kind=="cylinder") && p!=null && d!=null && p.Length==3 && d.Length==3 &&
                p.All(Finite) && d.All(Finite) && area>0 && edges>=0 && loops>=0,"Invalid face descriptor");
            double norm=Math.Sqrt(d.Sum(x=>x*x));
            CadInput.Check(Math.Abs(norm-1)<=1e-7,"Invalid face unit vector");
            var axis=d.Select(x=>x/norm).ToArray();
            if(kind=="cylinder") {
                // A line has no preferred direction. Choose the first nonzero
                // quantized coordinate so that reversing the axis is harmless.
                int first=Array.FindIndex(axis,x=>Number(x,10)!="0");
                if(axis[first]<0)axis=axis.Select(x=>-x).ToArray();
            }
            double projection=axis.Zip(p,(a,b)=>a*b).Sum();
            var fields=new List<string>{"copy-face-v2",assembly,(string)assemblyHash,file,(string)partHash,configuration,
                kind,Number(area,6),edges.ToString(CultureInfo.InvariantCulture),loops.ToString(CultureInfo.InvariantCulture)};
            fields.AddRange(axis.Select(x=>Number(x,10)));
            if(kind=="plane") {
                // Preserve oriented normal; do not depend on a UV origin.
                fields.Add(Length(projection));
            } else {
                double radius=(double)row["radius_mm"];
                CadInput.Check(radius>0,"Invalid cylinder radius");
                fields.Add(Length(radius));
                // Closest point on the axis to the part origin.
                fields.AddRange(p.Zip(axis,(point,a)=>Length(point-projection*a)));
            }
            return CadInput.Sha(String.Join("\n",fields));
        }
        internal static void Insert(Dictionary<string,byte[]> table,string key,byte[] native) {
            CadInput.Check(native!=null && native.Length>0,"Missing native face reference");
            CadInput.Check(!table.ContainsKey(key),"Ambiguous face in part catalog. No ordinal fallback.");
            table.Add(key,native);
        }
    }
}
