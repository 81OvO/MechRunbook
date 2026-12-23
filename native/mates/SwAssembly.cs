using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    // Only the lab supplies the application and ownership check. All writes are
    // to a new assembly or its verified working copy. Parts remain staged.
    internal sealed partial class SwAssembly : IAssemblyPort, IEditPort {
        sealed class Slot {
            internal string Id,File,Name,Config;
            internal int Number;
            internal IComponent2 Component;
        }
        readonly ISldWorks app;
        readonly Action guard;
        readonly string template;
        readonly bool includeLines;
        readonly Dictionary<string,Job> profiles;
        readonly Dictionary<string,Slot> slots=new Dictionary<string,Slot>();
        readonly Dictionary<int,Slot> numbers=new Dictionary<int,Slot>();
        readonly Dictionary<string,IModelDoc2> loaded=new Dictionary<string,IModelDoc2>(StringComparer.OrdinalIgnoreCase);
        string folder,path,configuration;
        IModelDoc2 doc;
        IAssemblyDoc assembly;
        bool reopened;
        internal readonly Dictionary<string,int> OpenWarnings=new Dictionary<string,int>();

        internal SwAssembly(ISldWorks app,Action guard,string assemblyTemplate,Recipe recipe){
            includeLines=recipe.NeedsLines;
            profiles=recipe.Parts.Where(i=>recipe.Plates.ContainsKey(i.File)).
                ToDictionary(i=>i.Id,i=>recipe.Plates[i.File]);
            this.app=app;
            this.guard=guard;
            template=assemblyTemplate;
        }
        static bool Same(string a,string b){return string.Equals(a,b,StringComparison.OrdinalIgnoreCase);}
        static object[] ArrayOf(object value){return value==null?new object[0]:(object[])value;}
        static string ConfigurationOf(IModelDoc2 model){
            var current=model.GetActiveConfiguration() as IConfiguration;
            Job.Need(model.GetConfigurationCount()==1 && current!=null && !string.IsNullOrWhiteSpace(current.Name),
                "single configuration required");
            return current.Name;
        }
        void Empty(){
            guard();
            Job.Need(doc==null && app.GetDocumentCount()==0 && (object)app.ActiveDoc==null && !app.CommandInProgress,
                "idle exclusive session required");
        }
        void Active(bool write=false){
            guard();
            Job.Need(doc!=null && ReferenceEquals((object)app.ActiveDoc,doc) && doc.GetType()==2 &&
                !doc.IsOpenedViewOnly() && doc.IsOpenedReadOnly()==reopened &&
                (path==null?string.IsNullOrEmpty(doc.GetPathName()):Same(doc.GetPathName(),path)),
                "assembly identity or access mode changed");
            Job.Need(!write || (!reopened && (path==null || editing)),"assembly is no longer writable");
            Job.Need(app.GetDocumentCount()==loaded.Count+1,"unexpected documents");
        }
        void CheckAssembly(){
            Active();
            var eq=(IEquationMgr)doc.GetEquationMgr();
            Job.Need(ConfigurationOf(doc)==configuration && eq!=null && eq.GetCount()==0 && !eq.LinkToFile,
                "assembly configuration or equation mismatch");
            Job.Need(!assembly.HasUnloadedComponents() && assembly.GetLightWeightComponentCount()==0 &&
                assembly.GetComponentCount(true)==slots.Count && assembly.GetComponentCount(false)==slots.Count,
                "flat resolved assembly required");
        }
        public void Create(string modelFolder){
            Empty();
            Job.Need(folder==null && Same(Path.GetExtension(template),".asmdot"),"new assembly and .asmdot required");
            Job.Regular(template,false);
            folder=Job.Local(modelFolder);
            Job.Regular(folder,true);
            doc=app.NewDocument(template,0,0,0) as IModelDoc2;
            Active(true);
            assembly=(IAssemblyDoc)doc;
            configuration=ConfigurationOf(doc);
            CheckAssembly();
            Job.Need(List().Length==0,"template contains mates");
        }
        static void CheckPart(IModelDoc2 model,string file){
            Job.Need(model!=null && model.GetType()==1 && Same(model.GetPathName(),file) && !model.IsOpenedViewOnly(),
                "wrong model for "+file);
            ConfigurationOf(model);
            var ext=(IModelDocExtension)model.Extension;
            var eq=(IEquationMgr)model.GetEquationMgr();
            Job.Need(!ext.IsFutureVersion(),"future-version part: "+file);
            Job.Need(ext.ListExternalFileReferencesCount()==0 && model.ListAuxiliaryExternalFileReferencesCount()==0 &&
                eq!=null && !eq.LinkToFile,"external part reference: "+file);
            Job.Need(ArrayOf((object)((IPartDoc)model).GetBodies2(0,false)).Length==1,"one solid required: "+file);
        }
        void LoadPart(string file){
            if(loaded.ContainsKey(file))return;
            string source=Path.Combine(folder,file);
            Job.Regular(source,false);
            Job.Need(ArrayOf((object)app.GetDocumentDependencies2(source,false,false,false)).Length==0,
                "part dependency detected: "+file);
            int e=0,w=0;
            Active(true);
            var part=(IModelDoc2)app.OpenDoc6(source,1,1|2|64,"",ref e,ref w);
            guard();
            Job.Need(part!=null && e==0 && (w&~(2|32))==0 && part.IsOpenedReadOnly() &&
                app.GetDocumentCount()==loaded.Count+2 && ReferenceEquals((object)app.ActiveDoc,part),
                "open staged part failed: "+file+" error/warning "+e+"/"+w);
            OpenWarnings.Add(file,w);
            CheckPart(part,source);
            Job.Need(part.ForceRebuild3(false) && ((IModelDocExtension)part.Extension).NeedsRebuild2==0,
                "part rebuild failed: "+file);
            CheckPart(part,source);
            loaded.Add(file,part);
            string title=doc.GetTitle();
            Job.Need(!string.IsNullOrWhiteSpace(title),"missing assembly title");
            guard();
            e=0;
            object current=app.ActivateDoc3(title,false,2,ref e);
            Job.Need(e==0 && ReferenceEquals(current,doc),"cannot reactivate assembly: "+e);
            Active(true);
        }
        void Ground(IComponent2 component,bool fix){
            if(component.IsFixed()==fix)return;
            Active(true);
            doc.ClearSelection2(true);
            var sel=doc.SelectionManager as ISelectionMgr;
            Job.Need(component.Select4(false,null,false) && sel.GetSelectedObjectCount2(-1)==1 &&
                ReferenceEquals((object)sel.GetSelectedObject6(1,-1),component),"wrong component selected");
            Active(true);
            if(fix)assembly.FixComponent();else assembly.UnfixComponent();
            doc.ClearSelection2(true);
            Job.Need(component.IsFixed()==fix,"fix/float failed: "+component.Name2);
        }
        public void Insert(Instance spec,bool ground){
            Active(true);
            Job.Need(!editing && !slots.ContainsKey(spec.Id) && Path.GetFileName(spec.File)==spec.File &&
                Same(Path.GetExtension(spec.File),".SLDPRT"),"invalid part binding");
            LoadPart(spec.File);
            Active(true);
            doc.ClearSelection2(true);
            var component=(IComponent2)assembly.AddComponent5(Path.Combine(folder,spec.File),0,"",false,"",0,0,0);
            Job.Need(component!=null && !string.IsNullOrWhiteSpace(component.Name2) &&
                !slots.Values.Any(s=>Same(s.Name,component.Name2)),"insert failed or duplicate instance: "+spec.Id);
            // The first inserted component may already be fixed. Float it before
            // placing it, then fix only the declared ground at the requested pose.
            Ground(component,false);
            var matrix=spec.Rotation.Concat(spec.Origin.Select(v=>v*.001)).Concat(new double[]{1,0,0,0}).ToArray();
            var utility=app.GetMathUtility() as IMathUtility;
            var transform=utility.CreateTransform(matrix) as MathTransform;
            Job.Need(transform!=null,"invalid transform: "+spec.Id);
            Active(true);
            component.Transform2=transform;
            Ground(component,ground);
            var slot=new Slot{Id=spec.Id,File=spec.File,Name=component.Name2,Number=component.GetID(),
                Config=ConfigurationOf(loaded[spec.File]),Component=component};
            numbers.Add(slot.Number,slot);
            slots.Add(spec.Id,slot);
            State state=ReadState(component);
            Job.Need(state.Origin.Zip(spec.Origin,(x,y)=>Math.Abs(x-y)).Max()<=1e-5 &&
                state.Rotation.Zip(spec.Rotation,(x,y)=>Math.Abs(x-y)).Max()<=1e-6,"placement mismatch: "+spec.Id);
        }
        Slot Find(IComponent2 component){
            Job.Need(component!=null && numbers.ContainsKey(component.GetID()),"unknown component");
            var s=numbers[component.GetID()];
            Job.Need(component.Name2==s.Name && Same(component.GetPathName(),Path.Combine(folder,s.File)) &&
                component.ReferencedConfiguration==s.Config,"component identity mismatch: "+s.Id);
            return s;
        }
        State ReadState(IComponent2 component){
            var s=Find(component);
            int status=component.GetSuppression2();
            Job.Need((status==2 || status==3) && !component.IsVirtual && !component.IsEnvelope() &&
                !component.IsSuppressed() && !component.IsHidden(false),"unresolved, virtual or hidden part: "+s.Id);
            var part=component.GetModelDoc2() as IModelDoc2;
            Job.Need(part!=null && ReferenceEquals(part,loaded[s.File]) && Same(part.GetPathName(),Path.Combine(folder,s.File)) &&
                ConfigurationOf(part)==s.Config,"wrong part or configuration: "+s.Id);
            var tr=(IMathTransform)component.Transform2;
            double[] v=tr==null?null:tr.ArrayData as double[];
            Job.Need(v!=null && v.Length>=13 && v.All(Job.Finite) && Math.Abs(v[12]-1)<=1e-9,
                "missing transform or unexpected scale: "+s.Id);
            s.Component=component;
            return new State{Id=s.Id,Name=component.Name2,Config=component.ReferencedConfiguration,
                File=Path.GetFileName(part.GetPathName()),Fixed=component.IsFixed(),Constraint=component.GetConstrainedStatus(),
                Origin=v.Skip(9).Take(3).Select(x=>x*1000).ToArray(),Rotation=v.Take(9).ToArray()};
        }
        public State[] Inventory(){
            CheckAssembly();
            State[] states=ArrayOf((object)assembly.GetComponents(true)).Cast<IComponent2>().Select(ReadState).ToArray();
            Job.Need(states.Length==slots.Count && states.Select(x=>x.Id).Distinct().Count()==slots.Count,
                "missing or duplicated instance");
            return states;
        }
        public void Rebuild(){
            Active();
            doc.ClearSelection2(true);
            Job.Need(doc.ForceRebuild3(false) && ((IModelDocExtension)doc.Extension).NeedsRebuild2==0,
                "full assembly rebuild failed");
            CheckAssembly();
        }
        void CheckReferences(string target,bool search){
            guard();
            var entries=ArrayOf((object)app.GetDocumentDependencies2(target,false,search,false));
            var expected=new HashSet<string>(slots.Values.Select(s=>Path.Combine(folder,s.File)),StringComparer.OrdinalIgnoreCase);
            var actual=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            Job.Need(entries.Length>0 && entries.Length%2==0,"assembly dependencies unavailable");
            for(int i=1;i<entries.Length;i+=2)actual.Add((string)entries[i]);
            Job.Need(expected.SetEquals(actual),"missing or non-local assembly references");
        }
        public void Save(string assemblyPath){
            Active(true);
            string target=Job.Local(assemblyPath);
            Job.Need(Same(Path.GetDirectoryName(target),folder) && Same(Path.GetExtension(target),".SLDASM") &&
                (editing?Same(target,path):(!File.Exists(target) && !Directory.Exists(target))),
                "expected fresh assembly path or the exact working copy");
            if(editing){
                Job.Regular(target,false);
                Job.Need(dirtyCopy,"refusing to save an unedited copy");
                Inventory();List();
            }
            doc.ClearSelection2(true);
            if(!editing)doc.ViewZoomtofit2();
            int e=0,w=0;
            var ext=(IModelDocExtension)doc.Extension;
            Active(true);
            Job.Need(ext.NeedsRebuild2==0,"assembly needs a rebuild before save");
            // Silent only. Do not pass swSaveAsOptions_SaveReferenced.
            bool saved=editing?doc.Save3(1,ref e,ref w):ext.SaveAs3(target,0,1,null,null,ref e,ref w);
            Job.Need(saved && e==0 && w==0 && !doc.GetSaveFlag() && new FileInfo(target).Length>0,
                "save assembly error/warning "+e+"/"+w);
            path=target;
            editing=false;
            Job.Need(ext.NeedsRebuild2==0,"assembly still needs a rebuild after save");
            CheckAssembly();
            CheckReferences(target,false);
        }
        public void Close(){
            Active();
            var allowed=new HashSet<string>(loaded.Keys.Select(file=>Path.Combine(folder,file)),StringComparer.OrdinalIgnoreCase);
            object[] owned=ArrayOf((object)app.GetDocuments());
            Job.Need(owned.Length==loaded.Count+1 && owned.Count(x=>ReferenceEquals(x,doc))==1 &&
                loaded.Values.All(p=>owned.Count(x=>ReferenceEquals(x,p))==1),"unexpected document before close");
            string title=doc.GetTitle();
            Job.Need(!string.IsNullOrWhiteSpace(title) && !loaded.Values.Any(p=>Same(p.GetTitle(),title)),
                "ambiguous assembly title");
            guard();
            app.CloseDoc(title);
            doc=null;assembly=null;editing=false;
            foreach(var s in slots.Values)s.Component=null;
            // AddComponent5 requires the part in memory. Parts opened in their
            // own windows may outlive the assembly. Close only these exact RCWs.
            while(true){
                guard();
                if(app.GetDocumentCount()==0)break;
                object[] open=ArrayOf((object)app.GetDocuments());
                Job.Need(open.Length==app.GetDocumentCount() && open.Length<=allowed.Count,"unexpected open document count");
                if(open.Length==0)break;
                var model=(IModelDoc2)open[0];
                string file=model.GetPathName(),name=model.GetTitle();
                Job.Need(model.GetType()==1 && allowed.Remove(file) &&
                    ReferenceEquals(model,loaded[Path.GetFileName(file)]) && !string.IsNullOrWhiteSpace(name) &&
                    open.Cast<IModelDoc2>().Count(x=>Same(x.GetTitle(),name))==1,"refusing to close foreign document");
                guard();
                app.CloseDoc(name);
                Job.Need(app.GetDocumentCount()<open.Length,"part did not close");
            }
            loaded.Clear();
            Empty();
        }
        public void Reopen(string assemblyPath){
            Empty();
            string target=Job.Local(assemblyPath);
            Job.Regular(target,false);
            Job.Need(path!=null && Same(Path.GetFileName(target),Path.GetFileName(path)),"wrong assembly name");
            folder=Path.GetDirectoryName(target);
            path=target;
            reopened=true;
            CheckReferences(target,true);
            foreach(string file in slots.Values.Select(s=>s.File).Distinct()){
                string source=Path.Combine(folder,file);
                Job.Regular(source,false);
                Job.Need(ArrayOf((object)app.GetDocumentDependencies2(source,false,false,false)).Length==0,
                    "unexpected reopened part dependency");
            }
            int e=0,w=0;
            Empty();
            doc=(IModelDoc2)app.OpenDoc6(target,2,1|2|64,"",ref e,ref w);
            guard();
            Job.Need(doc!=null && e==0 && (w&~(2|32))==0 && ReferenceEquals((object)app.ActiveDoc,doc) &&
                Same(doc.GetPathName(),target) && doc.IsOpenedReadOnly(),"reopen assembly error/warning "+e+"/"+w);
            OpenWarnings.Add(Path.GetFileName(target),w);
            assembly=(IAssemblyDoc)doc;
            foreach(IComponent2 component in ArrayOf((object)assembly.GetComponents(true))){
                var s=Find(component);
                var part=component.GetModelDoc2() as IModelDoc2;
                CheckPart(part,Path.Combine(folder,s.File));
                loaded[s.File]=part;
            }
            Inventory();
        }
        public int Interferences(){
            Active();
            doc.ClearSelection2(true);
            var mgr=(IInterferenceDetectionMgr)assembly.InterferenceDetectionManager;
            Job.Need(mgr!=null,"interference manager unavailable");
            try {
                bool hidden=mgr.IgnoreHiddenBodies,contact=mgr.TreatCoincidenceAsInterference;
                bool ignored=mgr.ShowIgnoredInterferences,xform=mgr.UseTransform;
                try {
                    mgr.IgnoreHiddenBodies=false;mgr.TreatCoincidenceAsInterference=false;
                    mgr.ShowIgnoredInterferences=true;mgr.UseTransform=false;
                    Job.Need(!mgr.IgnoreHiddenBodies && !mgr.TreatCoincidenceAsInterference &&
                        mgr.ShowIgnoredInterferences && !mgr.UseTransform,"interference options unavailable");
                    var hits=ArrayOf((object)mgr.GetInterferences());
                    Job.Need(mgr.GetInterferenceCount()==hits.Length,"inconsistent interference result");
                    return hits.Length;
                } finally {
                    guard();
                    mgr.IgnoreHiddenBodies=hidden;mgr.TreatCoincidenceAsInterference=contact;
                    mgr.ShowIgnoredInterferences=ignored;mgr.UseTransform=xform;
                    Job.Need(mgr.IgnoreHiddenBodies==hidden && mgr.TreatCoincidenceAsInterference==contact &&
                        mgr.ShowIgnoredInterferences==ignored && mgr.UseTransform==xform,"failed to restore interference options");
                }
            } finally {guard();mgr.Done();}
        }
    }
}
