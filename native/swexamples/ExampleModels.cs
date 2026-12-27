using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using SolidWorks.Interop.sldworks;
using D=System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Native {
    // Dimensions are in millimetres until passed to the SOLIDWORKS API.
    // All documents originate in this private process and this new directory.
    internal sealed partial class ExampleModels {
        const string Carrier="Carrier.SLDPRT",Rail="Rail.SLDPRT",Input="InputRotor.SLDPRT",Output="OutputRotor.SLDPRT";
        const string Frame="Frame.SLDASM",Drive="Transmission.SLDASM",Screw="ScrewSlide.SLDASM",Sheet="Carrier.SLDDRW";
        readonly ISldWorks sw;
        readonly Action guard,cleanup;
        readonly Action<string,object> trace;
        readonly string dir;
        readonly string[] templates;
        readonly Dictionary<string,string> artifacts=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
        readonly List<IModelDoc2> created=new List<IModelDoc2>();
        internal readonly D Results=new D{{"engineering_release",false},{"manual_drag_verified",false}};
        internal ExampleModels(ISldWorks app,Action guard,Action cleanup,Action<string,object> trace,string dir,string[] templates){
            sw=app;this.guard=guard;this.cleanup=cleanup;this.trace=trace;this.dir=dir;this.templates=templates;
        }
        static void Need(bool test,string msg){Job.Need(test,msg);}
        static bool Eq(string a,string b){return string.Equals(a,b,StringComparison.OrdinalIgnoreCase);}
        static bool Near(double a,double b,double eps=.00001){return Math.Abs(a-b)<eps;}
        static object[] Items(object raw){return raw==null?new object[0]:(object[])raw;}
        static bool OwnedName(string name){return !String.IsNullOrWhiteSpace(name) && Path.GetFileName(name)==name;}
        string At(string name){
            Need(OwnedName(name),"expected leaf name");
            return Path.Combine(dir,name);
        }
        static int Kind(string name){
            switch(Path.GetExtension(name).ToUpperInvariant()){
                case ".SLDPRT":return 1;
                case ".SLDASM":return 2;
                case ".SLDDRW":return 3;
                default:throw new InvalidDataException("unknown model kind");
            }
        }
        static double Volume(string part){
            if(part==Carrier) return (130*90-4*8*8*.5)*8+2*Math.PI*12*12*4-
                Math.PI*(4*3*3*8+2*5*5*12+2*8*8*8);
            if(part==Rail)return 120*12*6;
            double r=part==Input?16:32;
            return Math.PI*((r*r-3*3)*8+5*5*12);
        }
        internal static void DryCheck(){
            string[] files={Carrier,Rail,Input,Output,Frame,Drive,Screw,Sheet};
            Need(files.Distinct(StringComparer.OrdinalIgnoreCase).Count()==files.Length && files.All(OwnedName) &&
                files.Count(k=>Kind(k)==1 && Volume(k)>0)==4 && files.Count(k=>Kind(k)==2)==3 && Kind(Sheet)==3,
                "invalid fixture manifest");
            Need(Near(Volume(Rail),8640) && Near(Volume(Output)-Volume(Input),Math.PI*6144) &&
                Near(Volume(Carrier),92576-Math.PI*760),"analytic fixture mismatch");
        }
        static IEnumerable<IFeature> Features(IModelDoc2 doc){
            for(var f=doc.FirstFeature() as IFeature;f!=null;f=f.GetNextFeature() as IFeature)yield return f;
        }
        static void Healthy(IFeature f){
            bool warning;
            Need(f!=null && !f.IsSuppressed() && f.GetErrorCode2(out warning)==0 && !warning,
                "missing, suppressed or invalid feature "+(f==null?"?":f.Name));
        }
        bool Owned(IModelDoc2 d){
            var path=d.GetPathName();
            if(String.IsNullOrEmpty(path))return created.Contains(d);
            return Eq(Path.GetDirectoryName(path),dir) && (created.Contains(d) || artifacts.ContainsKey(Path.GetFileName(path)));
        }
        void Active(IModelDoc2 d,bool write=false){
            guard();
            Need(d!=null && !sw.CommandInProgress && ReferenceEquals((object)sw.ActiveDoc,d) && Owned(d) &&
                !d.IsOpenedViewOnly() && (!write || (created.Contains(d) && !d.IsOpenedReadOnly())),"active document changed");
        }
        internal void CloseOwned(){
            cleanup();
            for(int count=0;sw.GetDocumentCount()>0;count++){
                cleanup();
                var docs=Items((object)sw.GetDocuments()).Cast<IModelDoc2>().ToArray();
                Need(count<64 && !sw.CommandInProgress && docs.Length>0 && docs.Length==sw.GetDocumentCount() &&
                    docs.All(Owned),"foreign document, busy session or close stalled");
                // Close the newest parent before its children. SOLIDWORKS may
                // automatically release hidden references with the parent.
                var current=docs.OrderByDescending(d=>d.GetType())
                    .ThenByDescending(d=>new[]{AX,FiveTop,FiveControl,BridgeTop,BridgeDry}.Contains(Path.GetFileName(d.GetPathName()),StringComparer.OrdinalIgnoreCase))
                    .ThenByDescending(d=>Eq(Path.GetFileName(d.GetPathName()),Drive) || created.Contains(d)).First();
                var title=current.GetTitle();
                Need(!String.IsNullOrWhiteSpace(title) && docs.Count(d=>Eq(d.GetTitle(),title))==1,"ambiguous title");
                trace("close_doc",new{title});
                sw.CloseDoc(title);
                Need(sw.GetDocumentCount()<docs.Length,"close did not release "+title);
            }
            Need(sw.ActiveDoc==null,"active document survived close");
            created.Clear();
        }
        IModelDoc2 Create(int kind){
            guard();
            Need(sw.GetDocumentCount()==0 && sw.ActiveDoc==null,"session not empty before new");
            trace("new_doc",kind);
            var doc=sw.NewDocument(templates[kind-1],kind==3?8:0,0,0) as IModelDoc2;
            Need(doc!=null && doc.GetType()==kind && String.IsNullOrEmpty(doc.GetPathName()),"new document failed");
            created.Add(doc);
            Active(doc,true);
            Need(sw.GetDocumentCount()==1,"template references other models");
            if(kind!=3)Need(doc.GetConfigurationCount()==1 && ((IEquationMgr)doc.GetEquationMgr()).GetCount()==0,
                "single configuration and no equations required");
            if(kind==1)Need(Items((object)((IPartDoc)doc).GetBodies2(0,false)).Length==0,"template has solids");
            if(kind==2)Need(((IAssemblyDoc)doc).GetComponentCount(false)==0 && !Mates(doc).Any(),"assembly template not empty");
            return doc;
        }
        void Rebuild(IModelDoc2 doc){
            Active(doc);
            doc.ClearSelection2(true);
            bool ok=doc.ForceRebuild3(false);
            int pending=((IModelDocExtension)doc.Extension).NeedsRebuild2;
            trace("rebuild",new{doc=doc.GetTitle(),ok,pending});
            Need(ok && pending==0,"full rebuild failed");
        }
        void Save(IModelDoc2 doc,string file){
            string path=At(file);
            bool pdf=Eq(Path.GetExtension(file),".pdf");
            Active(doc,true);
            Need(!File.Exists(path) && !Directory.Exists(path) && (pdf?doc.GetType()==3:doc.GetType()==Kind(file)),
                "new target required");
            Job.Regular(dir,true);
            doc.ClearSelection2(true);
            if(doc.GetType()!=3)doc.ViewZoomtofit2();
            IExportPdfData data=null;
            if(pdf){
                data=(IExportPdfData)sw.GetExportFileData(1);
                data.ViewPdfAfterSaving=false;
                Need(!data.ViewPdfAfterSaving,"PDF viewer must stay closed");
            }
            trace("save_request",file);
            int e=0,w=0;
            bool ok=((IModelDocExtension)doc.Extension).SaveAs3(path,0,1,data,null,ref e,ref w);
            trace("save",new{file,ok,e,w});
            Need(ok && e==0 && w==0 && (pdf || (Eq(doc.GetPathName(),path) && !doc.GetSaveFlag())) &&
                new FileInfo(path).Length>0,"save failed "+file+" "+e+"/"+w);
        }
        void Seal(params string[] files){
            CloseOwned();
            foreach(string file in files){
                Job.Regular(At(file),false);
                artifacts.Add(file,Job.Sha(At(file)));
            }
            VerifyBytes();
        }
        void VerifyBytes(){
            Job.Regular(dir,true);
            foreach(var item in artifacts){
                Job.Regular(At(item.Key),false);
                Need(Job.Sha(At(item.Key))==item.Value,"file changed "+item.Key);
            }
        }
        IModelDoc2 Open(string file){
            guard();
            Job.Regular(At(file),false); Need(artifacts.ContainsKey(file) && Job.Sha(At(file))==artifacts[file],"unsealed file");
            trace("open_request",file);
            int e=0,w=0;
            var d=(IModelDoc2)sw.OpenDoc6(At(file),Kind(file),1|2|64,"",ref e,ref w);
            trace("open",new{file,e,w});
            Need(d!=null && e==0 && (w&~(2|32))==0 && d.GetType()==Kind(file) && Eq(d.GetPathName(),At(file)) &&
                d.IsOpenedReadOnly(),"read-only open failed "+file+" "+e+"/"+w);
            Active(d);
            Rebuild(d);
            return d;
        }
        void Sketch(IModelDoc2 d,string name,Action<ISketchManager> draw,double depth,bool back=false,bool cut=false,
            double startMm=0,IFace2 cutFrom=null){
            Active(d,true);
            trace("sketch",name);
            var plane=Features(d).First(item=>item.GetTypeName2()=="RefPlane");
            d.ClearSelection2(true);
            Need(cutFrom==null?plane.Select2(false,0):cut && depth>0 && ((IEntity)cutFrom).Select4(false,null),
                "cannot select sketch plane or blind-cut face");
            var sk=(ISketchManager)d.SketchManager;
            sk.InsertSketch(true);
            Need(sk.ActiveSketch!=null,"cannot start sketch");
            bool db=sk.AddToDB,show=sk.DisplayWhenAdded;
            try{sk.AddToDB=true;sk.DisplayWhenAdded=false;draw(sk);}
            finally{sk.DisplayWhenAdded=show;sk.AddToDB=db;}
            var section=(IFeature)sk.ActiveSketch;
            section.Name=name+"_Profile";
            sk.InsertSketch(true);
            d.ClearSelection2(true);
            Need(section.Select2(false,0),"cannot select sketch");
            var fm=(IFeatureManager)d.FeatureManager;
            trace(cut?"cut":"boss",name);
            var f=cutFrom!=null?(IFeature)fm.FeatureCut4(true,false,false,0,0,depth*.001,0,
                false,false,false,false,0,0,false,false,false,false,false,true,true,false,false,false,0,0,false,false):
                cut?(IFeature)fm.FeatureCut4(true,false,true,1,0,.03,0,false,false,false,false,0,0,
                false,false,false,false,false,true,true,false,false,false,0,0,false,false):
                (IFeature)fm.FeatureExtrusion2(true,false,back,0,0,depth*.001,0,false,false,false,false,0,0,
                false,false,false,false,true,true,true,startMm==0?0:3,Math.Abs(startMm)*.001,startMm<0);
            Healthy(f);f.Name=name;
            Need(f.Name==name,"cannot name feature");
            d.ClearSelection2(true);
        }
        static void Polygon(ISketchManager sk,params double[] pts){
            for(int i=0;i<pts.Length;i+=2){
                int j=(i+2)%pts.Length;
                Need(sk.CreateLine(pts[i]*.001,pts[i+1]*.001,0,pts[j]*.001,pts[j+1]*.001,0)!=null,"missing edge");
            }
        }
        static void Circle(ISketchManager sk,double x,double y,double r){
            Need(sk.CreateCircleByRadius(x*.001,y*.001,0,r*.001)!=null,"missing circle");
        }
        void MakePart(string file){
            var d=Create(1);
            if(file==Carrier){
                Sketch(d,"MR_Web",s=>Polygon(s,-57,-45,57,-45,65,-37,65,37,57,45,-57,45,-65,37,-65,-37),8);
                Sketch(d,"MR_BearingPads",s=>{Circle(s,-24,0,12);Circle(s,24,0,12);},12);
                Sketch(d,"MR_Bores",s=>{
                    foreach(int sign in new[]{-1,1}){
                        Circle(s,24*sign,0,5);
                        Circle(s,54*sign,-34,3);Circle(s,54*sign,34,3);
                        Circle(s,0,22*sign,8);
                    }
                },0,false,true);
            } else if(file==Rail){
                Sketch(d,"MR_Foot",s=>Polygon(s,-60,-6,60,-6,60,6,-60,6),6);
            } else {
                int radius=file==Input?16:32;
                Sketch(d,"MR_Rotor",s=>{Circle(s,0,0,radius);Circle(s,radius*.65,0,3);},8);
                Sketch(d,"MR_Journal",s=>Circle(s,0,0,5),12,true);
            }
            Rebuild(d);
            CheckPart(d,file,"built");
            Save(d,file);
            Seal(file);
            d=Open(file);
            Results.Add(file,CheckPart(d,file,"reopened"));
            CloseOwned();
        }
        static IBody2 Body(IModelDoc2 d){
            return Items((object)((IPartDoc)d).GetBodies2(0,false)).Cast<IBody2>().Single();
        }
        object CheckPart(IModelDoc2 d,string file,string phase){
            var body=Body(d);
            var mass=(double[])body.GetMassProperties(1);
            double volume=mass[3]*1e9,expected=Volume(file);
            var features=Features(d).Where(f=>f.Name.StartsWith("MR_",StringComparison.Ordinal) &&
                !f.Name.EndsWith("_Profile",StringComparison.Ordinal)).ToArray();
            foreach(var f in features)Healthy(f);
            var row=new{file,phase,features=features.Select(f=>new{name=f.Name,type=f.GetTypeName2()}).ToArray(),
                faces=body.GetFaceCount(),volume_mm3=volume,expected_mm3=expected};
            trace("part",row);
            Need(features.Length==(file==Carrier?3:file==Rail?1:2) && Near(volume,expected,.01),"unexpected feature count or volume "+file);
            return row;
        }
        internal void Run(){
            DryCheck();
            Need(!Directory.Exists(dir) && !File.Exists(dir),"new model folder required");
            Directory.CreateDirectory(dir);Job.Regular(dir,true);
            foreach(string part in new[]{Carrier,Rail,Input,Output})MakePart(part);
            MakeDrawing();
            MakeAssembly(Frame);
            MakeAssembly(Drive);
            MakeAssembly(Screw);
            VerifyBytes();
            Need(Directory.GetFileSystemEntries(dir).Length==artifacts.Count,"unexpected file after close");
            Results.Add("sha256",artifacts);
        }
    }
}



