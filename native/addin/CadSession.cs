using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using SolidWorks.Interop.sldworks;
using D = System.Collections.Generic.Dictionary<string,object>;

namespace MechRunbook.Live {
    internal sealed class CadSession : IDisposable {
        readonly SldWorks app;
        readonly int thread;
        readonly bool subscribe;
        readonly CadCache cache = new CadCache();
        readonly List<Action> detach = new List<Action>();
        D model;
        string salt;
        bool disposed;

        internal CadSession(SldWorks app) : this(app,true) {}
        internal CadSession(SldWorks app,bool subscribe) {
            this.app=app;
            this.subscribe=subscribe;
            thread=Thread.CurrentThread.ManagedThreadId;
            if (subscribe) app.ActiveDocChangeNotify+=Invalidate;
        }
        internal void ThreadCheck() {
            CadInput.Check(!disposed && Thread.CurrentThread.ManagedThreadId==thread,"Wrong CAD thread or disconnected session");
        }
        internal int Invalidate() {
            cache.Drop();
            model=null;
            salt=null;
            return 0;
        }
        void Unwatch() {
            foreach (var remove in detach) {
                // A destroyed COM source may already have dropped the connection.
                try { remove(); }
                catch (System.Runtime.InteropServices.COMException) {}
                catch (System.Runtime.InteropServices.InvalidComObjectException) {}
            }
            detach.Clear();
        }
        void Watch(IModelDoc2 doc) {
            if (!subscribe) return;
            if (doc.GetType()==2) {
                var events=(DAssemblyDocEvents_Event)doc;
                events.RegenNotify+=Invalidate;
                detach.Add(delegate { events.RegenNotify-=Invalidate; });
                events.ModifyNotify+=Invalidate;
                detach.Add(delegate { events.ModifyNotify-=Invalidate; });
                events.ActiveConfigChangeNotify+=Invalidate;
                detach.Add(delegate { events.ActiveConfigChangeNotify-=Invalidate; });
                events.FileReloadNotify+=Invalidate;
                detach.Add(delegate { events.FileReloadNotify-=Invalidate; });
                events.DestroyNotify+=Invalidate;
                detach.Add(delegate { events.DestroyNotify-=Invalidate; });
            } else {
                var events=(DPartDocEvents_Event)doc;
                events.RegenNotify+=Invalidate;
                detach.Add(delegate { events.RegenNotify-=Invalidate; });
                events.ModifyNotify+=Invalidate;
                detach.Add(delegate { events.ModifyNotify-=Invalidate; });
                events.ActiveConfigChangeNotify+=Invalidate;
                detach.Add(delegate { events.ActiveConfigChangeNotify-=Invalidate; });
                events.FileReloadNotify+=Invalidate;
                detach.Add(delegate { events.FileReloadNotify-=Invalidate; });
                events.DestroyNotify+=Invalidate;
                detach.Add(delegate { events.DestroyNotify-=Invalidate; });
            }
        }
        public void Dispose() {
            if (disposed) return;
            ThreadCheck();
            disposed=true;
            Invalidate();
            Unwatch();
            if (subscribe) app.ActiveDocChangeNotify-=Invalidate;
        }
        CadModel Current(CadRun run) {
            ThreadCheck();
            run.Guard();
            run.Call("ActiveDoc");
            return new CadModel(app,app.ActiveDoc as IModelDoc2,run);
        }
        bool Hit(CadModel graph) {
            return cache.Same(graph.Stamp(),graph.Documents());
        }
        void Query(D body,CadRun run) {
            CadInput.Fields(body,"");
            CadModel graph=Current(run);
            bool hit=subscribe && Hit(graph);
            if (!hit) {
                Invalidate();
                Unwatch();
                var documents=graph.Documents();
                foreach(var document in documents) Watch(document);
                long generation=cache.Version;
                string before=graph.Stamp();
                graph.LiveSalt=salt=Guid.NewGuid().ToString("N");
                D snapshot=graph.Describe(false);
                var after=Current(run);
                CadInput.Check(before==after.Stamp() && documents.Zip(after.Documents(),Object.ReferenceEquals).All(s=>s) &&
                    documents.Length==after.Documents().Length,"Document changed while taking snapshot");
                cache.Store(before,documents,generation);
                model=snapshot;
            }
            run.Result["cache_hit"]=hit;
            run.Result["model"]=model;
            run.Result["token"]=cache.Token;
        }
        void Select(D body,CadRun run) {
            var rows=CadInput.Faces(body);
            CadInput.Check(subscribe,"Live selection requires document event tracking");
            var graph=Current(run);
            string token=(string)body["token"];
            CadInput.Check(Hit(graph),"Stale model");
            cache.Require(token);
            graph.LiveSalt=salt;
            var manager=(ISelectionMgr)graph.Doc.SelectionManager;
            CadInput.Check(manager.GetSelectedObjectCount2(-1)==0,"Clear previous selection first");
            try {
                for(int i=0;i<rows.Length;i++) {
                    string name=(string)rows[i]["instance"], key=(string)rows[i]["face"];
                    run.Step("select",name,delegate {
                        cache.Require(token);
                        graph.Pick(name,key,i+1);
                        cache.Require(token);
                    });
                }
                CadInput.Check(Hit(Current(run)),"Model changed during selection");
                cache.Require(token);
            } finally { graph.Doc.ClearSelection2(true); }
            run.Result["selected"]=rows.Length;
        }
        internal D Execute(string op,D body,Func<bool> expired) {
            if (op=="batch") return new CopyEngine(app,this).Execute(op,body,expired);
            var run=new CadRun(expired);
            return run.Record(delegate {
                ThreadCheck();
                try {
                    if(op=="query") run.Phase("query",delegate { Query(body,run); });
                    else if(op=="select") run.Phase("select",delegate { Select(body,run); });
                    else throw new ArgumentException("Unsupported CAD operation");
                    run.Guard();
                } catch { Invalidate(); throw; }
            });
        }
    }
}
