using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using SolidWorks.Interop.sldworks;

namespace MechRunbook.Native {
    internal sealed partial class SwAssembly {
        bool editing,dirtyCopy;
        readonly Dictionary<string,int> originalMates=new Dictionary<string,int>();

        // The worker creates and hashes the isolated package before calling
        // this method. No original document or running session is accepted.
        // Load the exact, staged parts read-only before the assembly so that a
        // saved absolute reference cannot silently substitute a different file.
        void LoadCopyPart(string file){
            guard();
            string source=Path.Combine(folder,file);
            Job.Regular(source,false);
            Job.Need(ArrayOf((object)app.GetDocumentDependencies2(source,false,false,false)).Length==0,
                "copy has a dependent part: "+file);
            int e=0,w=0;
            guard();
            var part=(IModelDoc2)app.OpenDoc6(source,1,1|2|64,"",ref e,ref w);
            guard();
            Job.Need(part!=null && e==0 && (w&~(2|32))==0 && part.IsOpenedReadOnly() &&
                app.GetDocumentCount()==loaded.Count+1 && ReferenceEquals((object)app.ActiveDoc,part),
                "open copy part failed: "+file+" error/warning "+e+"/"+w);
            OpenWarnings.Add(file,w);
            CheckPart(part,source);
            loaded.Add(file,part);
        }
        public void OpenCopy(string assemblyPath,Instance[] instances,string ground,Dictionary<string,string> names){
            Empty();
            Job.Need(folder==null && instances!=null && instances.Length>=2 && instances.Length<=192 &&
                names!=null && names.Count==instances.Length && instances.Count(p=>p.Id==ground)==1,
                "new port and complete instance map required");
            path=Job.Local(assemblyPath);
            Job.Regular(path,false);
            folder=Path.GetDirectoryName(path);
            string root=Job.Id(Path.GetFileName(path),true);
            Job.Need(Same(Path.GetExtension(root),".SLDASM") && (File.GetAttributes(path)&FileAttributes.ReadOnly)==0,
                "writable staged assembly required");
            var files=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var bindings=new Dictionary<string,Instance>(StringComparer.Ordinal);
            var nativeNames=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var ids=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach(var i in instances){
                Job.Need(ids.Add(Job.Id(i.Id)) && names.ContainsKey(i.Id) && !string.IsNullOrWhiteSpace(names[i.Id]) &&
                    nativeNames.Add(names[i.Id]),"duplicate or missing copied instance: "+i.Id);
                Job.Need(Same(Path.GetExtension(Job.Id(i.File,true)),".SLDPRT") &&
                    !Same(Path.GetFileNameWithoutExtension(root),Path.GetFileNameWithoutExtension(i.File)),
                    "invalid part file in working copy");
                files.Add(i.File);
                bindings.Add(names[i.Id],i);
                slots.Add(i.Id,new Slot{Id=i.Id,File=i.File,Name=names[i.Id]});
            }
            Job.Need(Directory.EnumerateFileSystemEntries(folder).Select(Path.GetFileName).OrderBy(x=>x,StringComparer.Ordinal)
                .SequenceEqual(files.Concat(new[]{root}).OrderBy(x=>x,StringComparer.Ordinal)),
                "unexpected or missing file in working copy");
            // The search-mode dependency query can set the working directory
            // in this dedicated process. Restore it before moving the package.
            string previous=app.GetCurrentWorkingDirectory();
            try {
                CheckReferences(path,true);
                foreach(string file in files)LoadCopyPart(file);
                int e=0,w=0;
                guard();
                doc=(IModelDoc2)app.OpenDoc6(path,2,1|64,"",ref e,ref w);
                guard();
                Job.Need(doc!=null && e==0 && (w&~32)==0 && !doc.IsOpenedReadOnly(),
                    "working copy open error/warning "+e+"/"+w);
                OpenWarnings.Add("edit:"+root,w);
            } finally {
                guard();
                if(!Same(previous,app.GetCurrentWorkingDirectory())){
                    Job.Need(!string.IsNullOrWhiteSpace(previous) && app.SetCurrentWorkingDirectory(previous) &&
                        Same(app.GetCurrentWorkingDirectory(),previous),"could not restore the lab working directory");
                }
            }
            Active();
            assembly=(IAssemblyDoc)doc;
            configuration=ConfigurationOf(doc);
            var ext=(IModelDocExtension)doc.Extension;
            Job.Need(!ext.IsFutureVersion() && doc.ListAuxiliaryExternalFileReferencesCount()==0,
                "future or externally linked working copy");
            CheckAssembly();
            foreach(IComponent2 component in ArrayOf((object)assembly.GetComponents(true))){
                Job.Need(bindings.ContainsKey(component.Name2),"unknown assembly instance: "+component.Name2);
                var spec=bindings[component.Name2];
                var s=slots[spec.Id];
                Job.Need(s.Component==null && component.IsFixed()==(s.Id==ground),
                    "duplicate or mismatched fixed instance: "+s.Id);
                s.Component=component;
                s.Number=component.GetID();
                s.Config=ConfigurationOf(loaded[s.File]);
                numbers.Add(s.Number,s);
                var state=ReadState(component);
                Job.Need(state.Origin.Zip(spec.Origin,(x,y)=>Math.Abs(x-y)).Max()<=1e-5 &&
                    state.Rotation.Zip(spec.Rotation,(x,y)=>Math.Abs(x-y)).Max()<=1e-6,
                    "working copy pose changed: "+spec.Id);
            }
            Inventory();
            // List() resolves mate references through anchors. Populate these
            // from actual component entities before reading any pre-existing mate.
            foreach(var i in instances)Faces(i.Id);
            var observed=List();
            // AssemblyRun verifies the exact lock state against each declared original
            // before any removal. The input may include a deliberately locked sleeve.
            Job.Need(observed.All(m=>m.Locked==(m.Kind=="concentric_locked")),"inconsistent rotation lock");
            foreach(var f in MateFeatures()){
                string id=Job.Id(f.Name.Substring(Prefix.Length));
                originalMates.Add(id,f.GetID());
            }
            Job.Need(originalMates.Count==observed.Length,"incomplete source mate tree");
            editing=true;
        }

