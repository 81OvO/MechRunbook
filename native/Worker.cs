using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;
using SolidWorks.Interop.sldworks;
using Map = System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Native {
    // In-process SDK for a trusted, dedicated STA host. There is no PID-only overload.
    public sealed class SwWorker {
        readonly ISldWorks app;
        readonly Process owner;
        readonly SwRelease release;
        readonly DateTime ownerStart;
        readonly Action guard;
        readonly Job job;
        readonly string folder;
        readonly List<string> records=new List<string>();
        bool collision;

        SwWorker(ISldWorks application,Process process,Action safety, Job request,string output){
            app=application;owner=process;guard=safety;job=request;folder=output;
            guard();
            Job.Need(!owner.HasExited && app.GetProcessID()==owner.Id,"worker owner mismatch");
            ownerStart=owner.StartTime;
            release=SwRelease.Read(owner.MainModule.FileName);
        }
        [DllImport("kernel32.dll",EntryPoint="CreateDirectoryW",CharSet=CharSet.Unicode,ExactSpelling=true,SetLastError=true)]
        static extern bool Mkdir(string dir,IntPtr unused);

        internal static string Destination(string path, string source) {
            string p=Job.Local(path).TrimEnd('\\');
            Job.Need(p.Length>3 && p.Length<=144 && p==p.TrimEnd(' ','.') &&
                !p.StartsWith(source+"\\",StringComparison.OrdinalIgnoreCase) && !Directory.Exists(p) && !File.Exists(p),
                "choose a short fresh directory outside the input tree");
            Job.Regular(Path.GetDirectoryName(p),true);return p;
        }
        internal static void Fresh(string path){Job.Need(Mkdir(path,IntPtr.Zero),"cannot reserve output directory");}
        internal static void NewFile(string path, string data) {
            using(var s=new FileStream(path,FileMode.CreateNew,FileAccess.Write,FileShare.Read))
            using(var w=new StreamWriter(s,Job.Utf8)){w.WriteLine(data);}
        }
        internal static string Template(string path){
            string t=Job.Local(path);
            Job.Regular(t,false);
            Job.Need(Path.GetExtension(t).Equals(".prtdot",StringComparison.OrdinalIgnoreCase) && new FileInfo(t).Length>0,"blank part template required");
            return t;
        }
        public static string Execute(ISldWorks owned,Process exclusive,Action assertIsolation,string jobPath,
                string approvedSha256,string templatePath,string freshOutput) {
            Job.Need(owned!=null && exclusive!=null && assertIsolation!=null && System.Environment.Is64BitProcess &&
                Thread.CurrentThread.GetApartmentState()==ApartmentState.STA,"dedicated x64 STA host required");
#if MATES
            const bool diskStock=true;
#else
            const bool diskStock=false;
#endif
            var j=Job.Load(jobPath,diskStock);
            Job.Need(j.Hash==approvedSha256,"job digest changed");
            string dest=Destination(freshOutput,j.Source);
            if(j.Operation=="part")templatePath=Template(templatePath);
            else Job.Need(string.IsNullOrEmpty(templatePath),"unexpected template");
            var worker=new SwWorker(owned,exclusive,assertIsolation,j,dest);
            worker.Empty();
            Fresh(dest);
            try {
                NewFile(Path.Combine(dest,"input.sha256"),j.Hash);
                if(j.Operation=="part") worker.MakePart(templatePath);
                else worker.Assembly();
                worker.Empty();
                Job.Need(Job.Load(jobPath,diskStock).Hash==approvedSha256,"source changed during execution");
                string result=Job.Json(new {schema=1,operation=j.Operation,job_sha256=j.Hash,
                    status=worker.collision?"INTERFERENCE":"COMPONENT_FINISHED",records=worker.records,
                    documents_remaining=0,exit="UNVERIFIED",events="UNVERIFIED",settings="UNVERIFIED",engineering_release=false});
                NewFile(Path.Combine(dest,"result.json"),result);return result;
            } catch(Exception ex) {
                NewFile(Path.Combine(dest,"failure.json"),Job.Json(new {schema=1,status="ERROR",error=ex.Message,
                    exception_type=ex.GetType().Name,hresult=ex.HResult,completed=worker.records,
                    trace=ex.StackTrace,engineering_release=false}));
                throw;
            }
        }
        void Evidence(string file,object data){
            NewFile(Path.Combine(folder,file),Job.Json(data));
            records.Add(file);
        }
        void Own(){
            guard();
            Job.Need(!owner.HasExited && owner.StartTime==ownerStart && app.GetProcessID()==owner.Id &&
                app.StartupProcessCompleted,"session identity or readiness changed");
            release.VerifyRevision(app.RevisionNumber());
        }
        void Empty(){
            Own();
            Job.Need(app.GetDocumentCount()==0 && app.ActiveDoc==null && !app.CommandInProgress,"exclusive idle session required");
        }
        static void Drop(object x){ if(x!=null && Marshal.IsComObject(x))Marshal.ReleaseComObject(x); }
        static void DropAll(object[] many){if(many!=null)foreach(var o in many)Drop(o);}
        static bool Same(string a,string b){return string.Equals(a,b,StringComparison.OrdinalIgnoreCase);}
        void Active(IModelDoc2 doc,string file){
            Own();object current=app.ActiveDoc;
            try {
                Job.Need(doc!=null && ReferenceEquals(current,doc) && (file==null?string.IsNullOrEmpty(doc.GetPathName()):Same(file,doc.GetPathName())),
                    "unexpected active document");
            } finally { Drop(current); }
        }
        void Close(IModelDoc2 doc,string path) {
            Active(doc,path);string title=doc.GetTitle();
            Job.Need(!string.IsNullOrWhiteSpace(title),"missing document identity");
            app.CloseDoc(title);Empty();
        }
        IModelDoc2 OpenCopy(string path,int kind){
            Empty();
            int error=0,warning=0;
            var doc=(IModelDoc2)app.OpenDoc6(path,kind,1|2|64,"",ref error,ref warning);
            try{
                Job.Need(doc!=null && error==0 && (warning&~(2|32))==0,"open failed or unexpected warning: "+error+"/"+warning);
                Active(doc,path);
                Job.Need(doc.IsOpenedReadOnly() && doc.GetType()==kind,"expected read-only model");
                Evidence("open.json",new {error,warning,read_only=true});
                return doc;
            }catch{Drop(doc);throw;}
        }
        static void Rebuild(IModelDoc2 doc) {
            Job.Need(doc.ForceRebuild3(false),"full rebuild failed");
            var ext=(IModelDocExtension)doc.Extension;
            try {Job.Need(ext.NeedsRebuild2==0,"rebuild incomplete");}finally{Drop(ext);}
        }
        static void Valid(IFeature feature){
            bool warning=false;
            Job.Need(feature!=null && !feature.IsSuppressed() && feature.GetErrorCode2(out warning)==0 && !warning,"feature in error");
        }
        void MakePart(string blank){
            string target=Path.Combine(folder,job.Name+".SLDPRT");
            Empty();
            var doc=(IModelDoc2)app.NewDocument(blank,0,0,0);
            try {
                Active(doc,null);
                Job.Need(app.GetDocumentCount()==1 && doc.GetType()==1,"unexpected template state");
                var pre=(object[])((IPartDoc)doc).GetBodies2(0,false);
                try {Job.Need(pre==null || pre.Length==0,"template contains solids");}finally{DropAll(pre);}
                var plane=(IFeature)doc.FirstFeature();
                try {
                    while(plane!=null && plane.GetTypeName2()!="RefPlane"){
                        var next=(IFeature)plane.GetNextFeature();Drop(plane);plane=next;
                    }
                    doc.ClearSelection2(true);
                    Job.Need(plane!=null && plane.Select2(false,0),"missing XY reference plane");
                }finally{Drop(plane);}
                var sk=(ISketchManager)doc.SketchManager;
                try {
                    sk.InsertSketch(true);
                    for(int wait=0;wait<40 && sk.ActiveSketch==null;wait++)Thread.Sleep(50);
                    bool db=sk.AddToDB,draw=sk.DisplayWhenAdded;
                    try {
                        sk.AddToDB=true;sk.DisplayWhenAdded=false;
                        // Draw straight edges explicitly. CreateCornerRectangle can
                        // return an empty segment array even on valid XY stock.
                        var active=sk.ActiveSketch;
                        Job.Need(active!=null,"missing active plate sketch");
                        double w=job.Width*.001,hgt=job.Height*.001;
                        double[] xs={0,w,w,0,0},ys={0,0,hgt,hgt,0};
                        if(job.Cam!=null){
                            // Repeat the first node. Seam continuity needs a client check. Coordinates
                            // are part-local millimetres, the sketch API accepts metres.
                            var nodes=job.Cam.Rim;
                            var points=nodes.Concat(nodes.Take(1)).SelectMany(q=>new[]{q[0]*.001,q[1]*.001,0}).ToArray();
                            var spline=sk.CreateSpline2(points,true);
                            Job.Need(spline!=null,"failed to create radial cam spline");Drop(spline);
                        }else if(job.Disk){
                            var rim=sk.CreateCircleByRadius(w/2,w/2,0,w/2);
                            Job.Need(rim!=null,"missing outer cylinder");Drop(rim);
                        }else for(int edge=0;edge<4;edge++){
                            var line=sk.CreateLine(xs[edge],ys[edge],0,xs[edge+1],ys[edge+1],0);
                            Job.Need(line!=null,"failed sketch edge "+edge);
                            Drop(line);
                        }
                        foreach(var h in job.Holes){
                            var circle=sk.CreateCircleByRadius(h[0]*.001,h[1]*.001,0,h[2]*.001);
                            Job.Need(circle!=null,"failed circle");Drop(circle);
                        }
                        sk.DisplayWhenAdded=draw;sk.AddToDB=db;
                        var segments=active.GetSketchSegments() as object[];
                        try{Job.Need(segments!=null && segments.Length==(job.Disk || job.Cam!=null?1:4)+job.Holes.Count,
                            "unexpected profile or hole count");}
                        finally{DropAll(segments);}
                    }finally{sk.DisplayWhenAdded=draw;sk.AddToDB=db;}
                    doc.ClearSelection2(true);
                    var section=(IFeature)sk.ActiveSketch;
                    try {
                        Job.Need(section!=null,"missing sketch");section.Name="Plate_layout";
                        sk.InsertSketch(true);doc.ClearSelection2(true);
                        Job.Need(section.Select2(false,0),"cannot select plate layout");
                    }finally{Drop(section);}
                }finally{Drop(sk);}
                var features=(IFeatureManager)doc.FeatureManager;
                try {
                    var boss=(IFeature)features.FeatureExtrusion2(true,false,false,0,0,job.Depth*.001,0,
                        false,false,false,false,0,0,false,false,false,false,true,true,true,0,0,false);
                    try{Valid(boss);boss.Name="Plate_body";}finally{Drop(boss);}
                }finally{Drop(features);}
                Active(doc,null);doc.ClearSelection2(true);Rebuild(doc);
                CheckPlate(doc,"geometry-created.json");
                Active(doc,null);
                Job.Need(app.GetDocumentCount()==1 && !File.Exists(target),"unexpected document or destination");
                var ext=(IModelDocExtension)doc.Extension;int error=0,warning=0;
                try {
                    Job.Need(ext.SaveAs3(target,0,1,null,null,ref error,ref warning) && error==0 && warning==0 &&
                        !doc.GetSaveFlag() && new FileInfo(target).Length>0,"save failed or returned warnings");
                }finally{Drop(ext);}
                Close(doc,target);
            }finally{Drop(doc);}
            string hash=Job.Sha(target);
            doc=OpenCopy(target,1);
            try {
                Job.Need(app.GetDocumentCount()==1,"unexpected external reference");
                Rebuild(doc); CheckPlate(doc,"geometry-reopened.json");Close(doc,target);
            }finally{Drop(doc);}
            Job.Need(Job.Sha(target)==hash,"part changed upon reopening");
            Evidence("saved.json",new {file=Path.GetFileName(target),sha256=hash,reopened=true});
        }
        internal static double[] NearestCamPoint(IFace2 face,double x,double y,double z){
            var p=face.GetClosestPointOn(x*.001,y*.001,z*.001) as double[];
            Job.Need(p!=null && p.Length==5 && p.All(Job.Finite),"missing closest point on cam sidewall");
            return p.Take(3).Select(v=>v*1000).ToArray();
        }
        internal static void CheckCamWall(Job stock,IFace2 face,ISurface surface){
            var profile=stock.Cam;
            var uv=face.GetUVBounds() as double[];
            Job.Need(uv!=null && uv.Length==4 && uv.All(Job.Finite),"cam surface has no parameter bounds");
            var sample=surface.Evaluate((uv[0]+uv[1])/2,(uv[2]+uv[3])/2,0,0) as double[];
            Job.Need(sample!=null && sample.Length==6 && sample.All(Job.Finite),"missing cam surface normal");
            double radial=(sample[0]*1000-profile.Center)*sample[3]+(sample[1]*1000-profile.Center)*sample[4];
            Job.Need((face.FaceInSurfaceSense()?-radial:radial)>0 && Math.Abs(sample[5])<1e-6,
                "cam path must be an outward extrusion");
            double area=face.GetArea()*1e6;
            Job.Need(Math.Abs(area/(profile.Length*stock.Depth)-1)<=.005,"unexpected cam sidewall area");
            // Test all interpolation nodes on the actual trimmed face, and
            // verify both axial ends at several stations. Never accept a
            // partial face by only testing the nearest point to the roller.
            double mid=stock.Depth/2;
            for(int i=0;i<profile.Rim.Length;i++){
                var q=profile.Rim[i];
                var levels=i%Math.Max(1,profile.Rim.Length/12)==0?new[]{0,mid,stock.Depth}:new[]{mid};
                foreach(double z in levels){
                    var p=NearestCamPoint(face,q[0],q[1],z);
                    Job.Need(Math.Abs(p[0]-q[0])<=1e-4 && Math.Abs(p[1]-q[1])<=1e-4 && Math.Abs(p[2]-z)<=1e-4,
                        "cam sidewall misses interpolation node "+i);
                }
            }
        }
        void CheckPlate(IModelDoc2 doc,string label) {
            var part=(IPartDoc)doc;
            var boss=(IFeature)part.FeatureByName("Plate_body");
            try {Valid(boss);}finally{Drop(boss);}
            var solids=(object[])part.GetBodies2(0,false);
            try{
                Job.Need(solids!=null && solids.Length==1,"expected one solid");
                var body=(IBody2)solids[0];
                for(int d=0;d<3;d++)foreach(int side in new[]{-1,1}){
                    double x,y,z;
                    Job.Need(body.GetExtremePoint(d==0?side:0,d==1?side:0,d==2?side:0,out x,out y,out z),"missing extremum");
                    double goal=side<0?0:new[]{job.Width,job.Height,job.Depth}[d];
                    double value=new[]{x,y,z}[d]*1000;
                    if(job.Cam!=null && d<2)Job.Need(value>=-1e-4 && value<=job.Width+1e-4,
                        "cam outside stock envelope");
                    else Job.Need(Math.Abs(value-goal)<=1e-4,"orientation or size mismatch");
                }
                var hits=new HashSet<int>();bool rim=false;int walls=0;
                object[] faces=(object[])body.GetFaces();
                try {
                    foreach(IFace2 face in faces){
                        var surface=(ISurface)face.GetSurface();
                        try {
                            if(!surface.IsCylinder()){
                                if(job.Cam!=null && !surface.IsPlane()){
                                    Job.Need(++walls==1,"a single radial cam sidewall is required");
                                    CheckCamWall(job,face,surface);
                                }
                                continue;
                            }
                            double[] a=(double[])surface.CylinderParams;
                            if(job.Disk && Math.Abs(a[6]*1000-job.Width/2)<=1e-5 &&
                                Math.Abs(a[0]*1000-job.Width/2)<=1e-5 && Math.Abs(a[1]*1000-job.Width/2)<=1e-5 &&
                                Math.Abs(Math.Abs(a[5])-1)<1e-8){rim=true;continue;}
                            int index=job.Holes.FindIndex(h=>Math.Abs(h[0]-a[0]*1000)<=1e-5 &&
                                Math.Abs(h[1]-a[1]*1000)<=1e-5 && Math.Abs(h[2]-a[6]*1000)<=1e-5);
                            Job.Need(index>=0 && Math.Abs(Math.Abs(a[5])-1)<=1e-8,"unexpected cylinder");
                            hits.Add(index);
                        }finally{Drop(surface);}
                    }
                }finally{DropAll(faces);}
                Job.Need(hits.Count==job.Holes.Count && rim==job.Disk,"missing hole or rim");
                if(job.Cam!=null)Job.Need(walls==1 && faces.Length==job.Holes.Count+3,"unexpected radial cam topology");
            }finally{DropAll(solids);}
            var ext=(IModelDocExtension)doc.Extension;
            try{
                var mass=(IMassProperty)ext.CreateMassProperty();
                try {
                    mass.UseSystemUnits=true;
                    double volume=mass.Volume*1e9;
                    var center=((double[])mass.CenterOfMass).Take(3).Select(v=>v*1000).ToArray();
                    var reference=new[]{job.X,job.Y,job.Depth/2};
                    Evidence(label,new{volume_mm3=volume,expected_mm3=job.Area*job.Depth,centroid_mm=center,holes=job.Holes.Count});
                    // Sampled rim area and centroid differ from the continuous
                    // interpolation, especially at the minimum 72 stations.
                    double areaTol=job.Cam==null?job.Area*1e-6:job.Cam.Area*.005;
                    double centerTol=job.Cam==null?1e-4:Math.Max(1e-4,job.Width*areaTol/job.Area);
                    Job.Need(Math.Abs(volume/job.Depth-job.Area)<=areaTol && center.Length==3 &&
                        Math.Abs(center[2]-reference[2])<=1e-4 &&
                        center.Zip(reference,(a,b)=>Math.Abs(a-b)).All(d=>d<=centerTol),"bad volume or centroid");
                }finally{Drop(mass);}
            }finally{Drop(ext);}
        }

        static void Rigid(double[] m){
            Job.Need(m!=null && m.Length>=13 && m.All(Job.Finite) && Math.Abs(m[12]-1)<=1e-6,"non-unit transform");
            for(int i=0;i<3;i++)for(int j=i;j<3;j++){
                double dot=Enumerable.Range(0,3).Sum(k=>m[i*3+k]*m[j*3+k]);
                Job.Need(Math.Abs(dot-(i==j?1:0))<=1e-6,"nonorthogonal transform");
            }
            double det=m[0]*(m[4]*m[8]-m[5]*m[7])-m[1]*(m[3]*m[8]-m[5]*m[6])+m[2]*(m[3]*m[7]-m[4]*m[6]);
            Job.Need(Math.Abs(det-1)<=1e-6,"reflected transform");
        }
        object[] Inventory(IModelDoc2 doc,string source,Dictionary<string,double[]> baseline=null,bool restore=false){
            Active(doc,source);
            var assembly=(IAssemblyDoc)doc;
            Job.Need(assembly.GetLightWeightComponentCount()==0 && !assembly.HasUnloadedComponents(),"partially resolved assembly");
            var components=(object[])assembly.GetComponents(true);
            var names=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var fileSet=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var rows=new List<object>();
            try {
                Job.Need(components!=null && components.Length>0,"empty assembly");
                foreach(IComponent2 instance in components){
                    int state=instance.GetSuppression2();
                    Job.Need((state==2 || state==3) && !instance.IsVirtual && !instance.IsSuppressed() && !instance.IsEnvelope(),
                        "unsupported component state");
                    string path=instance.GetPathName(),name=Path.GetFileName(path),id=instance.Name2;
                    Job.Need(!string.IsNullOrEmpty(id) && names.Add(id) && job.Files.ContainsKey(name) && !Same(name,job.Name) &&
                        Same(path,Path.Combine(Path.GetDirectoryName(source),name)),"duplicate instance or non-local file");
                    fileSet.Add(name);
                    var part=(IModelDoc2)instance.GetModelDoc2();
                    try {
                        Job.Need(part!=null && part.GetType()==1 && Same(part.GetPathName(),path),"missing part or foreign reference");
                        var bodies=(object[])((IPartDoc)part).GetBodies2(0,false);
                        try {Job.Need(bodies!=null && bodies.Length==1,"one solid per part required");}finally{DropAll(bodies);}
                    }finally{Drop(part);}
                    var tr=(IMathTransform)instance.Transform2;
                    try {
                        var matrix=(double[])tr.ArrayData;Rigid(matrix);
                        int constraint=instance.GetConstrainedStatus();
                        Job.Need(constraint==2 || constraint==3,"unverified or invalid constraints");
                        if(baseline!=null){
                            if(!restore)baseline.Add(id,matrix);
                            else for(int k=0;k<12;k++)
                                Job.Need(Math.Abs(baseline[id][k]-matrix[k])<=(k<9?1e-6:1e-8),"pose did not return to initial state");
                        }
                        rows.Add(new {id,file=name,configuration=instance.ReferencedConfiguration,
                            translation_mm=matrix.Skip(9).Take(3).Select(x=>1000*x).ToArray(),
                            rotation=matrix.Take(9).ToArray(),constraint_code=constraint});
                    }finally{Drop(tr);}
                }
            } finally {DropAll(components);}
            Job.Need(fileSet.Count+1==job.Files.Count && app.GetDocumentCount()==job.Files.Count,"inventory incomplete or extra documents");
            return rows.ToArray();
        }
        object[] Hits(IModelDoc2 doc){
            doc.ClearSelection2(true);
            var mgr=(IInterferenceDetectionMgr)((IAssemblyDoc)doc).InterferenceDetectionManager;
            Job.Need(mgr!=null,"interference API unavailable");
            try{
                bool hidden=mgr.IgnoreHiddenBodies,contact=mgr.TreatCoincidenceAsInterference,ignored=mgr.ShowIgnoredInterferences,move=mgr.UseTransform;
                try{
                    mgr.IgnoreHiddenBodies=false;mgr.TreatCoincidenceAsInterference=false;mgr.ShowIgnoredInterferences=true;mgr.UseTransform=false;
                    Job.Need(!mgr.IgnoreHiddenBodies && !mgr.TreatCoincidenceAsInterference && mgr.ShowIgnoredInterferences && !mgr.UseTransform,"unexpected interference settings");
                    var raw=(object[])mgr.GetInterferences();
                    try{
                        int n=mgr.GetInterferenceCount();
                        Job.Need(n>=0 && n==(raw==null?0:raw.Length),"inconsistent interference result");
                        var rows=new List<object>();
                        if(raw!=null)foreach(IInterference hit in raw){
                            var members=(object[])hit.Components;
                            try {
                                string[] pair=members==null?new string[0]:members.Cast<IComponent2>().Select(p=>p.Name2).ToArray();
                                double v=hit.Volume*1e9;
                                Job.Need(pair.Length>0 && Job.Finite(v) && v>=0,"incomplete interference result");
                                rows.Add(new {members=pair,volume_mm3=v,possible=hit.IsPossibleInterference,ignored=hit.Ignore});
                            }finally{DropAll(members);}
                        }
                        if(n>0) collision=true;
                        return rows.ToArray();
                    }finally{DropAll(raw);}
                }finally{
                    mgr.IgnoreHiddenBodies=hidden;mgr.TreatCoincidenceAsInterference=contact;mgr.ShowIgnoredInterferences=ignored;mgr.UseTransform=move;
                    Job.Need(mgr.IgnoreHiddenBodies==hidden && mgr.TreatCoincidenceAsInterference==contact &&
                        mgr.ShowIgnoredInterferences==ignored && mgr.UseTransform==move,"interference settings not restored");
                }
            } finally { try{mgr.Done();}finally{Drop(mgr);} }
        }
        void Capture(IModelDoc2 doc,string source,int index,double? value){
            var components=Inventory(doc,source);
            var hits=job.Operation=="interference"?Hits(doc):null;
            Evidence("sample-"+index.ToString("D4",CultureInfo.InvariantCulture)+".json",
                new {index,driver=job.Driver,unit=job.Unit,value,components,hits});
        }
        int Index(IEquationMgr eq) {
            string left="\""+job.Driver+"\"";
            return Enumerable.Range(0,eq.GetCount()).Single(k=>eq.GlobalVariable[k] && eq.Equation[k].Split('=')[0].Trim()==left);
        }
        static void Equations(IEquationMgr eq){
            Job.Need(!eq.LinkToFile && eq.GetDisabledEquationCount()==0,"equations linked or disabled");
            for(int k=0;k<eq.GetCount();k++) {
                double v=eq.Value[k];
                // IEquationMgr.Status after Value[k] is k on success, -1 on error.
                Job.Need(eq.Status==k && Job.Finite(v),"equation value or status error at "+k);
            }
        }
        void Drive(IModelDoc2 doc,string source) {
            var baseline=new Dictionary<string,double[]>();
            Evidence("initial.json",new{components=Inventory(doc,source,baseline)});
            var eq=(IEquationMgr)doc.GetEquationMgr();
            try{
                Job.Need(eq!=null && !eq.LinkToFile && eq.GetDisabledEquationCount()==0,"missing, linked or disabled equations");
                Equations(eq);string previous=eq.Equation[Index(eq)];
                double start=eq.Value[Index(eq)];
                Job.Need(Job.Finite(start),"invalid initial driver");
                string rhs=previous.Substring(previous.IndexOf('=')+1).Trim();
                double declared;
                Job.Need(double.TryParse(rhs,NumberStyles.Float,CultureInfo.InvariantCulture,out declared) && Math.Abs(declared-start)<=1e-8,
                    "driver must be a dimensionless numeric global variable");
                try {
                    for(int i=0;i<job.Steps.Length;i++){
                        Active(doc,source);
                        double value=job.Steps[i];
                        eq.Equation[Index(eq)]="\""+job.Driver+"\" = "+value.ToString("R",CultureInfo.InvariantCulture);
                        eq.EvaluateAll();Rebuild(doc);Equations(eq);
                        double actual=eq.Value[Index(eq)];
                        Job.Need(Math.Abs(actual-value)<=1e-8,"driver readback mismatch");
                        Capture(doc,source,i,actual);
                    }
                }finally{
                    Active(doc,source);
                    eq.Equation[Index(eq)]=previous;eq.EvaluateAll();Rebuild(doc);Equations(eq);
                    Job.Need(eq.Equation[Index(eq)]==previous && Math.Abs(eq.Value[Index(eq)]-start)<=1e-8,"driver restoration failed");
                    Evidence("restored.json",new{driver=job.Driver,initial=start,components=Inventory(doc,source,baseline,true)});
                }
            }finally{Drop(eq);}
        }
        void Assembly(){
            string modelDir=Path.Combine(folder,"model");
            Fresh(modelDir);
            foreach(string name in job.Files.Keys)
                File.Copy(Path.Combine(job.Source,"model",name),Path.Combine(modelDir,name),false);
            job.CheckModels(modelDir);
            string path=Path.Combine(modelDir,job.Name);
            Empty();
            // Require local resolution before opening. A disposable VM must also exclude network
            // shares and unrelated local models; dependency scans are not a file sandbox.
            object[] deps=(object[])app.GetDocumentDependencies2(path,true,true,false);
            Job.Need(deps!=null && deps.Length>0 && deps.Length%2==0,"missing assembly dependencies");
            var found=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            for(int i=1;i<deps.Length;i+=2){
                string part=deps[i] as string;
                string leaf=Path.GetFileName(part);
                Job.Need(job.Files.ContainsKey(leaf) && !Same(leaf,job.Name) && Same(Path.Combine(modelDir,leaf),part),"foreign model dependency");
                found.Add(leaf);
            }
            Job.Need(found.Count==job.Files.Count-1,"unresolved dependencies");
            var doc=OpenCopy(path,2);
            try {
                Rebuild(doc);
                if(job.Driver==null) Capture(doc,path,0,null);
                else Drive(doc,path);
                Close(doc,path);
            }finally{Drop(doc);}
            job.CheckModels(modelDir);
        }
    }
}
