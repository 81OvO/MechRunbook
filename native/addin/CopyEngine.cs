using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using SolidWorks.Interop.sldworks;
using D = System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Live {
    internal sealed class CopyEngine {
        readonly SldWorks app;
        readonly CadSession session;
        internal CopyEngine(SldWorks app,CadSession session) { this.app=app; this.session=session; }

        internal D Execute(string op,D body,Func<bool> expired) {
            var run=new CadRun(expired);
            run.Result["committed"]=false;
            return run.Record(delegate {
                session.ThreadCheck();
                session.Invalidate();
                CadInput.Check(app.GetDocumentCount()==0 && (object)app.ActiveDoc==null && !app.CommandInProgress,
                               "Copy operations require a dedicated empty session");
                using(var plan=new CopyPlan(op,body)) {
                    run.Phase("stage",delegate { plan.Stage(run); });
                    bool modify=plan.Actions.Length!=0;
                    var work=new WorkingSet(app,plan,run);
                    CopyChanges audit=null;
                    D result=null;
                    try {
                        run.Phase("open",delegate { work.Open(!modify); });
                        run.Phase("inspect",delegate { result=work.Snapshot(modify); });
                        if (modify) {
                            audit=new CopyChanges(run,work.Graph,work.Rebind,result);
                            work.Apply(audit);
                            run.Phase("save",work.Save);
                            run.Phase("saved_readback",delegate { audit.Audit(work.Snapshot(true),true); });
                        }
                    } finally { run.Phase("close",work.Close); }

                    D verified=plan.Verify(run,modify);
                    if (modify) {
                        CadInput.Check(!Equals(verified[plan.Entry],plan.Files[plan.Entry]),"No persisted assembly change");
                        plan.Relocate(run);
                        var check=new WorkingSet(app,plan,run);
                        try {
                            run.Phase("reopen",delegate { check.Open(true); });
                            run.Phase("rebuild",check.Rebuild);
                            run.Phase("verify",delegate {
                                result=check.Snapshot(true);
                                audit.Audit(result,true);
                            });
                        } finally { run.Phase("close",check.Close); }
                        run.Result["reopened"]=true;
                    }
                    session.ThreadCheck();
                    run.Result["model"]=result;
                    // Leave space in the bounded IPC reply for timed receipts.
                    CadInput.Check(Encoding.UTF8.GetByteCount(CadModel.Json(run.Result))<=30*1024*1024,
                                   "Model exceeds the live response bound");
                    run.Phase("publish",delegate { plan.Commit(run,verified); });
                }
            });
        }

        sealed class WorkingSet {
            readonly SldWorks app;
            readonly CopyPlan plan;
            readonly CadRun run;
            readonly Dictionary<string,IModelDoc2> parts = new Dictionary<string,IModelDoc2>();
            readonly Dictionary<string,IModelDoc2> owned = new Dictionary<string,IModelDoc2>(StringComparer.OrdinalIgnoreCase);
            readonly HashSet<string> references=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            IModelDoc2 doc;
            string previous;
            bool readOnly;
            internal WorkingSet(SldWorks app,CopyPlan plan,CadRun run) { this.app=app; this.plan=plan; this.run=run; }
            void Empty() {
                CadInput.Check(app.GetDocumentCount()==0 && (object)app.ActiveDoc==null,"Unexpected open documents");
            }
            object[] Dependencies(string path,bool search) {
                run.Guard();
                run.Call("GetDocumentDependencies2");
                return CadModel.Items((object)app.GetDocumentDependencies2(path,false,search,false));
            }
            void CheckReferences() {
                foreach(string file in plan.Parts)
                    CadInput.Check(Dependencies(Path.Combine(plan.Folder,file),false).Length==0,
                        "Part has dependencies: "+file);
                var allowed=new HashSet<string>(plan.Parts.Select(k=>Path.Combine(plan.Folder,k)),StringComparer.OrdinalIgnoreCase);
                var list=Dependencies(plan.AssemblyPath,true);
                CadInput.Check(list.Length>0 && list.Length%2==0,"No reliable assembly dependency list");
                for (int i=1;i<list.Length;i+=2) {
                    string path=list[i] as string;
                    CadInput.Check(path!=null && allowed.Contains(path),"Dependent document outside the staged set");
                    references.Add(Path.GetFileName(path));
                }
            }
            IModelDoc2 Load(string path,int type,bool read) {
                int error=0,warning=0;
                run.Guard();
                run.Call("OpenDoc6");
                var loaded=app.OpenDoc6(path,type,1|64|(read?2:0),"",ref error,ref warning) as IModelDoc2;
                CadInput.Check(loaded!=null && loaded.GetType()==type &&
                    String.Equals(loaded.GetPathName(),path,StringComparison.OrdinalIgnoreCase),"Unexpected document resolved");
                owned.Add(path,loaded);
                run.Guard();
                CadInput.Check(error==0 && (warning & ~(read?34:32))==0 && !loaded.IsOpenedViewOnly() &&
                    loaded.IsOpenedReadOnly()==read && ReferenceEquals((object)app.ActiveDoc,loaded) &&
                    app.GetDocumentCount()==owned.Count, "Unexpected document count, access or open error/warning "+error+"/"+warning);
                if (warning!=0) run.Result["warning:"+Path.GetFileName(path)]=warning;
                var ext=(IModelDocExtension)loaded.Extension;
                var eq=(IEquationMgr)loaded.GetEquationMgr();
                CadInput.Check(!ext.IsFutureVersion() && loaded.GetConfigurationCount()==1 &&
                    loaded.ListAuxiliaryExternalFileReferencesCount()==0 && eq!=null && !eq.LinkToFile &&
                    (type==1 ? ext.ListExternalFileReferencesCount()==0 : eq.GetCount()==0),
                    "Unsupported configuration, equation or external reference");
                return loaded;
            }
            internal void Open(bool read) {
                Empty();
                readOnly=read;
                previous=app.GetCurrentWorkingDirectory();
                run.Guard();
                CadInput.Check(!String.IsNullOrWhiteSpace(previous) && app.SetCurrentWorkingDirectory(plan.Folder),
                    "Could not select the staged SW working directory");
                CheckReferences();
                foreach(var file in plan.Parts) parts.Add(file,Load(Path.Combine(plan.Folder,file),1,true));
                doc=Load(plan.AssemblyPath,2,read);
                var graph=Graph();
                CadInput.Check(references.SetEquals(graph.States.Values.Select(v=>(string)v["file"])),
                    "Assembly dependency set does not match the component tree");
            }
            internal void Rebind() {
                // ReplaceComponents2 can close component windows. Old RCWs must
                // never be used to identify or select the replacement.
                run.Guard();
                run.Call("GetDocuments");
                var open=CadModel.Items((object)app.GetDocuments()).Cast<IModelDoc2>().ToArray();
                CadInput.Check(open.Length==app.GetDocumentCount() && open.Contains(doc) &&
                    open.All(d=>owned.ContainsKey(d.GetPathName())), "Unexpected replacement document");
                var names=plan.Parts.ToDictionary(k=>Path.Combine(plan.Folder,k),k=>k,StringComparer.OrdinalIgnoreCase);
                parts.Clear();
                owned.Clear();
                owned.Add(plan.AssemblyPath,doc);
                foreach(var part in open.Where(p=>!ReferenceEquals(p,doc))) {
                    string path=part.GetPathName(),name=names[path];
                    owned.Add(path,part);
                    CadInput.Check(part.GetType()==1 && !part.IsOpenedViewOnly() &&
                        part.GetConfigurationCount()==1 && !part.GetSaveFlag(), "Replacement part is dirty or invalid");
                    run.Guard();
                    CadInput.Check(part.IsOpenedReadOnly() || (part.SetReadOnlyState(true) && part.IsOpenedReadOnly()),
                                   "Expected a read-only staged part");
                    parts.Add(name,part);
                }
                foreach(var pair in names.Where(p=>!parts.ContainsKey(p.Value)))
                    parts.Add(pair.Value,Load(pair.Key,1,true));
                if (!ReferenceEquals((object)app.ActiveDoc,doc)) {
                    run.Guard();
                    int error=0;
                    run.Call("ActivateDoc3");
                    object active=app.ActivateDoc3(doc.GetTitle(),false,1,ref error);
                    CadInput.Check((error==0 || error==2) && ReferenceEquals(active,doc),"Could not reactivate assembly");
                }
            }
            internal CadModel Graph() {
                run.Guard();
                CadInput.Check(doc.IsOpenedReadOnly()==readOnly &&
                    String.Equals(app.GetCurrentWorkingDirectory().TrimEnd('\\'),plan.Folder,StringComparison.OrdinalIgnoreCase) &&
                    String.Equals(doc.GetPathName(),plan.AssemblyPath,StringComparison.OrdinalIgnoreCase) &&
                    app.GetDocumentCount()==owned.Count && parts.All(p=>p.Value.IsOpenedReadOnly() &&
                    String.Equals(p.Value.GetPathName(),Path.Combine(plan.Folder,p.Key),StringComparison.OrdinalIgnoreCase)),
                    "Document set, path or access changed");
                return new CadModel(app,doc,run,parts,plan.Files);
            }
            internal D Snapshot(bool strict) { return Graph().Describe(strict); }
            internal void Rebuild() {
                Graph().Active();
                doc.ClearSelection2(true);
                run.Guard();
                run.Call("ForceRebuild3");
                CadInput.Check(doc.ForceRebuild3(false) && ((IModelDocExtension)doc.Extension).NeedsRebuild2==0,
                               "Assembly rebuild failed");
            }
            internal void Apply(CopyChanges changes) {
                CopyChanges.WriteGuard(Graph());
                var view=doc.ActiveView as IModelView;
                bool refresh=view!=null && view.EnableGraphicsUpdate;
                try {
                    if (refresh) view.EnableGraphicsUpdate=false;
                    CadAction.Dispatch(plan.Actions,plan.Interval,run,changes.Apply,delegate {
                        Rebuild();
                        changes.Audit(Snapshot(true),false);
                    });
                } finally {
                    if (refresh) {
                        view.EnableGraphicsUpdate=true;
                        doc.GraphicsRedraw2();
                    }
                }
            }
            internal void Save() {
                CopyChanges.WriteGuard(Graph());
                CadInput.Check(((IModelDocExtension)doc.Extension).NeedsRebuild2==0,"Pending rebuild");
                int e=0,w=0;
                run.Guard();
                run.Call("Save3");
                // Silent only, never SaveReferenced.
                CadInput.Check(doc.Save3(1,ref e,ref w) && e==0 && w==0 && !doc.GetSaveFlag(),
                               "Assembly save failed or warned: "+e+"/"+w);
            }
            internal void Close() {
                // Recovery is restricted to exact documents opened by this run.
                // No CloseAll, no quit, no COM calls on other sessions.
                try {
                    while (app.GetDocumentCount()!=0) {
                        var open=CadModel.Items((object)app.GetDocuments()).Cast<IModelDoc2>().ToArray();
                        CadInput.Check(open.Length>0 && open.Length==app.GetDocumentCount() && open.All(d=>
                            owned.ContainsKey(d.GetPathName()) && ReferenceEquals(d,owned[d.GetPathName()])),
                            "Unknown document. Quarantine session.");
                        var next=open.OrderByDescending(d=>d.GetType()).First();
                        string title=next.GetTitle();
                        CadInput.Check(!String.IsNullOrWhiteSpace(title) && open.Count(d=>
                            String.Equals(d.GetTitle(),title,StringComparison.OrdinalIgnoreCase))==1,"Ambiguous title");
                        run.Call("CloseDoc");
                        app.CloseDoc(title);
                        CadInput.Check(app.GetDocumentCount()<open.Length,"Owned document did not close");
                    }
                    Empty();
                } catch(Exception ex) {
                    run.Result["cleanup_error"]=ex.Message;
                    throw;
                } finally {
                    try {
                        if (!String.IsNullOrWhiteSpace(previous) &&
                            !String.Equals(previous,app.GetCurrentWorkingDirectory(),StringComparison.OrdinalIgnoreCase))
                            CadInput.Check(app.SetCurrentWorkingDirectory(previous) &&
                                String.Equals(previous.TrimEnd('\\'),app.GetCurrentWorkingDirectory().TrimEnd('\\'),
                                    StringComparison.OrdinalIgnoreCase),"Could not restore SW working directory");
                    } catch(Exception ex) {
                        run.Result["cleanup_error"]=ex.Message;
                        throw;
                    }
                }
            }
        }
    }
}