        public void RemoveMate(string id){
            Active(true);
            Job.Need(editing && originalMates.ContainsKey(Job.Id(id)),"expected an existing working-copy mate");
            var before=List();
            string name=Prefix+id;
            var matches=MateFeatures().Where(f=>f.Name==name).ToArray();
            Job.Need(matches.Length==1 && matches[0].GetID()==originalMates[id],"unrecognized mate: "+id);
            var target=matches[0];
            ValidMate(target);
            Job.Need(ArrayOf((object)target.GetChildren()).Length==0,"mate has dependent features: "+id);
            doc.ClearSelection2(true);
            try{
                var selection=doc.SelectionManager as ISelectionMgr;
                Job.Need(target.Select2(false,0) && selection.GetSelectedObjectCount2(-1)==1,
                    "mate selection failed: "+id);
                object selected=selection.GetSelectedObject6(1,-1);
                var feature=selected as IFeature;
                bool exact=feature!=null
                    ? feature.Name==name && feature.GetID()==originalMates[id] && feature.GetSpecificFeature2() is IMate2
                    : selected is IMate2 && SameObject(selected,(object)target.GetSpecificFeature2());
                Job.Need(exact,"selected mate identity mismatch: "+id);
                Active(true);
                // No children, absorbed objects or advanced deletion options.
                Job.Need(((IModelDocExtension)doc.Extension).DeleteSelection2(0),"mate deletion failed: "+id);
            }finally{
                Active();
                doc.ClearSelection2(true);
            }
            Rebuild();
            Inventory();
            var after=List();
            Job.Need(after.Length==before.Length-1 && new HashSet<string>(before.Where(m=>m.Id!=id).Select(m=>m.Id))
                .SetEquals(after.Select(m=>m.Id)),"unexpected mate removal: "+id);
            originalMates.Remove(id);
            dirtyCopy=true;
        }
    }
}
