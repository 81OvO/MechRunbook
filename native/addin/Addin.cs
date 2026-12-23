using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using SldWorks = SolidWorks.Interop.sldworks.SldWorks;
using SolidWorks.Interop.swpublished;
using D = System.Collections.Generic.Dictionary<string,object>;

[assembly:ComVisible(false)]

namespace MechRunbook.Live {
    [ComVisible(true), Guid("0C9E68E3-D45F-43F3-881E-17B2273D87B7")]
    [ProgId("MechRunbook.Live"),ClassInterface(ClassInterfaceType.None)]
    public sealed class Addin : ISwAddin {
        SldWorks app;
        LiveServer server;
        CadSession session;
        CopyEngine copy;
        int owner,pid;
        bool subscribed;

        public bool ConnectToSW(object ThisSW,int cookie) {
            string root=Environment.GetEnvironmentVariable("MECHRUNBOOK_LIVE_ROOT");
            if(app!=null || Environment.GetEnvironmentVariable("MECHRUNBOOK_LIVE_MODE")!="controlled-local" ||
               String.IsNullOrWhiteSpace(root) || !Path.IsPathRooted(root) ||
               Thread.CurrentThread.GetApartmentState()!=ApartmentState.STA) return false;
            try {
                owner=Thread.CurrentThread.ManagedThreadId;
                using(var process=Process.GetCurrentProcess()) pid=process.Id;
                app=(SldWorks)ThisSW;
                LiveWire.Exclusive(pid);
                LiveWire.Check(Path.GetFullPath(root)==root && app.GetProcessID()==pid && app.GetDocumentCount()==0);
                LiveWire.Check(app.SetAddinCallbackInfo2(0,this,cookie));
                session=new CadSession(app);
                copy=new CopyEngine(app,session);
                app.OnIdleNotify+=OnIdle;
                subscribed=true;
                server=new LiveServer(root,false,Dispatch);
                return true;
            } catch(Exception ex) {
                Trace.TraceError("MechRunbook connection refused: {0}",ex.GetType().Name);
                DisconnectFromSW();
                return false;
            }
        }

        D Dispatch(string op,D body,Func<bool> expired) {
            LiveWire.Exclusive(pid);
            LiveWire.Check(!expired() && app.GetProcessID()==pid && app.StartupProcessCompleted && !app.CommandInProgress);
            if(op=="query" || op=="select") return session.Execute(op,body,expired);
            LiveWire.Check(app.GetDocumentCount()==0 && !expired());
            if(op=="lease") return new D{{"status","OK"},{"lease",true}};
            return op=="batch" ? session.Execute(op,body,expired) : copy.Execute(op,body,expired);
        }

        int OnIdle() {
            try { if(server!=null) server.Pump(); }
            catch(Exception ex) { Trace.TraceError("MechRunbook dispatch error: {0}",ex.GetType().Name); }
            return 0;
        }

        public bool DisconnectFromSW() {
            if(app==null) return true;
            if(Thread.CurrentThread.ManagedThreadId!=owner || (server!=null && server.InUse)) return false;
            bool ok=true;
            if(server!=null) {server.Dispose(); server=null;}
            try { if(subscribed) app.OnIdleNotify-=OnIdle; } catch {ok=false;}
            subscribed=false;
            try { if(session!=null) session.Dispose(); } catch {ok=false;}
            copy=null;
            session=null;
            app=null;
            return ok;
        }
    }
}
