using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;

namespace MechRunbook.Fabrication {
    public class Profile {
        public double[][] outline {get;set;}
        public double depth_mm {get;set;}
    }
    public sealed class Slot : Profile {
        public double offset_mm {get;set;}
    }
    public sealed class Piece : Profile {
        public string id {get;set;}
        public string role {get;set;}
        public double[] origin_mm {get;set;}
        public double[] z_axis {get;set;}
        public double[] x_axis {get;set;}
        public double volume_mm3 {get;set;}
        public Slot slot {get;set;}
    }
    public sealed class Plan {
        public int schema {get;set;}
        public string unit {get;set;}
        public string status {get;set;}
        public string input_sha256 {get;set;}
        public Piece[] parts {get;set;}

        internal static void Need(bool ok,string message){
            if(!ok) throw new InvalidDataException(message);
        }
        static bool Finite(double value){
            return Math.Abs(value)<=1e6;
        }
        static double Dot(double[] a,double[] b){
            return a.Zip(b,(x,y)=>x*y).Sum();
        }
        static double Area(double[][] path){
            Need(path!=null && path.Length>=3 && path.Length<=64 && path[0].Length==2 &&
                path.All(v=>(v.Length==2 || v.Length==4) && v.All(Finite)), "invalid outline");
            // Green's theorem for chord polygons plus signed circular segments.
            double area=0;
            var a=path.Last();
            foreach(var b in path){
                double x=b[0]-a[0], y=b[1]-a[1], chord=Math.Sqrt(x*x+y*y);
                Need(chord>=1e-6,"zero span");
                area+=(a[0]*b[1]-a[1]*b[0])/2;
                if(b.Length==4){
                    double u=b[2]-a[0]-x/2, v=b[3]-a[1]-y/2;
                    double h=Math.Sqrt(u*u+v*v);
                    Need(h>0 && 2*h<chord && Math.Abs(x*u+y*v)<1e-7*Math.Max(1,chord*chord),
                         "expected a minor arc bisected by its through point");
                    double radius=chord*chord/(8*h)+h/2;
                    double sweep=Math.Sign(u*y-v*x)*4*Math.Atan(2*h/chord);
                    area+=radius*radius*(sweep-Math.Sin(sweep))/2;
                }
                a=b;
            }
            return Math.Abs(area);
        }
        static void Check(Piece p){
            Need(Regex.IsMatch(p.id,@"\A[A-Za-z][A-Za-z0-9_]{0,63}\z"),"invalid member id");
            foreach(var v in new[]{p.origin_mm,p.x_axis,p.z_axis})
                Need(v!=null && v.Length==3 && v.All(Finite),"invalid placement");
            Need(Math.Abs(Dot(p.x_axis,p.z_axis))<1e-9 && Math.Abs(Dot(p.x_axis,p.x_axis)-1)<1e-9 &&
                Math.Abs(Dot(p.z_axis,p.z_axis)-1)<1e-9,"non-orthogonal placement");
            Need(p.depth_mm>0 && Finite(p.depth_mm) && p.volume_mm3>0,"invalid extrusion");
            var q=p.outline;
            double area=Area(q), volume=area*p.depth_mm;
            if(p.role=="member"){
                var s=p.slot;
                Need(s!=null && s.offset_mm>0 && s.depth_mm>0 &&
                     Math.Abs(p.depth_mm-2*s.offset_mm-s.depth_mm)<1e-7,"missing internal slot");
                var r=s.outline;
                Need(q.Length==4 && r.Length==4 && r.Concat(q).All(v=>v.Length==2 && v.All(Finite)) &&
                    q[0][0]==q[3][0] && q[1][0]==q[2][0] && q[0][0]==-q[1][0] && q[0][0]<r[0][0] &&
                    r[0][0]==r[3][0] && r[1][0]==r[2][0] && r[0][0]==-r[1][0] && r[0][0]<0 &&
                    r[0][1]==r[1][1] && r[2][1]==r[3][1] && r[0][1]<q.Min(v=>v[1]) &&
                    r[2][1]>q.Max(v=>v[1]) && Math.Abs(r[0][0]-q[0][0]-s.offset_mm)<1e-7,
                    "slot does not cross both ends");
                // Axial span is linear across x. The symmetric through slot
                // removes the central width fraction of this trapezoid.
                volume-=area*(r[1][0]/q[1][0])*s.depth_mm;
            } else {
                Need(p.slot==null && (p.role=="sheet" || (p.role=="weld" && q.Length==3)),"unknown body");
            }
            Need(Math.Abs(volume-p.volume_mm3)<=1e-7*p.volume_mm3,"profile volume mismatch "+p.id);
        }
        public static double WidthEdit(Plan before,Plan after){
            var a=before.parts.Single();
            var b=after.parts.Single();
            Need(a.role=="sheet" && b.role=="sheet" && a.id==b.id && a.depth_mm!=b.depth_mm &&
                 a.origin_mm.SequenceEqual(b.origin_mm) && a.x_axis.SequenceEqual(b.x_axis) &&
                 a.z_axis.SequenceEqual(b.z_axis) && a.outline.Length==b.outline.Length &&
                 a.outline.Zip(b.outline,(x,y)=>x.SequenceEqual(y)).All(same=>same),
                 "only a sheet width edit is permitted in place");
            return b.depth_mm;
        }
        public static Plan Read(byte[] verifiedBytes,string expectedSha256){
            Need(verifiedBytes.Length<=1048576,"plan exceeds 1 MiB");
            using(var hash=SHA256.Create()){
                string digest=BitConverter.ToString(hash.ComputeHash(verifiedBytes)).Replace("-","");
                Need(String.Equals(expectedSha256,digest,StringComparison.OrdinalIgnoreCase),"native file pin");
            }
            var p=new JavaScriptSerializer().Deserialize<Plan>(new UTF8Encoding(false,true).GetString(verifiedBytes));
            Need(p!=null && p.schema==1 && p.unit=="mm" && p.status=="PREPARED" &&
                 Regex.IsMatch(p.input_sha256,@"\A[0-9a-f]{64}\z") && p.parts!=null &&
                 p.parts.Length>=1 && p.parts.Length<=96,"unprepared native plan");
            var ids=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach(var piece in p.parts){
                Check(piece);
                Need(ids.Add(piece.id),"duplicate member");
            }
            return p;
        }
    }
}
