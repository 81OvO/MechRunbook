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
        internal static List<Face> PlateFaces(string id,string file,Job part,bool includeLines){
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
            // Four finite straight edges per axis. Through holes and disks have no
            // additional straight edge (a cylinder seam is not a rack reference).
            if(includeLines && !part.Disk)for(int j=0;j<3;j++)for(int side=0;side<4;side++){
                int k=(j+1)%3,l=(j+2)%3;
                var point=new double[3];var n=new double[3];n[j]=1;
                if((side&1)!=0)point[k]=dims[k];
                if((side&2)!=0)point[l]=dims[l];
                faces.Add(new Face{Instance=id,File=file,Key="line"+j+"_"+side,Surface="line",
                    Point=point,Direction=n,Length=dims[j]});
            }
            return faces;
        }
        internal static double[] EndPoint(SurfaceRef edge){
            return edge.Point.Zip(edge.Direction,(p,d)=>p+d*edge.Length).ToArray();
        }
        static bool Match(SurfaceRef s,Face f){
            if(s.Instance!=f.Instance || s.Surface!=f.Surface)return false;
            Unit(f.Direction);
            if(Norm(Cross(s.Direction,f.Direction))>Angular)return false;
            if(s.Surface=="line"){
                if(!(f.Length>0) || !Job.Finite(f.Length) || Math.Abs(s.Length-f.Length)>Linear)return false;
                var end=EndPoint(s);var other=EndPoint(f);
                return (Norm(Delta(s.Point,f.Point))<=Linear && Norm(Delta(end,other))<=Linear) ||
                    (Norm(Delta(s.Point,other))<=Linear && Norm(Delta(end,f.Point))<=Linear);
            }
            if(!f.Area.HasValue ||
                !(f.Area.Value>0) || !Job.Finite(f.Area.Value))return false;
            if(s.Area.HasValue && Math.Abs(s.Area.Value-f.Area.Value)>Math.Max(Linear,Math.Max(s.Area.Value,f.Area.Value)*1e-7))return false;
            double[] d=Delta(s.Point,f.Point);
            if(s.Surface=="plane")return Norm(Delta(s.Direction,f.Direction))<=Angular && Math.Abs(Dot(s.Direction,d))<=Linear;
            return f.Radius>0 && Math.Abs(s.Radius-f.Radius)<=Linear && Norm(Cross(d,s.Direction))<=Linear;
        }
        internal static Face Resolve(SurfaceRef s,string file,IEnumerable<Face> candidates){
            var hits=candidates.Where(f=>f.File==file && Match(s,f)).Take(2).ToArray();
            Job.Need(hits.Length==1,"expected exactly one "+s.Surface+" on "+s.Instance+", got "+hits.Length);
            Job.Need(!string.IsNullOrWhiteSpace(hits[0].Key),"missing entity identity");
            return hits[0];
        }
        // Differential kinematics at the requested pose. Use each body's own origin
        // o to avoid large world offsets. Normal speed at p is v.n + w.((p-o) x n).
        // Each row is orthogonalized twice to avoid counting dependent joint directions.
        sealed class Rank {
            readonly List<double[]> basis=new List<double[]>();
            readonly List<string> moving;
            readonly Dictionary<string,double[]> origins;
            public int Count {get{return basis.Count;}}
            public Rank(Recipe r){
                moving=r.Parts.Select(p=>p.Id).Where(id=>id!=r.Base).ToList();
                origins=r.Parts.ToDictionary(i=>i.Id,i=>i.Origin);
            }
            Rank(Rank source){
                moving=source.moving;origins=source.origins;
                basis.AddRange(source.basis); // basis vectors are immutable
            }
            void Side(double[] row,string id,double[] n,double[] p,double factor){
                int col=moving.IndexOf(id)*6;
                if(col<0)return;
                var rot=p==null?n:Cross(Delta(p,origins[id]),n);
                for(int k=0;k<3;k++){
                    if(p!=null)row[col+k]=factor*n[k];
                    row[col+3+k]=factor*rot[k];
                }
            }
            bool Add(double[] row){
                if(!(Norm(row)>0))return false;
                row=UnitVector(row);
                for(int pass=0;pass<2;pass++)foreach(var b in basis){
                    double scale=Dot(row,b);
                    for(int k=0;k<row.Length;k++)row[k]-=scale*b[k];
                }
                if(!(Norm(row)>1e-9))return false;
                basis.Add(UnitVector(row));
                return true;
            }
            public void Row(Step s,double[] n,double[] p=null,double factor=-1){
                var row=new double[6*moving.Count];
                Side(row,s.A.Instance,n,p,1);Side(row,s.B.Instance,n,p,factor);
                Add(row);
            }
            void Probe(string id,double[] n,double[] p=null){
                var row=new double[6*moving.Count];
                Side(row,id,n,p,1);Add(row);
            }
            void Transverse(string id,double[] n,double[] p=null){
                var u=UnitVector(Cross(n,Math.Abs(n[0])<0.8?new double[]{1,0,0}:new double[]{0,1,0}));
                Probe(id,u,p);Probe(id,Cross(n,u),p);
            }
            public void Supports(Step s,double[] n,double[] p,double[] m,double[] q){
                // Probe both bodies against ground before any transmission rows.
                // A must translate along its edge and B spin about a fixed axis.
                var a=s.A.Instance;var b=s.B.Instance;
                var probe=new Rank(this);
                for(int i=0;i<3;i++){
                    var e=new double[3];e[i]=1;
                    probe.Probe(a,e);probe.Probe(b,e,q);
                }
                probe.Transverse(a,n,p);probe.Transverse(b,m);
                Job.Need(probe.Count==Count,"rack needs a linear guide and pinion a fixed axis: "+s.Id);
                probe.Probe(a,n,p);probe.Probe(b,m);
                Job.Need(probe.Count==Count+2,"rack and pinion need independent travel and spin: "+s.Id);
            }
            public void Rack(Step s,double[] n,double[] p,double[] m){
                // Nominal sign only. Measure the client's response before treating
                // a selector direction as the physical drive direction.
                var row=new double[6*moving.Count];
                Side(row,s.A.Instance,n,p,1);
                Side(row,s.B.Instance,m,null,(s.Reverse?1:-1)*s.PitchDiameter/2);
                Job.Need(Add(row),"redundant or singular transmission: "+s.Id);
            }
        }
        internal static int CheckDesign(Recipe r){
            var bodies=r.Parts.ToDictionary(p=>p.Id);
            var reached=new HashSet<string>{r.Base};
            var rank=new Rank(r);
            var travel=new List<Tuple<Step,double[],double[]>>();
            var drives=new List<Tuple<Step,double[],double[],double[],double[]>>();
            foreach(Step s in r.Steps){
                var a=bodies[s.A.Instance];var b=bodies[s.B.Instance];
                var p=World(a,s.A.Point,true);var q=World(b,s.B.Point,true);
                var n=UnitVector(World(a,s.A.Direction,false));var m=UnitVector(World(b,s.B.Direction,false));
                var d=Delta(p,q);
                if(s.Kind=="rack_pinion"){
                    Job.Need(a.Id!=r.Base && b.Id!=r.Base && Math.Abs(Dot(n,m))<=Angular,
                        "rack and pinion require two movable parts and perpendicular directions: "+s.Id);
                    drives.Add(Tuple.Create(s,n,p,m,q));continue;
                }
                Job.Need(Norm(Cross(n,m))<=Angular,"axes or normals disagree at "+s.Id);
                if(s.A.Surface=="plane"){
                    Job.Need((Dot(n,m)<0)==(s.Alignment==1),"plane alignment disagrees at "+s.Id);
                    if(s.Kind!="parallel")Job.Need(Math.Abs(Math.Abs(Dot(n,d))-s.Distance)<=Linear,"seat mismatch at "+s.Id);
                }else if(s.Kind=="concentric" || s.Kind=="concentric_locked")Job.Need(Norm(Cross(n,d))<=Linear,"offset axes at "+s.Id);
                else Job.Need(Norm(Cross(n,d))>Linear,"distinct gear axes required");
                if(s.Kind=="gear"){
                    Job.Need(a.Id!=r.Base&&b.Id!=r.Base,"gear requires two moving shafts");
                    drives.Add(Tuple.Create(s,n,p,m,q));continue;
                }
                double[] u=UnitVector(Cross(n,Math.Abs(n[0])<0.8?new double[]{1,0,0}:new double[]{0,1,0}));
                double[] v=Cross(n,u);
                int old=rank.Count;
                rank.Row(s,u);rank.Row(s,v);
                if(s.Kind=="concentric" || s.Kind=="concentric_locked"){
                    rank.Row(s,u,p);rank.Row(s,v,p);
                    if(s.Kind=="concentric_locked"){
                        // A second concentric on an already aligned axis is not
                        // a valid way to change the first mate's lock state.
                        int beforeLock=rank.Count;
                        Job.Need(beforeLock>old,"concentric alignment already constrained: "+s.Id);
                        rank.Row(s,n);
                        Job.Need(rank.Count>beforeLock,"rotation is already locked: "+s.Id);
                    }
                }
                if(s.Kind=="coincident"||s.Kind=="distance")rank.Row(s,n,p);
                if(s.Kind=="limit_distance")travel.Add(Tuple.Create(s,n,p));
                Job.Need(rank.Count>old||s.Kind=="limit_distance","redundant or singular mate: "+s.Id);
            }
            foreach(var d in drives)if(d.Item1.Kind=="rack_pinion")
                rank.Supports(d.Item1,d.Item2,d.Item3,d.Item4,d.Item5);
            foreach(var d in drives){
                var s=d.Item1;
                if(s.Kind=="gear"){
                    // Nominal ratio only. Physical direction must be measured at the client.
                    int old=rank.Count;
                    rank.Row(s,d.Item2,null,(s.Reverse?-1:1)*s.Denominator/s.Numerator);
                    Job.Need(rank.Count>old,"redundant or singular mate: "+s.Id);
                }else rank.Rack(s,d.Item2,d.Item3,d.Item4);
            }
            foreach(var limit in travel){
                int old=rank.Count;rank.Row(limit.Item1,limit.Item2,limit.Item3);
                Job.Need(rank.Count>old,"travel is locked or already limited: "+limit.Item1.Id);
            }
            for(int j=0;j<bodies.Count;j++)foreach(var s in r.Steps){
                if(s.Kind=="gear" || s.Kind=="rack_pinion")continue;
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
