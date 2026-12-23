using System;
using System.Linq;
using System.Collections.Generic;

namespace MechRunbook.Native {
    internal static class Geometry {
        const double Linear=1e-5,Angular=1e-6;
        static double Dot(double[] a,double[] b){double s=0;for(int i=0;i<a.Length;i++)s+=a[i]*b[i];return s;}
        static double[] Cross(double[] a,double[] b){
            return new[]{a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]};
        }
        static double Norm(double[] a){return Math.Sqrt(Dot(a,a));}
        static double[] Delta(double[] a,double[] b){return a.Zip(b,(x,y)=>x-y).ToArray();}
        static double[] UnitVector(double[] a){double n=Norm(a);return a.Select(x=>x/n).ToArray();}
        internal static void Unit(double[] v){Job.Need(v.Length==3 && Math.Abs(Norm(v)-1)<=1e-8,"unit direction required");}
        internal static void Rigid(double[] m){
            var x=m.Take(3).ToArray();var y=m.Skip(3).Take(3).ToArray();var z=m.Skip(6).ToArray();
            Unit(x);Unit(y);Unit(z);
            Job.Need(new[]{x,y,z}.All(v=>Math.Abs(Dot(v,v)-1)<=1e-8) &&
                Math.Abs(Dot(x,y))<=1e-8 && Math.Abs(Dot(y,z))<=1e-8 && Math.Abs(Dot(x,z))<=1e-8 &&
                Math.Abs(Dot(Cross(x,y),z)-1)<=1e-8,"right-handed rotation required");
        }
        static double[] World(Instance p,double[] x,bool point){
            return Enumerable.Range(0,3).Select(i=>(point?p.Origin[i]:0)+
                x[0]*p.Rotation[i]+x[1]*p.Rotation[i+3]+x[2]*p.Rotation[i+6]).ToArray();
        }
        internal static List<Face> PlateFaces(string id,string file,Job part){
            var faces=new List<Face>();
            var dims=new[]{part.Width,part.Height,part.Depth};
            if(part.Disk){
                double r=part.Width/2;
                faces.Add(new Face{Instance=id,File=file,Key="outer",Surface="cylinder",Point=new[]{r,r,0},
                    Direction=new double[]{0,0,1},Radius=r,Area=2*Math.PI*r*part.Depth});
            }
            for(int j=part.Disk?2:0;j<3;j++)foreach(int sign in new[]{-1,1}){
                double[] n=new double[3],point=new double[3];n[j]=sign;
                if(sign>0)point[j]=dims[j];
                faces.Add(new Face{Instance=id,File=file,Key="plane"+j+"_"+sign,Surface="plane",Direction=n,Point=point,
                    Area=j==2?part.Area:dims[1-j]*part.Depth});
            }
            for(int i=0;i<part.Holes.Count;i++){
                var h=part.Holes[i];
                faces.Add(new Face{Instance=id,File=file,Key="bore"+i,Surface="cylinder",Point=new[]{h[0],h[1],0},
                    Direction=new double[]{0,0,1},Radius=h[2],Area=2*Math.PI*h[2]*part.Depth});
            }
            return faces;
        }
        static bool Match(SurfaceRef s,Face f){
            if(s.Instance!=f.Instance || s.Surface!=f.Surface || !f.Area.HasValue ||
                !(f.Area.Value>0) || !Job.Finite(f.Area.Value))return false;
            if(s.Area.HasValue && Math.Abs(s.Area.Value-f.Area.Value)>Math.Max(Linear,Math.Max(s.Area.Value,f.Area.Value)*1e-7))return false;
            Unit(f.Direction);
            if(Norm(Cross(s.Direction,f.Direction))>Angular)return false;
            double[] d=Delta(s.Point,f.Point);
            if(s.Surface=="plane")return Norm(Delta(s.Direction,f.Direction))<=Angular && Math.Abs(Dot(s.Direction,d))<=Linear;
            return f.Radius>0 && Math.Abs(s.Radius-f.Radius)<=Linear && Norm(Cross(d,s.Direction))<=Linear;
        }
        internal static Face Resolve(SurfaceRef s,string file,IEnumerable<Face> candidates){
            var hits=candidates.Where(f=>f.File==file && Match(s,f)).Take(2).ToArray();
            Job.Need(hits.Length==1,"expected exactly one "+s.Surface+" on "+s.Instance+", got "+hits.Length);
            Job.Need(!string.IsNullOrWhiteSpace(hits[0].Key),"missing face identity");
            return hits[0];
        }
        // Differential kinematics at the requested pose. Twist is (translation of world
        // origin, angular velocity). At world point p the normal speed is v.n + w.(p x n).
        // Each row is orthogonalized twice to avoid counting dependent joint directions.
        sealed class Rank {
            readonly List<double[]> basis=new List<double[]>();
            readonly List<string> moving;
            public int Count {get{return basis.Count;}}
            public Rank(Recipe r){moving=r.Parts.Select(p=>p.Id).Where(id=>id!=r.Base).ToList();}
            public void Row(Step s,double[] n,double[] p=null,double factor=-1){
                var row=new double[6*moving.Count];
                double[] rot=p==null?n:Cross(p,n);
                foreach(var side in new[]{s.A,s.B}){
                    int col=moving.IndexOf(side.Instance)*6;
                    if(col<0)continue;
                    double sign=side==s.A?1:factor;
                    for(int k=0;k<3;k++){
                        if(p!=null)row[col+k]=sign*n[k];
                        row[col+3+k]=sign*rot[k];
                    }
                }
                if(!(Norm(row)>0))return;
                row=UnitVector(row);
                for(int pass=0;pass<2;pass++)foreach(var b in basis){
                    double scale=Dot(row,b);
                    for(int k=0;k<row.Length;k++)row[k]-=scale*b[k];
                }
                if(Norm(row)>1e-9)basis.Add(UnitVector(row));
            }
        }
        internal static int CheckDesign(Recipe r){
            var bodies=r.Parts.ToDictionary(p=>p.Id);
            var reached=new HashSet<string>{r.Base};
            var rank=new Rank(r);
            var travel=new List<Tuple<Step,double[],double[]>>();
            foreach(Step s in r.Steps){
                var a=bodies[s.A.Instance];var b=bodies[s.B.Instance];
                var p=World(a,s.A.Point,true);var q=World(b,s.B.Point,true);
                var n=UnitVector(World(a,s.A.Direction,false));var m=UnitVector(World(b,s.B.Direction,false));
                var d=Delta(p,q);
                Job.Need(Norm(Cross(n,m))<=Angular,"axes or normals disagree at "+s.Id);
                if(s.A.Surface=="plane"){
                    Job.Need((Dot(n,m)<0)==(s.Alignment==1),"plane alignment disagrees at "+s.Id);
                    if(s.Kind!="parallel")Job.Need(Math.Abs(Math.Abs(Dot(n,d))-s.Distance)<=Linear,"seat mismatch at "+s.Id);
                }else if(s.Kind=="concentric")Job.Need(Norm(Cross(n,d))<=Linear,"offset axes at "+s.Id);
                else Job.Need(Norm(Cross(n,d))>Linear,"distinct gear axes required");
                double[] u=UnitVector(Cross(n,Math.Abs(n[0])<0.8?new double[]{1,0,0}:new double[]{0,1,0}));
                double[] v=Cross(n,u);
                int old=rank.Count;
                if(s.Kind=="gear"){
                    Job.Need(a.Id!=r.Base&&b.Id!=r.Base,"gear requires two moving shafts");
                    // Nominal ratio only. Physical direction must be measured at the client.
                    rank.Row(s,n,null,(s.Reverse?-1:1)*s.Denominator/s.Numerator);
                }else{
                    rank.Row(s,u);rank.Row(s,v);
                    if(s.Kind=="concentric"){rank.Row(s,u,p);rank.Row(s,v,p);}
                    if(s.Kind=="coincident"||s.Kind=="distance")rank.Row(s,n,p);
                    if(s.Kind=="limit_distance")travel.Add(Tuple.Create(s,n,p));
                }
                Job.Need(rank.Count>old||s.Kind=="limit_distance","redundant or singular mate: "+s.Id);
            }
            foreach(var limit in travel){
                int old=rank.Count;rank.Row(limit.Item1,limit.Item2,limit.Item3);
                Job.Need(rank.Count>old,"travel is locked or already limited: "+limit.Item1.Id);
            }
            for(int j=0;j<bodies.Count;j++)foreach(var s in r.Steps){
                if(s.Kind=="gear")continue;
                if(reached.Contains(s.A.Instance))reached.Add(s.B.Instance);
                if(reached.Contains(s.B.Instance))reached.Add(s.A.Instance);
            }
            Job.Need(reached.Count==bodies.Count,"component disconnected from ground");
            int mobility=6*(bodies.Count-1)-rank.Count+travel.Count;
            Job.Need(mobility>0,"no instantaneous mobility");
            return mobility;
        }
    }
}
